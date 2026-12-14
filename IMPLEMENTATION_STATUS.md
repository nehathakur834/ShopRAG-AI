# Implementation Status — ShopAssist Live

**Audit date:** 30 November 2026
**Scope:** existing project at `shopassist-live` (FastAPI + PostgreSQL + vanilla JS).
**Rule followed:** extend and repair the existing implementation; no rewrite, no new architecture.

## 1. Summary

The project was already a substantial, working implementation rather than a scaffold:
PostgreSQL models and one Alembic migration, an async service layer, a rule-based
chatbot, local FAISS RAG, a transactional outbox + WebSocket fan-out, a storefront
and an admin dashboard, plus a 105-test suite.

This audit found four requirement gaps and one environment failure. All four code
gaps were implemented in this pass:

| Gap (from the requirements) | Status |
|---|---|
| Chat response lacked `response_type`, `data`, `suggested_questions`, `timestamp` | **Implemented** |
| Intents `ORDER_DETAILS`, `DELIVERY_DELAY`, `RETURN_ELIGIBILITY`, `CANCELLATION_POLICY`, `GENERAL_POLICY` missing | **Implemented** |
| `DELETE /api/admin/documents/{document_id}` missing | **Implemented** |
| `POST /api/admin/orders/{order_id}/simulate-delivery` path missing (only body-scoped route existed) | **Implemented** as an alias |
| `/health`, `/ready` top-level endpoints (only `/api/health` existed) | **Implemented** as aliases |

The local toolchain had also disappeared: `.venv` pointed at a deleted
`/tmp/py312`, and PostgreSQL was not installed. The interpreter was
restored from Homebrew `python@3.12` (same 3.12.16 build the venv expected), and
PostgreSQL 16 was installed locally for verification. No project data was deleted.

## 2. Existing working features (preserved)

**Authentication and authorization**
- OTP challenge flow (`/api/auth/login`, `/api/auth/verify-otp`) with hashed,
  single-use, attempt-limited, expiring challenges.
- HS256 access tokens with `jti`, database-backed sessions, logout revocation,
  HttpOnly cookie + CSRF double-submit, Bearer-token support.
- `admin` / `customer` role checks server-side; every customer-scoped query
  includes `customer_id` and returns 404 (not 403) for another customer's IDs.
- Single-use, 60-second WebSocket tickets; tokens are never placed in WS URLs.

**Business APIs**
- Orders: list, detail, status, tracking, payment, refund, cancellation preview
  and a transactional cancellation bound to an expiring confirmation token,
  order version and idempotency key. Cancellation is never performed by chat.
- Returns: eligibility, window validation, item eligibility, duplicate
  prevention, pickup scheduling, exchange requests.
- Products: exact SQL filtering by query, category, price range, size, colour
  and stock, with pagination and public access.
- Support tickets: create/list/detail, admin reply, status transitions.
- Notifications: durable rows plus per-customer WebSocket delivery.

**Chatbot**
- Rule-based intent detection with priorities, confidence and entity extraction
  (order/return/refund/ticket numbers, price ranges, sizes, colours, categories).
- Conversation context persisted in `chat_sessions.context`; ambiguous orders
  produce a numbered clarification instead of a guess; follow-ups reuse the last
  order; cross-customer session IDs return 404.
- Business answers come from PostgreSQL; policy answers come from FAISS
  retrieval with document/page citations; unknown questions return a safe
  fallback and a support-ticket action.

**RAG**
- PDF (PyMuPDF), DOCX (python-docx), TXT and CSV extraction off the event loop,
  scanned-PDF detection (`FAILED`, OCR required), SHA-256 deduplication,
  paragraph-aware chunking with overlap, local embeddings
  (`all-MiniLM-L6-v2`, deterministic hash fallback), atomic FAISS rebuild and
  persistence, relevance threshold, document metadata joined from PostgreSQL.

**Realtime**
- Delivery webhook with HMAC-SHA256, timestamp tolerance, unique event IDs,
  stale-event handling and legal-transition checks. Events are committed before
  the outbox publishes. Per-customer fan-out, heartbeat, replay of missed
  notifications, admin delivery simulator.

**Frontend**
- Storefront with catalogue, filters, login, orders, cancellation dialog,
  returns, support tickets, notifications and a floating chat with cards,
  typing indicator, sources and reconnect.
- Admin dashboard with metrics, order search, delivery simulation, document
  upload/reindex/status and chatbot analytics.
- All untrusted text is rendered with `textContent`; CSP forbids inline scripts.

**Infrastructure**
- Alembic, idempotent seed, `.env.example`, `.gitignore`,
  7 policy documents, Locust file, ER diagram, README and local setup guide.

## 3. Implemented in this pass

| File | Change |
|---|---|
| `backend/app/models/enums.py` | Added 5 intents: `ORDER_DETAILS`, `DELIVERY_DELAY`, `RETURN_ELIGIBILITY`, `CANCELLATION_POLICY`, `GENERAL_POLICY` |
| `backend/app/chatbot/intent.py` | Added prioritized rules that separate general policy from customer-specific eligibility, delays, order details and cancellation policy |
| `backend/app/chatbot/engine.py` | New handlers `_order_details`, `_delivery_delay`, `_return_eligibility`; routed new policy intents to RAG; standardized response fields (`response_type`, `data`, `suggested_questions`, `timestamp`) |
| `backend/app/schemas/chat.py` | Documented response contract fields |
| `backend/app/services/document_service.py` | `delete_document()` removes chunks, row, stored file and rebuilds the FAISS index |
| `backend/app/api/routes/admin.py` | `DELETE /api/admin/documents/{document_id}`; `POST /api/admin/orders/{order_id}/simulate-delivery` alias |
| `backend/app/api/routes/health.py`, `router.py` | `/health`, `/ready` aliases beside `/api/health`, `/api/ready` |
| `backend/tests/test_contract.py` | 4 new tests: extended intents/policy separation, response contract, new policy routing, document deletion, health aliases |
| `.venv/pyvenv.cfg`, `.venv/bin/python3.12` | Repaired interpreter path to the installed Homebrew Python 3.12.16 |

No database migration was needed: the new behaviour uses existing tables and
columns. No existing endpoint was removed or renamed.

## 4. Test and runtime status

Measured on 30 November 2026 (full detail in [TEST_REPORT.md](TEST_REPORT.md)):

- Alembic upgraded an empty PostgreSQL 16.2 database to `834048875c1d`.
- Seed created 201 customers, 300 products, 500 orders, 1,254 order items,
  500 payments, 359 shipments, 1,669 delivery events, 36 returns, 27 refunds,
  30 tickets, 7 policy documents and 8 chunks, using the real
  `all-MiniLM-L6-v2` embedder.
- `pytest`: **122 passed in 57.82s** (0 failed, 0 skipped).
- Live smoke: login, latest order, contextual follow-up, RAG answer with 4 cited
  sources, SQL product search, cross-customer 404, admin 403, admin dashboard,
  WebSocket `OUT_FOR_DELIVERY` event received without refresh and persisted.
  Result: PASS.
- The 200-user load run, a live OpenAI key and Redis multi-worker mode remain
  unexecuted (see TEST_REPORT.md §4).

## 4a. Follow-up audit pass (30 November 2026)

A second audit re-checked the delivered endpoints and UI against the brief. Three
real gaps were found and fixed:

| Finding | Fix |
|---|---|
| `POST /api/admin/orders/{order_id}/simulate-delivery` returned `422` without `order_id` in the body because the request schema required it | `order_id` is now optional; the body-scoped route returns `422 order_id_required` when omitted, and the path route rejects a conflicting body id with `422 order_id_mismatch` |
| The admin document list had no way to call `DELETE /api/admin/documents/{id}` | Each document row in `frontend/js/admin.js` now has a Delete button with a confirmation prompt that refreshes the list and dashboard |
| Chat responses returned `suggested_questions` but the storefront kept showing its static chips | `frontend/js/app.js` replaces the chips with the server's suggestions after each reply |

Three regression tests were added to `backend/tests/test_contract.py` (path route
with order id only in the URL, missing body id, mismatched body id). The full
suite passed afterwards: **122 passed in 57.82s**. A live run against the seeded
demo confirmed `200 applied` for the path route and both `422` error codes.

## 4b. Master-prompt pass (30 November 2026)

The consolidated master prompt was re-read against the running project. Two
gaps remained; one was closed and one is blocked externally.

| Finding | Outcome |
|---|---|
| Guests could browse products but not policies, although the actor table grants "browse products and public policies" and the README claimed policies were public | Added public `GET /api/policies` and `GET /api/policies/search` (`backend/app/api/routes/policies.py`), read-only, no storage paths, per-IP rate limit, 2 new tests |
| The optional OpenAI rewrite had never been exercised with a real key | Key configured server-side and `OPENAI_ENABLED=true`; the adapter now records its last outcome and `/api/health/details.openai` exposes it. The key is accepted (`GET /v1/models` → 200) but chat completions return `429 insufficient_quota` (`credit_balance_exhausted`), so the rewrite stays **blocked by account billing**; fallback to cited passages verified |

Supporting checks: full suite **124 passed in 53.85s**; live `GET /api/policies`
returned 7 documents, `/api/policies/search` returned `returns_policy.txt`, and
a policy chat with OpenAI enabled returned `llm_used: false` with 4 cited
sources (the documented fallback).

The secret is stored only in the gitignored `.env`, never in source, docs,
frontend code or logs. `.env.example` keeps an empty placeholder.

## 4c. Full-scope implementation pass (30 November 2026)

A final traceability pass over the consolidated specification implemented the
remaining functional gaps.

| Requirement | Before | Now |
|---|---|---|
| Return lifecycle beyond "requested" (Phase 2/5, FR-06/07) | A return could never leave `REQUESTED`; no admin approval, no refund completion, so `RETURN_APPROVED` and `REFUND_COMPLETED` were declarative only | `GET /api/admin/returns`, `POST /api/admin/returns/{id}/approve`, `GET /api/admin/refunds`, `POST /api/admin/refunds/{id}/complete`; approval creates the refund from the captured payment and returned items, completion updates the payment to `REFUNDED`/`PARTIALLY_REFUNDED`, both emit audit rows, notifications and outbox events. Approval and completion are idempotent; duplicate provider references return `409 refund_reference_conflict` |
| Scheduled cleanup of expired auth artefacts (Phase 1) | Expiry indexes existed but nothing deleted expired rows | `backend/app/services/maintenance.py` runs at startup and every `CLEANUP_INTERVAL_SECONDS` (default 300) to delete expired OTP challenges, WS tickets, auth sessions and idempotency keys |
| CSV upload coverage (Phase 4, FR-09) | CSV extraction existed but was untested | `test_extract_csv_rows` verifies header/row joining through `extract_pages` |
| Admin UI for after-sales | No screen for returns/refunds | Admin dashboard "Returns and refunds" panel with Approve and Mark completed actions, refreshed with the dashboard |

Live evidence and test counts are in [TEST_REPORT.md](TEST_REPORT.md) §3.3;
the full suite is **129 passed in 85.50s**.

Catalogue events still without a producer (`ORDER_CONFIRMED`, `ORDER_PACKED`,
`PAYMENT_SUCCESS`, `PAYMENT_FAILED`) require warehouse or payment-provider
operations that are explicitly outside this demo's scope; this is recorded in
the README limitations rather than simulated silently.

## 5. Remaining limitations (not defects in the requested scope)

- **Docker support removed (30 November 2026, at the user's request).** The
  Dockerfile and Compose stack were deleted; local PostgreSQL + Uvicorn, as
  described in `LOCAL_SETUP_GUIDE.md`, is the only supported path.
- **`all-MiniLM-L6-v2` weights may not be downloadable offline.** The demo falls
  back to `EMBEDDING_BACKEND=hash` deterministically; set `auto`/`sentence` once
  the model is cached. Retrieval quality with hash embeddings is lexical.
- **No measured 200-user capacity.** Only a Locust smoke run is meaningful
  locally; per-IP login rate limits would also throttle a same-host run.
- **OpenAI path is opt-in and was not exercised with a live key.**
  Citation validation and fallback-to-retrieval are unit tested.
- **Redis multi-worker bridge is implemented but not load-tested.** Run a single
  Uvicorn worker for the demo.
- **No OCR** for scanned PDFs; they are reported as `FAILED`, not indexed.
- **Simulated integrations.** Carriers and payments are synthetic; no real
  carrier, payment collection or GPS tracking exists, and the UI says so.

## 6. Priority for the next iteration

1. Cache the sentence-transformer model and re-measure retrieval quality.
2. Run a distributed 200-user Locust test and publish p50/p95/error rate.
3. Add a live OpenAI key test (grounding + citation rejection).
4. Optional: Redis Pub/Sub test with two Uvicorn workers.
6. Optional: OCR (Tesseract) for scanned PDFs.
