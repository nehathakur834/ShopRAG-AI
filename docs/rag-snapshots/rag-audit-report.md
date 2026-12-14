# ShopAssist Live audit report

**Audit performed:** 2026-12-01 04:37 UTC  
**Scope:** static source review of the FastAPI service, Vanilla JS storefront/admin, SQLAlchemy models and migration, security controls, document ingestion, indexing/retrieval, and OpenAI adapter. Local artifact inspection covered the persisted FAISS index metadata/mapping and policy upload files.  
**Runtime boundary:** Python dependencies and the repository virtualenv are unavailable in this environment (`.venv/bin/python3.12` points to a missing `/tmp/sa-tools/python/bin/python3.12`); neither API port 8000 nor 8001 is running. No live database, real API, model inference, or OpenAI call was executed. The offline evaluation file therefore records `NOT_RUN`, not a score.

## Readiness

**Project readiness: 55/100 — useful local demo, not production ready.** This score is an audit judgment, not a measured benchmark. The application has substantial implemented commerce flows, auth, admin tooling, document extraction, and grounded policy answer fallback. Readiness is held back by a material architecture mismatch (FAISS rather than PostgreSQL/pgvector), insecure demo defaults, public exposure of all indexed uploads, and fragile in-process indexing/index consistency. Runtime behavior could not be re-verified in this environment.

## Highest-priority findings

| Priority | Finding | Evidence | Recommended fix |
|---|---|---|---|
| **P0** | Demo auth values are unsafe outside an isolated demo. | `backend/app/core/config.py` defaults to fixed demo OTP, insecure JWT/webhook secrets, and non-secure cookies. Production validation exists, but deployers must use `APP_ENV=production` for those checks to apply. | Keep public deployments in production mode; require unique strong secrets, secure cookies, disable mock OTP, and add a deployment configuration check to release automation. Never publish `.env`. |
| **P1** | Indexed uploads are public, with no public/private document classification. | `GET /api/policies` and `/api/policies/search` expose every `INDEXED` document; admin uploads accept arbitrary supported files and the schema has no visibility field. An internal file uploaded by mistake can be searched and its text returned anonymously. | Add an explicit `PUBLIC_POLICY` visibility/collection field, default uploads to private, and scope public list/search and RAG accordingly. Until then, restrict uploaded material to approved public policies. |
| **P1** | The requested PostgreSQL + pgvector and OpenAI RAG architecture is not implemented. | `DocumentChunk` has text and nullable `embedding_ref`, but no vector column. `backend/app/rag/index.py` uses local FAISS; `embeddings.py` uses Sentence Transformers or local hash vectors. OpenAI is only an optional chat-completions rewriter after local retrieval. No pgvector extension or vector SQL was found. | Align the product description with the shipped system, or plan an explicit pgvector migration (vector dimension/model metadata, index, transactional ingestion and SQL similarity query). Do not represent current FAISS search as pgvector or OpenAI embeddings. |
| **P1** | Ingestion jobs are volatile and can become orphaned. | `save_upload()` commits a `PENDING` row then calls `asyncio.create_task(index_document_task(...))`; process restart loses queued work and no durable lease/retry worker recovers it. A failed write/transaction can also leave a file on disk. | Persist an ingestion job in the database/outbox, claim with leases, retry safely, and reconcile pending documents/files at startup. |
| **P1** | FAISS artifacts can be mixed across generations or models. | `FaissStore.build()` atomically replaces each of `index.faiss`, `mapping.json`, and `meta.json` separately. `ensure_index()` trusts `_loaded` or a successful load; it does not compare DB generation, active document set, model fingerprint, or query-vector dimension. | Build immutable generation directories and atomically switch one manifest; validate dimensions/model/version and DB generation before serving; rebuild or fail closed on mismatch. |
| **P1** | Upload buffering is unbounded by concurrency and stores the whole file in memory. | `save_upload()` incrementally reads but appends all bytes to a `bytearray` (up to configured 10 MB) before validation. Concurrent admin uploads multiply memory use. | Stream to a bounded temporary file, cap simultaneous ingestion, remove temporary files on every error path, and enforce proxy/server request limits as well as application limits. |
| **P2** | OpenAI citation validation is only syntactic. | `_citations_valid()` accepts an answer if it contains at least one in-range citation anywhere; it does not require every claim to cite, or check whether the cited text entails the claim. | Require citations per sentence/claim, reject malformed/unsupported citation patterns, and maintain grounded-answer tests using actual model responses when billing/API access is available. Keep passage fallback. |
| **P2** | Hash fallback can return weakly related passages. | `HashingEmbedder` uses 384-dimensional token hashing and lowers its cutoff to at most `0.05`; this is lexical overlap, not semantic similarity. | Expose the active backend prominently, alert on fallback, and evaluate thresholds per backend. Use sentence embeddings or a vector store for meaningful semantic retrieval. |
| **P2** | There is no executed retrieval/answer quality benchmark in this audit. | Existing evaluation questions are useful, but this environment lacks Python dependencies and a running DB/API; no current similarity scores, answer faithfulness results, or OpenAI outcomes can be claimed. | Run the reproducible evaluation after restoring dependencies and database, record run configuration, expected/retrieved sources and metrics, and keep answer-quality testing separate from retrieval recall. |
| **P2** | No OCR for scanned PDFs; public source excerpts may have no page. | `extract_pages()` raises `scanned_pdf_unsupported` when extracted text is under 20 characters; DOCX/TXT/CSV use `page_number=None`. | Keep scan failures visible to admins; add OCR only with clear confidence/page provenance. Treat missing page citations explicitly. |
| **P2** | Rate limiting is always process-local, including when Redis is configured. | `backend/app/core/rate_limit.py` stores counters in process memory. The optional Redis integration is used for realtime event fan-out, not rate-limit coordination. Public policy search and login/chat limits therefore multiply across workers. | Configure a shared rate-limit backend or edge limit before multi-worker/public deployment; verify forwarded-IP trust at the proxy boundary. |

## Audit coverage and evidence

### Frontend

- Reviewed `frontend/index.html`, `frontend/admin.html`, `frontend/js/app.js`, and `frontend/js/admin.js` by source inspection. API calls use same-origin fetch and unsafe text is generally inserted via `textContent`; no `innerHTML`, `eval`, or browser storage use was found in the reviewed scripts.
- Main storefront features route to matching APIs: catalogue/search, OTP login, orders/cancellation, returns, tickets, chat, notifications, and WebSocket updates. Admin UI includes order search/simulation, document upload/delete/reindex, tickets, returns/refunds, and analytics.
- No browser automation or manual UI interaction was possible; client rendering, focus/accessibility, and responsive behavior remain unverified at runtime.
- Prior “Open product” fix searches the catalogue by product name. The action data is emitted by the backend; the cache-busting script URL should be checked in the current checkout before browser validation.

### Backend, APIs, and database

- Source defines authenticated customer/admin routes for auth, orders, returns, support, admin operations, chat, notification/realtime, delivery webhooks, product catalogue and public policy browsing. SQLAlchemy models and one initial PostgreSQL migration are present.
- Ownership checks, role checks, cookie CSRF checks, one-use WebSocket ticket handling, order cancellation confirmation/version checks, webhook HMAC/timestamp checks, request-size middleware, and several response security headers are implemented in source.
- The supplied `DATABASE_URL` and database availability were not probed or printed. Schema migration state, data integrity, SQL query plans, isolation under concurrency, and live authorization responses remain unverified.
- The migration/models are PostgreSQL-oriented, but no pgvector column, extension, operator, or vector index exists. The current vector index is a filesystem FAISS artifact, not database state.

### RAG stages

1. **Ingestion:** admin upload endpoint accepts PDF, DOCX, TXT and CSV, validates extension/content type and selected file signatures, deduplicates by SHA-256, stores a file and document row.
2. **Extraction:** PyMuPDF, python-docx, CSV reader or text decoding. Tables are included for DOCX; scanned PDFs fail rather than silently indexing empty content.
3. **Chunking:** paragraph-aware word chunks, configured default 350 words and 50-word overlap, with page number retained when the extractor has one.
4. **Embeddings:** Sentence Transformers `all-MiniLM-L6-v2` in the default `auto` path if weights are available; otherwise deterministic 384-dimensional signed token hashing. Vectors are normalized.
5. **Index:** local FAISS `IndexFlatIP`; both document mapping and index metadata are stored beside it. SQL rows store chunk text, not the vectors.
6. **Retrieval:** query vector searches up to `3 * top_k` candidates, active `INDEXED` and non-superseded documents are revalidated against PostgreSQL, score threshold applied, and up to configured `top_k` passages returned.
7. **Answer:** rule-based intent routes policy questions to RAG. Optional OpenAI Chat Completions rewrites retrieved text with a “passages are data” prompt and citation markers; rejected/failed calls fall back to quoted retrieved passages. This is not OpenAI embedding or pgvector retrieval.

### Actual project-data snapshot

The checked-in `backend/data/index/meta.json` reports **7 documents, 8 chunks, 384 dimensions**, embedder kind `sentence`, model `sentence-transformers/all-MiniLM-L6-v2`, built at `2026-11-30T05:22:36.675354+00:00`. Its mapping groups chunks across the seven synthetic policy filenames. The upload directory contains seven corresponding policy text files (12,267 bytes total). See `index-snapshot.json` for mapping-derived per-document counts and file sizes. IDs and policy text are deliberately omitted.

This proves what the checked-in files say; it does **not** prove that the DB rows still match, that the artifacts are currently loadable, or that retrieval/answering works against a live service. This audit did not load FAISS or execute embeddings because Python dependencies are missing.

## Runtime verification status

- **Python tests:** not run. The project `.venv` is broken: its Python symlink target `/tmp/sa-tools/python/bin/python3.12` does not exist. System Python 3.13 lacks FastAPI, SQLAlchemy, FAISS, NumPy, pytest and sentence-transformers.
- **Frontend syntax checks:** not run in this audit pass; Node is available, but syntax parsing alone would not validate client behavior.
- **Database/API:** not run. No local API responded on `127.0.0.1:8000` or `:8001` during inspection.
- **Vector retrieval / embeddings / generated answers / OpenAI:** not run. No retrieval scores or generated responses are represented as actual results.
- `evaluation-results.json` uses `NOT_RUN` for all cases. `retrieval-logs.jsonl` records only inspection and blocked execution events; it contains no fabricated scores.

## Recommended next actions

1. **Restore Python environment and local DB first.** Follow `LOCAL_SETUP_GUIDE.md`; recreate the virtualenv and install `requirements.txt`, start PostgreSQL, migrate and seed. Do not use Docker (the project documentation states local PostgreSQL + Uvicorn is the supported path).
2. Run `cd backend && ../.venv/bin/python -m pytest -q`; save the actual command output and date. Then run the service and smoke `/api/products`, `/api/policies`, auth, a policy chat query, and admin upload/index/delete.
3. Add document visibility and ensure only explicitly public material is available to anonymous policy list/search and public retrieval.
4. Decide whether the required target is current local FAISS or PostgreSQL/pgvector. If pgvector is required, implement and migrate it rather than describing the current stack as pgvector.
5. Make indexing durable and index generations atomic/model-aware before production or multiple workers.
6. Validate OpenAI grounding with a funded test account and adversarial prompt-injection/unsupported-claim cases; never put API keys or customer data in audit snapshots.

## Local run and test instructions

Use `LOCAL_SETUP_GUIDE.md` for PostgreSQL installation and environment setup. The documented application commands are:

```bash
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/python -m seed.seed
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```bash
cd backend
../.venv/bin/python -m pytest -q
```

Open `http://127.0.0.1:8000/` and `/admin.html`. Upload only approved synthetic/public policy samples. Check the admin document state reaches `INDEXED`, query `/api/policies/search?q=...`, and check chat citations. Enable OpenAI only when a valid key and budget are deliberately configured; verify fallback with OpenAI disabled. Do not use `--reset` against data you need to retain.

## Snapshot artifacts

- `architecture.mmd` — source-derived system and actual FAISS/OpenAI flow.
- `database-relationships.mmd` — source-derived table relationship overview (no row data).
- `index-snapshot.json` — current persisted index metadata and mapping counts, with IDs/text omitted.
- `source-audit-snapshot.json` — code/data inventory and runtime availability facts.
- `evaluation-questions.json` — synthetic policy questions and expected source labels.
- `evaluation-results.json` — explicitly unrun evaluation results for this audit date.
- `retrieval-logs.jsonl` — snapshot inspection and runtime-blocked records, without customer data or secret values.

No API keys, database credentials, customer records, chat messages, or order data are included in these artifacts.
