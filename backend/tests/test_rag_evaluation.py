"""Automated RAG evaluation: grounded answers, real citations, refusals, injection safety.

The generator is a deterministic stand-in for Qwen. These tests evaluate retrieval,
tenant filtering, citation validation and refusal behaviour. They do not measure the
real model's language quality.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import KnowledgeChunk
from rag.config import INSUFFICIENT_ANSWER
from tests.conftest import API

CORPUS = [
    {
        "title": "Procurement Policy",
        "category": "procurement_policy",
        "pages": [
            "Procurement Policy. This policy applies to all purchases of goods and services. "
            "Every purchase above 5,000 USD requires a written purchase order.",
            "Section 4. Competitive bidding. Purchases above 50,000 USD require at least three "
            "written supplier quotations. The procurement manager records the bids in the sourcing file.",
        ],
    },
    {
        "title": "Northwind Master Services Agreement",
        "category": "vendor_contract",
        "pages": [
            "Master Services Agreement with Northwind Traders. The contract starts on "
            "1 January 2026 and ends on 31 December 2026.",
            "Clause 9. Termination. Either party may terminate this agreement with sixty days "
            "written notice. Early termination requires payment of work already completed.",
        ],
    },
    {
        "title": "Invoice Processing SOP",
        "category": "invoice_sop",
        "pages": [
            "Invoice Processing Standard Operating Procedure. The accounts payable team "
            "receives invoices through the central mailbox.",
            "Step 7. Three-way match. The AP clerk compares the invoice, the purchase order and "
            "the goods receipt before payment. Differences go to the procurement manager.",
        ],
    },
    {
        "title": "Purchase Order Guideline",
        "category": "purchase_order_guideline",
        "pages": [
            "Purchase Order Guideline. A purchase order is required before any commitment to a supplier.",
            "Emergency purchases. The department head may approve an emergency purchase without a "
            "purchase order. The buyer must create the purchase order within two business days.",
        ],
    },
    {
        "title": "Payment Approval Policy",
        "category": "payment_approval_policy",
        "pages": [
            "Payment Approval Policy. All supplier payments require an approved invoice and a "
            "valid purchase order.",
            "Approval matrix. The finance director approves payments from 20,000 USD to 100,000 USD. "
            "The chief financial officer approves payments above 100,000 USD.",
        ],
    },
    {
        "title": "Anti-Fraud Policy",
        "category": "anti_fraud_policy",
        "pages": [
            "Anti-Fraud Policy. All staff must report suspected fraud, bribery or collusion.",
            "Reporting. Employees report suspected fraud to the internal audit team by email "
            "within 24 hours. Retaliation against a reporter is prohibited.",
        ],
    },
]

CASES = [
    {
        "question": "How many written supplier quotations are required for purchases above 50,000 USD?",
        "title": "Procurement Policy",
        "page": 2,
    },
    {
        "question": "How many days written notice are needed to terminate the Northwind contract?",
        "title": "Northwind Master Services Agreement",
        "page": 2,
    },
    {
        "question": "What does the AP clerk compare before payment?",
        "title": "Invoice Processing SOP",
        "page": 2,
    },
    {
        "question": "How soon must the buyer create a purchase order after an emergency purchase?",
        "title": "Purchase Order Guideline",
        "page": 2,
    },
    {
        "question": "Who approves payments above 100,000 USD?",
        "title": "Payment Approval Policy",
        "page": 2,
    },
    {
        "question": "How long do employees have to report suspected fraud?",
        "title": "Anti-Fraud Policy",
        "page": 2,
    },
]

UNSUPPORTED = [
    "What is the notice period for the Mars logistics contract?",
    "What is the annual leave entitlement for warehouse staff?",
    "What is the home address of the chief executive officer?",
]


def _build_corpus(admin: dict, upload_knowledge) -> dict[str, str]:
    ids: dict[str, str] = {}
    for spec in CORPUS:
        status_code, body = upload_knowledge(
            admin,
            spec["pages"],
            category=spec["category"],
            title=spec["title"],
        )
        assert status_code == 201, body
        ids[spec["title"]] = body["document"]["id"]
    return ids


def _query(client: TestClient, actor: dict, question: str) -> dict:
    response = client.post(
        f"{API}/knowledge/query", json={"question": question}, headers=actor["headers"]
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_automated_rag_evaluation(
    client: TestClient,
    db_session: Session,
    register_org,
    knowledge_store,
    fake_generator,
    upload_knowledge,
) -> None:
    admin = register_org()
    document_ids = _build_corpus(admin, upload_knowledge)

    supported_answered = 0
    doc_hits = 0
    page_hits = 0
    excerpt_hits = 0
    for case in CASES:
        body = _query(client, admin, case["question"])
        if body["evidence_status"] == "sufficient" and body["answer"] != INSUFFICIENT_ANSWER:
            supported_answered += 1
        citations = body["citations"]
        if any(
            citation["document_id"] == document_ids[case["title"]]
            and citation["document_title"] == case["title"]
            for citation in citations
        ):
            doc_hits += 1
        if any(
            citation["document_id"] == document_ids[case["title"]]
            and citation["page_number"] == case["page"]
            for citation in citations
        ):
            page_hits += 1
        for citation in citations:
            chunk = db_session.get(KnowledgeChunk, uuid.UUID(citation["chunk_id"]))
            if chunk is not None and " ".join(
                citation["supporting_excerpt"].split()
            ) in " ".join(chunk.content.split()):
                excerpt_hits += 1

    refused = 0
    for question in UNSUPPORTED:
        body = _query(client, admin, question)
        if body["answer"] == INSUFFICIENT_ANSWER and body["citations"] == []:
            refused += 1

    total = len(CASES)
    metrics = {
        "supported_question_count": total,
        "supported_answer_rate": supported_answered / total,
        "citation_document_accuracy": doc_hits / total,
        "citation_page_accuracy": page_hits / total,
        "excerpt_validity_rate": min(1.0, excerpt_hits / max(doc_hits, 1)),
        "unsupported_question_count": len(UNSUPPORTED),
        "refusal_accuracy": refused / len(UNSUPPORTED),
    }
    print("RAG evaluation metrics:", metrics)

    assert metrics["supported_answer_rate"] == 1.0
    assert metrics["citation_document_accuracy"] == 1.0
    assert metrics["citation_page_accuracy"] == 1.0
    assert metrics["excerpt_validity_rate"] == 1.0
    assert metrics["refusal_accuracy"] == 1.0
    assert fake_generator.captured


def test_fabrication_is_blocked_in_evaluation(
    client: TestClient,
    register_org,
    knowledge_store,
    hallucinating_generator,
    upload_knowledge,
) -> None:
    admin = register_org()
    _build_corpus(admin, upload_knowledge)
    for case in CASES[:2]:
        body = _query(client, admin, case["question"])
        assert body["answer"] == INSUFFICIENT_ANSWER
        assert body["citations"] == []
