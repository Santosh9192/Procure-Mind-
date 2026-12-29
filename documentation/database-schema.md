# Database schema

PostgreSQL 15+ (tested on 18). SQLAlchemy 2.0 models define the schema; Alembic migrations
create and change it. All tables use UUID primary keys (`id`), `created_at` and `updated_at`
timestamps. Enumerations are stored as `VARCHAR` with `CHECK` constraints. JSONB stores
structured metadata, parameters and metrics.

Migrations are in `backend/alembic/versions/`:

| Revision | Contents |
|---|---|
| `0001_initial_schema` | Organizations, users, vendors, POs, invoices, transactions, risks, audit logs, rules |
| `0002_invoice_intelligence` | Documents, chunks, approvals, reports, alert evidence, restricted rules |
| `0003_ml_models` | Model runs, ML model versions |
| `0004_knowledge_rag` | Knowledge documents and chunks |
| `0005_investigation_runs` | Investigation runs and steps |
| `0006_production_indexes` | Composite indexes for hot dashboard and investigation queries |

## Multi-tenancy

Every table below has `organization_id` (UUID, indexed, `ON DELETE CASCADE`), except
`organizations` itself, `purchase_order_items`, `invoice_items` (scoped through the parent),
and `ml_model_versions` (installation-wide model registry). `alembic_version` is managed by
Alembic.

## Tables

### Identity and access

| Table | Key columns | Notes |
|---|---|---|
| `organizations` | `name`, `slug` (unique), `is_active` | Tenant root |
| `users` | `organization_id`, `email` (globally unique), `hashed_password`, `full_name`, `role`, `is_active`, `last_login_at` | Roles: `admin`, `procurement_manager`, `auditor` |
| `audit_logs` | `actor_user_id`, `action`, `entity_type`, `entity_id`, `description`, `metadata` (JSONB), `ip_address`, `user_agent`, `request_id` | Append-only; admin and auditor can read |

### Procurement master data

| Table | Key columns | Notes |
|---|---|---|
| `vendors` | `name`, `code` (unique per org), `tax_id`, `tax_id_normalized`, `contact_email`, `phone`, `address`, `country`, `bank_name`, `bank_account`, `status`, `risk_score` | Bank account is returned masked (`****1234`). Profile changes are recorded. |
| `vendor_profile_changes` | `vendor_id`, changed fields (JSONB), `changed_by_user_id` | Detects bank/tax changes |
| `purchase_orders` | `vendor_id`, `po_number` (unique per org), `issue_date`, `currency`, `subtotal`, `tax_amount`, `total_amount`, `status` | Totals recomputed from items |
| `purchase_order_items` | `purchase_order_id`, `line_number`, `description`, `quantity`, `unit_price`, `line_total` | Unique `(purchase_order_id, line_number)` |
| `transactions` | `vendor_id`, `transaction_reference` (unique per org), `amount`, `transaction_date`, `status` | Payment records for scoring |

### Invoices and documents

| Table | Key columns | Notes |
|---|---|---|
| `invoices` | `vendor_id`, `purchase_order_id`, `invoice_number`, `invoice_date`, `due_date`, `currency`, `subtotal`, `tax_amount`, `total_amount`, `status`, `match_status`, `extraction_method`, `raw_extraction` (JSONB) | `invoice_number` is not unique: duplicates are stored and flagged |
| `invoice_items` | `invoice_id`, `line_number`, `description`, `quantity`, `unit_price`, `line_total`, `purchase_order_item_id` | Unique `(invoice_id, line_number)` |
| `documents` | `title`, `doc_type`, `original_filename`, `storage_key`, `mime_type`, `size_bytes`, `checksum_sha256`, `status`, `processing_error`, `page_count`, `doc_metadata`, `invoice_id`, `vendor_id`, `purchase_order_id` | Same SHA-256 in one org is rejected (409) |
| `document_chunks` | `document_id`, `chunk_index`, `content`, `token_count`, `embedding_collection`, `embedding_id`, `chunk_metadata` | Extracted text per document |

### Risk

| Table | Key columns | Notes |
|---|---|---|
| `risk_rules` | `rule_id`, `enabled`, `severity`, `parameters` (JSONB), `updated_by_user_id` | 16 configurable rules; rule definitions live in code |
| `risk_alerts` | `rule_id`, `alert_type`, `category`, `title`, `description`, `severity`, `score`, `status`, `fingerprint` (unique per org), `evidence` (JSONB), `invoice_id`, `transaction_id`, `vendor_id`, `model_run_id`, `assigned_to_user_id`, `resolved_at` | Alerts are review items, not verdicts |
| `approvals` | `entity_type`, `entity_id`, `status`, `requested_by_user_id`, `decided_by_user_id`, `note` | Generic human decision records |

### Machine learning

| Table | Key columns | Notes |
|---|---|---|
| `model_runs` | `run_type`, `status`, `config` (JSONB), `metrics` (JSONB), `artifact_path` | Training and evaluation runs |
| `ml_model_versions` | `name`, `version`, `algorithm`, `artifact_path`, `dataset_fingerprint`, `training_rows`, `feature_names` (JSONB), `metrics` (JSONB), `model_metadata` (JSONB), `is_active`, `trained_at` | Unique `(name, version)`; one active version per name |

### Knowledge base

| Table | Key columns | Notes |
|---|---|---|
| `knowledge_documents` | `title`, `category`, `original_filename`, `mime_type`, `storage_key`, `checksum_sha256`, `size_bytes`, `page_count`, `chunk_count`, `status`, `processing_error`, `doc_metadata` | Indexed into ChromaDB on upload |
| `knowledge_chunks` | `knowledge_document_id`, `chunk_index`, `page_number`, `content`, `char_count`, `embedding_id` | Relational copy of chunks for citation display and deletion |

### Investigations and reports

| Table | Key columns | Notes |
|---|---|---|
| `investigations` | `risk_alert_id`, `title`, `description`, `status`, `priority`, `conclusion`, `assigned_to_user_id`, `created_by_user_id`, `closed_at` | Status: `open`, `in_progress`, `pending_approval`, `closed`, `cancelled` |
| `investigation_runs` | `investigation_id`, `triggered_by_user_id`, `status`, `current_step`, `state` (JSONB), `model`, `error`, `started_at`, `completed_at` | Status: `pending`, `running`, `awaiting_review`, `completed`, `failed`, `rejected` |
| `investigation_steps` | `run_id`, `investigation_id`, `sequence`, `agent`, `status`, `summary`, `tool_calls` (JSONB), `output` (JSONB), `error`, `duration_ms`, `started_at`, `finished_at` | Unique `(run_id, sequence)` |
| `evidence` | `investigation_id`, `evidence_type`, `title`, `content`, `locator` (JSONB), `document_id`, `chunk_id`, `collected_by_user_id` | Findings with source references; locator holds page and offsets |
| `reports` | `investigation_id`, `report_type`, `title`, `summary`, `content` (Text), `status`, `model_run_id`, `created_by_user_id`, `approved_by_user_id`, `approved_at` | Status: `draft`, `approved` |

## Indexes

Besides primary keys, foreign keys and unique constraints, the migrations create:

- `users`: organization + email lookup
- `vendors`: `(organization_id, name)`, `(organization_id, tax_id_normalized)`
- `invoices`: `(organization_id, invoice_number)`, `(organization_id, invoice_date)`,
  `(organization_id, vendor_id)`, and since 0006 `(organization_id, vendor_id, invoice_date)`
- `risk_alerts`: `(organization_id, status)`, `(organization_id, severity)`,
  `(organization_id, rule_id)`, and since 0006 `(organization_id, category)`,
  `(organization_id, created_at)`
- `documents`: `(organization_id, doc_type)`, `(organization_id, status)`,
  `(organization_id, checksum_sha256)`, `(organization_id, created_at)`
- `investigations`: `(organization_id, status)`, `(organization_id, priority)`,
  `(organization_id, created_at)`
- `investigation_runs`: `(organization_id, status)`, `(investigation_id, created_at)`
- `investigation_steps`: `(investigation_id, sequence)`
- `audit_logs`: `(organization_id, created_at)`, `(organization_id, entity_type, entity_id)`
- `approvals`: `(organization_id, entity_type, entity_id)`, `(organization_id, status)`
- `reports`: `(organization_id, status)`, `(organization_id, report_type)`
- `knowledge_documents`: `(organization_id, category)`, `(organization_id, status)`
- `ml_model_versions`: `(name, is_active)`
- `model_runs`: `(organization_id, run_type, status)`
- `vendor_profile_changes`: `(organization_id, vendor_id)`

Use `EXPLAIN ANALYZE` on your own data before adding more indexes. Every index costs write
time and disk space.

## Backup and restore

- Logical backup: `pg_dump -Fc -U procuremind procuremind > backup.dump` and restore with
  `pg_restore -d procuremind backup.dump`.
- Also back up the `storage` volume (uploaded files, ChromaDB) and the `artifacts` volume
  (ML models). The database and the storage volume must be restored together.
- Redis holds only rate-limit counters and can be lost without data loss.
