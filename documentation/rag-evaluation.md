# Procurement RAG evaluation (Phase 5)

This report covers the knowledge retrieval and grounded answering module. It records
what was run, the results, and what the results do not prove.

## Components under test

| Part | Choice |
|---|---|
| Embeddings | Sentence Transformers `all-MiniLM-L6-v2` (384 dimensions, CPU) |
| Vector store | ChromaDB `PersistentClient` at `backend/storage/chroma` |
| Answer model | Ollama `qwen3:4b` |
| Chunking | Page-aware, about 700 characters, about 100 characters overlap |
| Retrieval | Dense cosine search plus lexical candidates (hybrid score) |
| Reranking | Optional deterministic lexical reranker |
| Guard | Exact quote, real source id, real page, number check, fixed refusal |

Chunks never cross a page boundary. Chroma metadata holds `organization_id`,
`document_id`, `page_number`, `category` and `title`. Every vector query filters on
`organization_id`.

## Automated evaluation

Command:

```bash
.venv/Scripts/python.exe -m pytest tests/test_rag_evaluation.py -q
```

The test corpus has 6 documents (one for each supported category) with 2 pages each.
Six supported questions each target a fact on page 2. Three unsupported questions target
content that is not in the corpus.

The tests use two stand-ins, so they do not call Ollama:

- a deterministic hashing embedder instead of all-MiniLM-L6-v2;
- a stand-in answer model that quotes a sentence from a retrieved source only when the
  question overlaps that source enough, and otherwise reports insufficient evidence.

Results:

| Metric | Result |
|---|---|
| Supported questions answered | 6 / 6 |
| Citation document accuracy | 6 / 6 |
| Citation page accuracy | 6 / 6 |
| Supporting excerpt found in the cited chunk | 6 / 6 |
| Unsupported questions refused with the fixed message | 3 / 3 |
| Fabricated answer blocked by validation | 2 / 2 |

A second test gives the validator deliberately bad model output: an unknown source id,
a made-up amount and a made-up page. The API returns
`Insufficient supporting information found in the available procurement documents.`
with no citations.

Unit tests also show:

- chunks stay within the size limit, keep page numbers, and overlap by about 100 characters;
- instruction-like lines inside documents are removed before the prompt;
- a quote that is not an exact part of the source is rejected;
- a number that is not in a cited quote is rejected;
- ChromaDB data survives a new client process, and another organization sees zero vectors.

Run all knowledge tests with:

```bash
.venv/Scripts/python.exe -m pytest tests/test_rag_module.py tests/test_knowledge_api.py tests/test_rag_evaluation.py -q
```

## Real local smoke test

Run on 2026-12-23 with Ollama `qwen3:4b` and all-MiniLM-L6-v2 on CPU, over HTTP on
port 8012.

1. Created an organization through `POST /auth/register`.
2. Uploaded a 3-page Payment Approval Policy PDF through `POST /knowledge/upload`.
   Response: 201, `status=indexed`, `page_count=3`, `chunk_count=3`.
3. Asked: "Who approves payments above 100,000 USD?"
   - Answer: "The chief financial officer"
   - Evidence status: `sufficient`, confidence 0.873
   - Citation: Payment Approval Policy, page 2
   - Excerpt: "The chief financial officer approves payments above 100,000 USD."
   - Latency: 28.2 seconds
4. Asked: "What is the home address of the chief executive officer?"
   - Answer: the fixed refusal message
   - Citations: none
   - Latency: 18.6 seconds
5. Called `POST /knowledge/documents/{id}/reindex`: 200, 3 chunks.
6. Opened ChromaDB from a new Python process: 3 vectors for the organization remained,
   and the page-2 chunk ranked first for the supported question.
7. Deleted the smoke organization, document rows, vectors and stored source file.

## Limits of this evaluation

- The automated corpus and questions are small and written for this project. They test
  retrieval, tenant filtering, citation integrity and refusal behavior. They are not a
  public RAG benchmark.
- The automated answer model is a stand-in. The real Qwen3 4B was exercised on one
  supported and one unsupported question only.
- The result does not show real-world accuracy on customer policies or contracts.
- The validator is strict: when Qwen paraphrases instead of copying an exact quote, the
  answer becomes the refusal. This is deliberate. It reduces risk and can increase refusals.
- Retrieval quality depends on the embedding model. All-MiniLM-L6-v2 is small and fast.
  A larger model may retrieve better, but needs more RAM.
