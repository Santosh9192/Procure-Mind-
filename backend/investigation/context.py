"""Per-run context: safe tool calls, step recording and state persistence."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.investigation import Investigation, InvestigationRun, InvestigationStep
from app.models.enums import InvestigationRunStatus, InvestigationStepStatus
from app.services import audit_service
from app.services.audit_service import AuditContext
from investigation.state import AgentStepRecord, ToolCallRecord
from investigation.tools import TOOL_REGISTRY

logger = logging.getLogger("procuremind.investigation")


class InvestigationContext:
    def __init__(
        self,
        db: Session,
        *,
        investigation: Investigation,
        run: InvestigationRun,
        settings: Settings,
        actor_id: uuid.UUID,
        audit_context: AuditContext | None,
    ) -> None:
        self.db = db
        self.investigation = investigation
        self.run = run
        self.settings = settings
        self.actor_id = actor_id
        self.audit_context = audit_context
        self.sequence = 0
        self._current_calls: list[ToolCallRecord] = []

    # ---------------------------------------------------------------- tools
    def begin_step(self) -> None:
        self._current_calls = []

    def call_tool(self, name: str, **arguments: Any) -> dict[str, Any]:
        definition = TOOL_REGISTRY.get(name)
        if definition is None:
            raise ValueError(f"Unknown tool: {name}")
        if not definition["read_only"]:
            raise PermissionError(f"Tool {name} is not read-only.")
        safe_arguments = {
            key: str(value)[:400] for key, value in arguments.items() if value is not None
        }
        started = time.perf_counter()
        try:
            result = definition["handler"](
                self.db, organization_id=self.investigation.organization_id, **arguments
            )
        except Exception as exc:
            duration = int((time.perf_counter() - started) * 1000)
            self._current_calls.append(
                {
                    "tool": name,
                    "arguments": safe_arguments,
                    "status": "error",
                    "duration_ms": duration,
                    "result_summary": "Tool call failed.",
                    "error": str(exc)[:500],
                }
            )
            logger.warning(
                "investigation.tool_failed",
                extra={"event": "investigation.tool_failed", "tool": name},
            )
            raise
        duration = int((time.perf_counter() - started) * 1000)
        self._current_calls.append(
            {
                "tool": name,
                "arguments": safe_arguments,
                "status": "completed",
                "duration_ms": duration,
                "result_summary": self._summarize(name, result),
                "error": None,
            }
        )
        return result

    @staticmethod
    def _summarize(name: str, result: dict[str, Any]) -> str:
        if name == "get_invoice_details":
            return (
                f"Invoice {result['invoice']['invoice_number']} with "
                f"{len(result['line_items'])} line(s) and {len(result['alerts'])} alert(s)."
            )
        if name == "get_vendor_history":
            return (
                f"Vendor {result['vendor']['name']}: {result['invoice_count_12m']} invoice(s) "
                f"in 12 months, {len(result['profile_changes'])} profile change(s)."
            )
        if name == "compare_purchase_order":
            return (
                f"Purchase order comparison: {result['status']} with "
                f"{len(result['issues'])} issue(s)."
            )
        if name == "detect_duplicate_invoice":
            return f"{result['duplicate_count']} possible duplicate(s) found."
        if name == "get_risk_analysis":
            return (
                f"ML risk available: fraud={result.get('fraud_probability')}, "
                f"anomaly={result.get('anomaly_score')}."
                if result.get("available")
                else f"ML risk unavailable: {result.get('reason')}"
            )
        if name == "search_procurement_documents":
            return f"{len(result.get('documents', []))} document chunk(s) retrieved."
        return "Tool completed."

    # ------------------------------------------------------------ persistence
    def finish_step(
        self,
        *,
        agent: str,
        summary: str,
        status: str,
        started_at: datetime,
        finished_at: datetime,
        error: str | None,
        output: dict[str, Any],
    ) -> AgentStepRecord:
        self.sequence += 1
        calls = list(self._current_calls)
        duration = int((finished_at - started_at).total_seconds() * 1000)
        record: AgentStepRecord = {
            "sequence": self.sequence,
            "agent": agent,
            "status": status,
            "summary": summary,
            "tool_calls": calls,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_ms": duration,
            "error": error,
        }
        step_status = {
            "completed": InvestigationStepStatus.COMPLETED,
            "degraded": InvestigationStepStatus.DEGRADED,
            "failed": InvestigationStepStatus.FAILED,
        }.get(status, InvestigationStepStatus.COMPLETED)
        self.db.add(
            InvestigationStep(
                organization_id=self.investigation.organization_id,
                investigation_id=self.investigation.id,
                run_id=self.run.id,
                sequence=self.sequence,
                agent=agent,
                status=step_status,
                summary=summary,
                tool_calls=calls,
                output=output,
                error=error,
                duration_ms=duration,
                started_at=started_at,
                finished_at=finished_at,
            )
        )
        self.db.flush()
        return record

    def persist_state(self, state: dict[str, Any]) -> None:
        self.run.state = state
        self.run.current_step = state.get("current_agent")
        if self.run.status == InvestigationRunStatus.PENDING:
            self.run.status = InvestigationRunStatus.RUNNING
        self.db.flush()

    def record_audit(
        self, *, action: str, description: str, metadata: dict[str, Any] | None = None
    ) -> None:
        audit_service.record(
            self.db,
            organization_id=self.investigation.organization_id,
            actor_user_id=self.actor_id,
            action=action,
            entity_type="investigation",
            entity_id=self.investigation.id,
            description=description,
            metadata=metadata or {},
            context=self.audit_context,
        )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
