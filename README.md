# ShopRAG-AI

A runnable ecommerce support demo: a storefront with a floating chatbot, a
PostgreSQL-backed support API, retrieval-augmented policy answers, realtime
shipment updates, and an admin dashboard.

Business answers are read from the authenticated customer's PostgreSQL rows.
Policy answers quote retrieved document passages with source and page
references. No business fact is hardcoded in the chatbot, and OpenAI is
disabled by default.

> **Historical verification (30 November 2026, before the pgvector migration):**
> Verified locally on macOS (x86_64), Python 3.12.16, PostgreSQL 16.2:
> migrations, seed, 133 pytest tests, live API, Sentence Transformer embeddings,
> FAISS retrieval with citations, public guest policy browsing, the full
> return→approval→refund→completion lifecycle, cross-customer isolation, admin
> authorization and a live WebSocket delivery event persisted and pushed without
> a refresh. The 200-user load target and Redis multi-worker mode remain unverified.
> Since then, pgvector policy retrieval was enabled and section-aware reindexing created
> 62 policy chunks; semantic product search now stores 300 product embeddings in PostgreSQL.
> Sentence Transformers is the active local embedder, and the configured OpenAI model has
> passed a live cited-answer check. The full automated suite has not been rerun after these
> changes; see [Known limitations](#known-limitations).

## Contents

- [Features](#features)
- [Stack](#stack)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Local setup](#local-setup)
- [Demo credentials and data](#demo-credentials-and-data)
- [Configuration](#configuration)
- [API overview and examples](#api-overview-and-examples)
- [Chatbot behaviour](#chatbot-behaviour)
- [Document RAG](#document-rag)
- [Realtime delivery events](#realtime-delivery-events)
- [Security controls](#security-controls)
- [Testing](#testing)
- [Demo walkthrough](#demo-walkthrough)
- [Operations](#operations)
- [Known limitations](#known-limitations)

## Features

- OTP login, short-lived access tokens, HttpOnly session cookie support,
  server-side session revocation and CSRF protection for cookie mutations.
- Customer-scoped orders, payments, shipments, returns, refunds and support
  tickets. Cross-customer IDs return 404, never another customer's data.
- Rule-based intent detection (24 intents) with entity extraction, conversation
  context and clarification for ambiguous orders. General policy questions are
  separated from customer-specific eligibility and status questions.
- Cancellation preview plus an expiring, order-version-bound confirmation token.
  Chat alone can never cancel; the final confirmation is an explicit API action.
- Return and exchange requests with delivery-window, item eligibility, duplicate
  prevention and pickup scheduling.
- Semantic product search over names, descriptions and variants, combined with exact live
  SQL filters for category, price, size, colour and stock.
- Public, read-only policy browsing for guests: `GET /api/policies` and
  `GET /api/policies/search` return indexed documents and cited passages without
  an account.
- Policy ingestion for PDF, DOCX, TXT and CSV, with validation, deduplication,
  chunking, pgvector retrieval and citations.
- Signed delivery webhook with timestamp/replay protection, event-ID
  deduplication and out-of-order handling.
- Transactional outbox, durable notifications and per-customer WebSocket fan-out.
- Responsive storefront, expandable chat, order/tracking/payment cards, source
  references, server-suggested follow-up chips, confirmation dialog, support
  tickets and an admin dashboard.
- Admin metrics, chatbot analytics, document upload/reindex/delete, ticket
  replies, return approval with refund creation, provider-confirmed refund
  completion and a demo delivery-event simulator.

## Stack

Python 3.11+ / 3.12, FastAPI, SQLAlchemy 2.0 async ORM, asyncpg, Alembic,
Pydantic v2, PostgreSQL 16 with pgvector, PyMuPDF, python-docx, Sentence Transformers
(`all-MiniLM-L6-v2`), HTML5/CSS3/vanilla JavaScript, Fetch, WebSockets,
pytest and Locust. Redis is optional for multi-worker deployments. OpenAI is
optional and off by default.

Pinned versions are in [`requirements.txt`](requirements.txt).

## Architecture

```mermaid
flowchart TD
 A[Storefront / admin UI] -->|Fetch + Bearer or cookie| B[FastAPI routes]
 A <-->|single-use ticket| W[WebSocket /ws/customer]
 B --> C[Auth, rate limits, CSRF, audit]
 B --> D[Business services]
 B --> E[Chatbot engine]
 D --> F[(PostgreSQL 16 + pgvector)]
 E --> D
 E --> G[Local embedding model]
 G --> F
 H[Uploaded policy chunks] --> F
 F --> I[Transactional outbox worker]
 I --> W
 F --> J[Durable notifications]
 J --> A
```

- `backend/app/api/routes/` — HTTP and WebSocket endpoints.
- `backend/app/services/` — orders, returns, auth, RAG ingestion, support,
  notifications/outbox, webhook ingestion and admin analytics.
- `backend/app/chatbot/` — intent/entity rules and the conversation manager.
- `backend/app/rag/` — extraction, chunking, embeddings, pgvector search, OpenAI
  adapter and retrieval service.
- `backend/app/models/` — 26 SQLAlchemy models; schema in the Alembic migration.
- `backend/app/realtime/` — WebSocket hub, tickets and outbox worker.
- `frontend/` — same-origin storefront and admin dashboard.

## Repository layout

```text
backend/
  app/{api,chatbot,core,database,models,rag,realtime,repositories,schemas,services}/
  migrations/versions/834048875c1d_initial_postgresql_schema.py
  seed/{seed.py,data.py}
  tests/                    129 tests
  alembic.ini
frontend/{index.html,admin.html,css/styles.css,js/app.js,js/admin.js}
policies/*.txt              7 seeded policy documents
policies/samples/           generated PDF + DOCX upload samples
scripts/generate_sample_policies.py
loadtests/locustfile.py
docs/ER_DIAGRAM.md
requirements.txt
.env.example
LOCAL_SETUP_GUIDE.md
PROJECT_PLAN.md            full build spec for the AI Shopping Assistant variant
```

## Local setup

The following sequence was used for the verified local run. It assumes a
PostgreSQL 16 server reachable through `DATABASE_URL`. A complete step-by-step
version with macOS installation commands, database inspection and
troubleshooting is in [`LOCAL_SETUP_GUIDE.md`](LOCAL_SETUP_GUIDE.md).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env:
#   DATABASE_URL=postgresql+asyncpg://YOUR_DB_USER:YOUR_DB_PASSWORD@127.0.0.1:5432/shopassist
#   JWT_SECRET=<openssl rand -hex 32>
#   DELIVERY_WEBHOOK_SECRET=<openssl rand -hex 32>
#   APP_ENV=demo
#   DEMO_OTP_CODE=123456
#   OPENAI_ENABLED=false          # change to true to use OpenAI
#   OPENAI_API_KEY=               # add your key when OPENAI_ENABLED=true
#   UPLOAD_DIR=./data/uploads

# pgvector must be enabled once per database by a PostgreSQL administrator.
# On a fresh Postgres.app install, the admin role is usually your macOS username.
psql -U YOUR_POSTGRES_ADMIN -d shopassist -c "CREATE EXTENSION IF NOT EXISTS vector;"

cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/alembic current          # b8c2f71d6a90 (pgvector head)

# First seed (idempotent; --reset is destructive and requires APP_ENV=demo)
../.venv/bin/python -m seed.seed --reset --yes

# Start the API from backend/ so the "app" package is importable
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/> and <http://127.0.0.1:8000/admin.html>.

Useful checks:

```bash
curl -s http://127.0.0.1:8000/api/products?limit=5&page=1
```

The database connection is checked during application startup; startup failures
are reported in the application log.

> If the first Sentence Transformers download is unavailable, start with
> `EMBEDDING_BACKEND=hash`. The demo remains functional with deterministic
> lexical embeddings; production should use `auto`/`sentence` with cached
> weights.

## Demo credentials and data

Demo authentication uses a fixed OTP and is **for local synthetic data only**.
The seed script creates all accounts; none are real users. The demo OTP is
`DEMO_OTP_CODE=123456` in your local `.env` (see `.env.example`).

| Account | Email | Login |
|---|---|---|
| Customers (200) | `<first><last>@demo.test`, e.g. `aaravsharma@demo.test` | OTP `123456` |
| Administrator | `admin@demo.test` | OTP `123456` |

If demo OTP is disabled, the seed script stores Argon2 password hashes; the
passwords are not used while `DEMO_OTP_ENABLED=true` in demo mode. The app
refuses to start with demo OTP enabled in production, so these logins are
local-only.

Seeded volume (verified from the running demo database):

| Table | Rows |
|---|---:|
| customers (200 + admin) | 201 |
| products | 300 |
| orders | 500 |
| order_items | 1,254 |
| payments | 500 |
| shipments | 359 |
| delivery_events | 1,669 |
| returns | 36 |
| refunds | 27 |
| support_tickets | 30 |
| uploaded_documents | 7 |
| document_chunks | 8 |
| notifications | 15 |

`aaravsharma@demo.test` has six orders. Four are useful in the walkthrough:

| Order | Status | Total |
|---|---|---|
| `ORD-100001` | DELIVERED | ₹11,996.00 |
| `ORD-100002` | PACKED (cancellable) | ₹20,594.00 |
| `ORD-100003` | SHIPPED (`SATRK900003`) | ₹2,198.00 |
| `ORD-100004` | DELAYED | ₹7,798.00 |

All records are synthetic. Payments and carriers are simulated; no card data or
real carrier API is involved.

## Configuration

Environment variables are validated by `backend/app/core/config.py`; see
[`.env.example`](.env.example) for the full annotated list.

| Variable | Purpose | Demo default |
|---|---|---|
| `APP_ENV` | `demo`, `test` or `production` | `demo` |
| `APP_ORIGIN` | Same-origin browser origin | `http://localhost:8000` |
| `DATABASE_URL` | asyncpg SQLAlchemy URL | local PostgreSQL |
| `JWT_SECRET` | HS256 signing secret (32+ random bytes) | must be replaced |
| `ACCESS_TOKEN_TTL_MINUTES` | Access-token lifetime | `60` |
| `DEMO_OTP_ENABLED`, `DEMO_OTP_CODE` | Passwordless demo login | `true`, `123456` |
| `OTP_TTL_MINUTES`, `OTP_MAX_ATTEMPTS` | Challenge limits | `5`, `5` |
| `DELIVERY_WEBHOOK_SECRET` | HMAC secret for delivery events | must be replaced |
| `DELIVERY_WEBHOOK_TOLERANCE_SECONDS` | Allowed clock skew | `300` |
| `OPENAI_ENABLED`, `OPENAI_API_KEY`, `OPENAI_MODEL` | Optional grounded wording. Set `OPENAI_ENABLED=true` and put your key in `OPENAI_API_KEY` to turn it on; restart the server after the change. | `false`, empty, `gpt-5.4-mini-2026-03-17` |
| `EMBEDDING_MODEL`, `EMBEDDING_BACKEND` | Local embeddings | `all-MiniLM-L6-v2`, `auto` |
| `UPLOAD_DIR` | Uploaded policy files | `./data/uploads` (→ `backend/data/uploads`) |
| `RAG_CHUNK_WORDS`, `RAG_CHUNK_OVERLAP`, `RAG_TOP_K` | Chunking and retrieval | `350`, `50`, `4` |
| `RETURN_WINDOW_DAYS` | Return eligibility window | `7` |
| `REFUND_ESTIMATE_BUSINESS_DAYS` | Displayed refund estimate | `7` |
| `ACTIVE_CHAT_WINDOW_MINUTES` | Admin "active chats" window | `30` |
| `CORS_ORIGINS` | Comma-separated allowlist | localhost origins |
| `REDIS_URL` | Optional Redis event bridge | empty (single worker) |
| `OUTBOX_POLL_SECONDS`, `OUTBOX_MAX_ATTEMPTS` | Outbox worker | `0.5`, `8` |
| `CLEANUP_INTERVAL_SECONDS` | Expired OTP/ticket/session/idempotency sweep | `300` |

Secrets must never be committed. `.env` is gitignored.

## API overview and examples

All JSON errors use:

```json
{"error": {"code": "order_not_found", "message": "Order not found", "details": null},
 "request_id": "..."}
```

| Method | Endpoint | Auth |
|---|---|---|
| POST | `/api/auth/login`, `/api/auth/verify-otp`, `/api/auth/logout` | public / token |
| GET | `/api/auth/me` | customer/admin |
| POST | `/api/auth/realtime/ticket` | customer/admin |
| GET | `/api/orders`, `/api/orders/{id}` | customer |
| GET | `/api/orders/{id}/status`, `/tracking`, `/payment`, `/refund` | customer |
| POST | `/api/orders/{id}/cancel/preview`, `/cancel` | customer |
| GET | `/api/orders/{id}/returns/eligibility` | customer |
| POST/GET | `/api/returns`, `/api/returns/{id}` | customer |
| GET | `/api/products`, `/api/products/search`, `/api/products/{id}/availability` | public |
| GET | `/api/policies`, `/api/policies/search?q=` | public |
| POST | `/api/chat/session`, `/api/chat/message`; GET `/api/chat/history` | customer |
| POST/GET | `/api/support/tickets`, `/api/support/tickets/{id}` | customer |
| GET | `/api/notifications` | customer |
| GET | `/api/admin/dashboard`, `/chatbot/analytics`, `/orders`, `/tickets`, `/documents` | admin |
| POST | `/api/admin/tickets/{id}/reply`, `/documents/upload`, `/documents/reindex`, `/simulate/delivery`, `/orders/{id}/simulate-delivery` | admin |
| DELETE | `/api/admin/documents/{id}` | admin |
| GET | `/api/admin/returns`, `/api/admin/refunds` | admin |
| POST | `/api/admin/returns/{id}/approve`, `/api/admin/refunds/{id}/complete` | admin |
| POST | `/api/webhooks/delivery` | HMAC signature |
| WS | `/ws/customer?ticket=...` | single-use ticket |

Interactive schemas and request bodies are in Swagger at `/docs`.
`POST /api/admin/orders/{order_id}/simulate-delivery` takes the order id in the
path, so its body only needs `status`; a body `order_id` that disagrees with the
path returns `422 order_id_mismatch`, and the body-scoped
`/api/admin/simulate/delivery` returns `422 order_id_required` without one.

### Login and chat

```bash
BASE=http://127.0.0.1:8000
DEMO_OTP=<value of DEMO_OTP_CODE in your .env>

CHALLENGE=$(curl -s -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"email":"aaravsharma@demo.test"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["challenge_id"])')

TOKEN=$(curl -s -X POST "$BASE/api/auth/verify-otp" \
  -H 'Content-Type: application/json' \
  -d "{\"challenge_id\":\"$CHALLENGE\",\"code\":\"$DEMO_OTP\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s -X POST "$BASE/api/chat/message" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"message":"Where is my latest order?","idempotency_key":"chat-turn-001"}'
```

For client retries, an optional `idempotency_key` replays the original response
for the same customer and request. Reusing the key with a different request
returns `409 idempotency_key_reused`.

Verified response (abridged):

```json
{
  "answer": "Order ORD-100002 is Packed. It has not been handed to a carrier yet, so there is no tracking number or carrier timeline to show.",
  "intent": "TRACK_SHIPMENT",
  "confidence": 0.9,
  "cards": [{"type": "order", "data": {"order_number": "ORD-100002", "status": "PACKED", "can_cancel": true}}],
  "sources": [],
  "actions": [{"type": "open_order", "label": "View order", "order_id": "..."}],
  "session_id": "...",
  "llm_used": false
}
```

Follow-ups can reuse the returned `session_id`:

```bash
curl -s -X POST "$BASE/api/chat/message" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"When will it arrive?","session_id":"<session-id>"}'
```

### Products and cancellation preview

```bash
curl -s "$BASE/api/products?max_price=100000&in_stock=true"

ORDER_ID=$(curl -s "$BASE/api/orders" -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["items"][0]["id"])')

curl -s -X POST "$BASE/api/orders/$ORDER_ID/cancel/preview" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{}'
```

The preview returns `eligible`, `reason`, itemised `consequences` and a
`confirmation_token` that expires in 300 seconds. A cancellation requires that
token, the current order version and an idempotency key. Calling chat with
"cancel my order" only produces the preview; it never cancels.

### Admin

```bash
DEMO_OTP=<value of DEMO_OTP_CODE in your .env>
ADMIN_CHALLENGE=$(curl -s -X POST "$BASE/api/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"admin@demo.test"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["challenge_id"])')
ADMIN_TOKEN=$(curl -s -X POST "$BASE/api/auth/verify-otp" -H 'Content-Type: application/json' \
  -d "{\"challenge_id\":\"$ADMIN_CHALLENGE\",\"code\":\"$DEMO_OTP\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s "$BASE/api/admin/dashboard" -H "Authorization: Bearer $ADMIN_TOKEN"
```

Verified dashboard metrics on the seeded demo: 500 orders, 279 delivered,
67 shipped/out-for-delivery, 13 delayed, 200 customers, 300 products,
₹34,73,224.00 revenue.

### Signed delivery webhook

Signature = `HMAC-SHA256(secret, "<timestamp>.<raw body>")`, hex encoded, with
`X-Timestamp` and `X-Signature` headers. Timestamps older than 300 seconds are
rejected. `event_id` is unique in the database; duplicates return
`{"status": "duplicate"}`. Older events are stored but not applied
(`{"status": "accepted_stale"}`), and illegal state transitions return 409.

```python
import hashlib, hmac, json, time

body = json.dumps({
    "event_id": "evt-demo-1",
    "tracking_number": "SATRK900003",
    "status": "OUT_FOR_DELIVERY",
    "occurred_at": "2026-11-27T12:00:00+00:00",
    "location": "Demo hub",
}, separators=(",", ":")).encode()
timestamp = str(int(time.time()))
signature = hmac.new(b"<DELIVERY_WEBHOOK_SECRET>", f"{timestamp}.".encode() + body,
                     hashlib.sha256).hexdigest()
# POST body to /api/webhooks/delivery with X-Timestamp / X-Signature
```

## Chatbot behaviour

Intent rules and entities live in `backend/app/chatbot/intent.py`; handlers and
conversation state live in `engine.py`. Supported intents: `ORDER_STATUS`,
`ORDER_HISTORY`, `ORDER_DETAILS`, `TRACK_SHIPMENT`, `DELIVERY_ESTIMATE`,
`DELIVERY_DELAY`, `PAYMENT_STATUS`, `CANCEL_ORDER`, `RETURN_ELIGIBILITY`,
`RETURN_REQUEST`, `RETURN_STATUS`, `REFUND_STATUS`, `PRODUCT_SEARCH`,
`PRODUCT_PRICE`, `PRODUCT_AVAILABILITY`, `SHIPPING_POLICY`, `RETURN_POLICY`,
`REFUND_POLICY`, `CANCELLATION_POLICY`, `WARRANTY_POLICY`, `GENERAL_POLICY`,
`CREATE_SUPPORT_TICKET`, `GREETING`, `UNKNOWN`.

Every response carries `message_id`, `session_id`, `intent`, `answer`,
`response_type`, `data`, `cards`, `sources`, `actions`, `suggested_questions`,
`llm_used` and `timestamp`. `response_type` is one of `text`, `order_card`,
`tracking_timeline`, `payment_card`, `refund_card`, `product_list`,
`policy_answer`, `clarification`, `confirmation` or `support_ticket`.

- Personal questions resolve the authenticated customer's order, latest order or
  a conversation follow-up; ambiguity returns a numbered clarification list.
- Policy questions retrieve passages and quote them with the document name and
  page. No passage means an explicit "I will not guess" answer plus a ticket
  action.
- "Yes"/"no" only clears or confirms the pending cancellation dialog. A plain
  "yes" never cancels.
- Unknown questions never fabricate an answer; they offer human support.
- Each response's `suggested_questions` replace the chat's follow-up chips, so
  the offered next steps match the intent that was just answered.

## Document RAG

1. Admin uploads PDF/DOCX/TXT/CSV (size/MIME/extension checks, safe filename,
   SHA-256 deduplication).
2. Extraction runs off the event loop: PyMuPDF page text, DOCX paragraphs and
   tables, or text/CSV. PDFs with no extractable text are marked `FAILED`
   ("scanned PDF") rather than silently indexed.
3. Text is chunked by paragraph with configurable word overlap and page
   metadata, persisted in `document_chunks`.
4. Embeddings are generated locally and stored on each `document_chunks` row
   in PostgreSQL's `vector(384)` column. An HNSW cosine index accelerates search.
5. Retrieval filters superseded/failed documents, applies the relevance
   threshold and returns exact passage text, source name, document ID and page.

Upload and reindex:

```bash
curl -s -X POST "$BASE/api/admin/documents/upload" \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -F "file=@policies/samples/returns_policy.pdf"

curl -s "$BASE/api/admin/documents" -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s -X POST "$BASE/api/admin/documents/reindex" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{}'
```

Generate the sample upload files with:

```bash
.venv/bin/python scripts/generate_sample_policies.py
```

The seeded seven policy documents cover shipping, returns, refunds,
cancellation, warranty, FAQ and terms. The optional OpenAI adapter only rewrites
retrieved policy passages, validates `[n]` citations against the passages and
returns the retrieval-only answer on any error, timeout, missing key or invalid
citation. It has no tools and cannot mutate business data.

## Realtime delivery events

1. A signed webhook is verified and its event is inserted with `event_id`
   uniqueness in one transaction with the shipment/order update and an outbox
   row.
2. After commit, the outbox worker publishes the notification. Publishing never
   happens before commit.
3. A browser obtains a 60-second single-use WebSocket ticket from
   `POST /api/auth/realtime/ticket`, then connects to
   `ws://127.0.0.1:8000/ws/customer?ticket=...`.
4. The hub sends events only to the matching customer, plus a heartbeat and a
   `pong` for client pings. Missed events remain available through
   `GET /api/notifications` for reconnect/reload.
5. With `REDIS_URL` set, published events are bridged across workers; without
   it, run a single app worker (documented single-worker limitation).

Admin dashboard → **Delivery simulator** changes a known shipment; the customer
page updates without a refresh. Admin → **Returns and refunds** approves a
requested return (creating its refund) and marks that refund completed with a
provider reference, emitting `RETURN_APPROVED`, `REFUND_INITIATED` and
`REFUND_COMPLETED`.

Produced event types: `ORDER_SHIPPED`, `OUT_FOR_DELIVERY`, `ORDER_DELIVERED`,
`DELIVERY_DELAYED`, `ORDER_CANCELLED`, `RETURN_APPROVED`, `REFUND_INITIATED` and
`REFUND_COMPLETED`. `ORDER_CONFIRMED`, `ORDER_PACKED`, `PAYMENT_SUCCESS` and
`PAYMENT_FAILED` are catalogued but have no producer in this demo, because
checkout/payment collection and warehouse packing are out of scope.

## Security controls

- Argon2 password hashes, HS256 JWTs with `jti`, database-backed sessions and
  logout revocation. Expired/revoked tokens fail closed.
- OTP challenges are hashed, single-use, attempt-limited, expiring and
  rate-limited. Mock OTP is only accepted in demo/test mode.
- Cookie-authenticated mutations require the CSRF double-submit token and a
  same-origin `Origin`/`Referer`; Bearer mutations are same-origin checked too.
- Every customer query includes `customer_id`; cross-customer order, return,
  ticket, chat-session and WebSocket access is rejected. Admin routes require
  the `admin` role server-side.
- Delivery webhooks use HMAC-SHA256, timestamp tolerance and unique event IDs.
- Uploads are extension/MIME/size validated, renamed, stored outside the static
  mount and never executed. Extraction is treated as untrusted data.
- Strict CSP (`script-src 'self'`, `style-src 'self'`, no inline scripts),
  CORS allowlist, request-size limits, structured JSON logs with request IDs and
  redaction of authorization/cookie/secret fields, and audit logs.
- Cancellation rechecks eligibility under a row lock and uses optimistic
  version checks plus actor-scoped idempotency keys.
- Frontend renders untrusted text with `textContent`, not HTML injection.

## Testing

```bash
cd backend
../.venv/bin/pytest -p no:warnings
```

Verified result:

```text
129 passed in 85.50s
```

Test files:

| File | Covers |
|---|---|
| `test_intent.py` | Intent priority, entities, policy vs personal refund, unknown |
| `test_contract.py` | New intents, documented response fields, document delete, removed health endpoints, admin simulator path route, public policy browsing |
| `test_after_sales.py` | Admin return approval, refund creation and completion, reference conflict, customer denial, expired-row cleanup |
| `test_auth.py` | OTP one-time/expiry/attempts, logout revocation, roles, CSRF |
| `test_orders.py` | Ownership, cancel preview/confirmation, idempotency, race |
| `test_returns.py` | Eligibility, window, non-returnable, duplicate, exchange, refund |
| `test_products.py` | Public catalogue, SQL filters, stock, pagination bounds |
| `test_chat.py` | DB answers, context, latest-order precedence, idempotent retries, ambiguity, RAG citations, safe fallback, session isolation |
| `test_rag.py` | Validation, chunk overlap, off-loop model initialization, TXT/DOCX/PDF, scanned PDF, dedupe, reindex |
| `test_webhook.py` | Signature, stale timestamp, duplicate, out-of-order, transitions |
| `test_websocket.py` | Ticket single-use, unauthenticated close, per-customer isolation |
| `test_admin.py` | Dashboard metrics, analytics, ticket reply, customer denial |
| `test_openai.py` | Disabled/missing key, citation validation, no-LLM path |

The suite uses a separate `shopassist_test` database, `NullPool`, a temporary
upload directory and `EMBEDDING_BACKEND=hash`. Tables are truncated
between tests, so it does not modify demo data.

### Load testing

`loadtests/locustfile.py` contains authenticated shoppers (products, orders,
chat, notifications) and a WebSocket client user. The target is 200 concurrent
users; **no 200-user capacity result was measured here**.

```bash
locust -f loadtests/locustfile.py --host http://127.0.0.1:8000 \
  --headless -u 200 -r 10 -t 5m --csv /tmp/shopassist
```

A 15-second, 5-user smoke run verified that the script logs in, browses, chats
and opens WebSockets. It is not a capacity measurement: one of five simultaneous
logins from the same IP received HTTP 429 from the login rate limiter. A
same-host 200-user run will hit that limiter unless the load is distributed or
the demo rate limits are tuned. Report p50/p95/p99, throughput, error rate,
database latency and connection stability from a real run; do not claim 200-user
support without one.

## Demo walkthrough

1. Open <http://127.0.0.1:8000/> and log in as `aaravsharma@demo.test` with the
   `DEMO_OTP_CODE` from your `.env`.
2. Ask **"Where is my latest order?"** — the answer and card come from
   `ORD-100002` in PostgreSQL.
3. Ask **"When will it arrive?"** in the same chat — the follow-up uses session
   context and refuses to invent an ETA when no shipment exists.
4. Ask **"Where is order ORD-100003?"** — carrier, tracking number
   `SATRK900003`, last update and ETA are read from shipment/event rows.
5. Ask **"What is my payment status for ORD-100002?"** and **"What is my refund
   status for ORD-100001?"**.
6. Ask **"Show shoes under ₹2000"** or **"I need something to listen to music on my commute"** —
   semantic product retrieval ranks catalogue matches, while PostgreSQL applies exact price,
   category, variant and current-stock filters.
7. Open the admin page as `admin@demo.test`. Upload
   `policies/samples/returns_policy.pdf`, wait for `INDEXED`, then ask
   **"Can I return an item after five days?"** and check the cited
   `returns_policy.pdf` passage/page.
8. On the same admin page, simulate `OUT_FOR_DELIVERY` for `ORD-100003`. The
   customer page receives the update over WebSocket without a refresh.
9. In customer chat, ask to cancel `ORD-100002`: inspect the preview and
   consequences, then confirm only if intended. Submit a return for
   `ORD-100001` from the orders panel. On the admin page, **Returns and
   refunds** → **Approve** creates the refund; **Mark completed** records the
   provider reference. The customer order view and chat then report the refund
   as completed.
10. Ask an unrelated question ("What is the meaning of life?") and use the
    offered support action to open a ticket; view it and the analytics in admin.
11. Log in as `ananyasharma@demo.test` and confirm that `aaravsharma@demo.test`'s order IDs are
    not accessible (404), including chat session IDs.

## Operations

- **Persistence:** PostgreSQL stores application data, document chunks, and their
  pgvector embeddings. Uploaded source files live in `backend/data/uploads`.
  Restarting the API keeps everything; re-running the seed without `--reset` is idempotent.
- **Backup:** `pg_dump -Fc shopassist > shopassist.dump`; restore into an empty
  database with `pg_restore`. Back up `backend/data/uploads/` with the database.
  Rebuild vectors from stored text with `/api/admin/documents/reindex`.
- **Recovery:** migrations are forward-only; run `alembic upgrade head` after a
  restore. The outbox worker retries unpublished rows; inspect `outbox` for
  attempts/errors.
- **Production hardening:** set `APP_ENV=production`, strong random secrets,
  HTTPS, `COOKIE_SECURE=true`, disable demo OTP, replace the demo login with a
  real identity/OTP provider, put Nginx/TLS in front, restrict CORS, add Redis
  before scaling beyond one worker, and monitor the rate limiter and connection
  pool. Do not expose demo authentication or synthetic data publicly.

## Known limitations

- **Four catalogued events have no producer:** `ORDER_CONFIRMED`,
  `ORDER_PACKED`, `PAYMENT_SUCCESS` and `PAYMENT_FAILED` would need warehouse or
  payment-provider actions that this demo does not implement. The other eight
  event types are produced and persisted.

- **Sentence Transformers verified with cached weights:** the 30 Nov 2026 run
  loaded `all-MiniLM-L6-v2` and indexed the seven demo policies with dense
  vectors (`embedder: sentence`). A first run without cached weights still falls
  back to the deterministic `hash` embedder; reindex once the model is available.
- **No measured 200-user capacity:** only a 5-user smoke run was executed. Login
  rate limiting is per client IP, so a same-host 200-user Locust run requires
  distributed load generation or tuned limits. No latency or throughput claims
  are made.
- **OpenAI enabled but not serving:** a key is configured
  (`OPENAI_ENABLED=true`) and OpenAI accepted it (`GET /v1/models` → 200), but
  the account returns `429 insufficient_quota`
  (`credit_balance_exhausted`). Every policy answer therefore falls back to
  verbatim passages with citations, and no grounded rewrite has been seen end to
  end. Add credits and re-ask a policy question; no code change is needed.
  The application logs failures; citation validation, timeout handling and
  retrieval fallback are unit-tested.
- **Redis multi-worker bridge unexercised:** single-worker WebSocket fan-out is
  verified; `REDIS_URL` cross-worker delivery is implemented but not tested.
- **No OCR:** image-only/scanned PDFs are detected and reported as failed rather
  than transcribed.
- **Demo integrations:** carriers and payments are simulated; there is no real
  carrier or payment-provider integration, and no checkout/payment collection.
- **Guest order tracking is disabled** (browsing products and policies remains
  public); there is no verified-additional-credential guest flow.
- **Frontend checks:** routes and assets returned 200 and the suite exercises
  the APIs end to end, but no automated browser/visual regression suite is
  included.
- **Rate limiting is in-process** by default; multiple workers need the Redis
  path for a shared view.
