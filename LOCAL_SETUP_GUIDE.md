# ShopRAG-AI — Local Setup Guide (macOS, native)

The original setup was recorded on **30 November 2026**. RAG architecture and machine
state sections were updated on **2 December 2026** for PostgreSQL/pgvector. Earlier test
results refer to the pre-migration FAISS version and have not been rerun.

- Machine: macOS 14.5, Intel (`x86_64`), Homebrew prefix `/usr/local`
- Python: 3.12.16 in `.venv` (Homebrew `python@3.12`)
- PostgreSQL: Postgres.app 17, port 5432, with the pgvector extension
- Database: `shopassist` (demo); create `shopassist_test` and enable pgvector before tests
- Alembic revision: `b8c2f71d6a90` (policy and product pgvector embeddings, applied)
- API: <http://127.0.0.1:8000> · Swagger: <http://127.0.0.1:8000/docs>
- Tests: not rerun after the pgvector migration

---

## 1. Prerequisites

You need exactly **two** tools. No container runtime is involved anywhere in this guide.

| Tool | Why | Check |
|---|---|---|
| Python 3.12 | runs FastAPI, Alembic, the seed and pytest | `.venv/bin/python --version` |
| PostgreSQL 17 | business data, document metadata and pgvector embeddings | `psql --version` |
| A terminal + a browser | to run and view the app | — |

Optional: **DBeaver** (browse tables), **Cursor/VS Code** (read code). You do **not** need
Postman — the app ships Swagger at `/docs`.

Verify each tool:

```bash
uname -m                                   # x86_64 = Intel, arm64 = Apple Silicon
sw_vers                                    # macOS version
brew --prefix                              # /usr/local (Intel) or /opt/homebrew (ARM)
python3 --version                          # system Python is 3.9.6 here — too old, do not use it
python3.12 --version                       # the interpreter this project needs
.venv/bin/python --version                 # 3.12.16 — the project's own virtualenv
.venv/bin/pip --version
psql --version                             # PostgreSQL client
which pg_ctl postgres
git --version                              # this folder is NOT a git repo (see §16)
```

### Python version rule

The project requires **3.11+**; `.venv` uses **3.12.16**. The system `python3` is 3.9.6 and
will fail on `X | None` syntax. Always use `.venv/bin/python` or activate `.venv` first.

### Apple Silicon note

Postgres.app includes pgvector. The Python `pgvector` package provides SQLAlchemy's
vector column and distance operators; the Alembic migration enables the extension and
creates the vector column and HNSW cosine index.

---

## 2. Current machine state (2 December 2026)

| Piece | State |
|---|---|
| `.venv` | app runtime dependencies installed; use requirements.txt for full development dependencies |
| PostgreSQL server | Postgres.app 17 on port 5432, data in `~/Library/Application Support/Postgres/var-17` |
| Database | `shopassist`, seeded with demo records |
| Vector storage | `document_chunks.embedding` (`vector(384)`) in PostgreSQL via pgvector |
| Product vectors | `product_embeddings.embedding` (`vector(384)`) for semantic product search |
| Embedding mode | `auto`; currently loads Sentence Transformers `all-MiniLM-L6-v2` |
| OpenAI answer rewriting | Enabled in `.env` with `gpt-5.4-mini-2026-03-17` |
| RAG index | 7 policy documents, 62 policy chunks, 300 product embeddings |
| Tests | not rerun after the pgvector migration |

Postgres.app keeps the database files outside `/tmp`, so they persist across reboots.
Launch Postgres.app if PostgreSQL is not running; start the API separately.

---

## 3. PostgreSQL and pgAdmin

Check whether PostgreSQL is listening:

```bash
lsof -nP -iTCP:5432 -sTCP:LISTEN
pg_isready -h 127.0.0.1 -p 5432
```

In pgAdmin, register a server with:

| Field | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `5432` |
| Maintenance database | `shopassist` |
| Username | `shopassist` |
| Password | `shopassist` |

Postgres.app includes pgvector. Enable it once in each database with a PostgreSQL
administrator account before migrations or test table creation. The application role may
not have permission to install extensions:

```bash
psql -U YOUR_POSTGRES_ADMIN -d shopassist -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql -U YOUR_POSTGRES_ADMIN -d shopassist_test -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

---


## 4. Environment file (`.env`)

`.env` already exists at the project root and is **gitignored**. Never commit it, never paste
its secrets into chat or logs. `.env.example` is the annotated template.

Create it on a fresh machine:

```bash
cd ~/Desktop/shopassist-live
cp .env.example .env
openssl rand -hex 32     # JWT_SECRET
openssl rand -hex 32     # DELIVERY_WEBHOOK_SECRET
```

### Variables that actually matter locally

| Variable | Purpose | Local value |
|---|---|---|
| `APP_ENV` | `demo` enables the fixed OTP and the destructive seed flag; `production` refuses them | `demo` |
| `APP_ORIGIN` | the browser origin the app considers "itself" (CSRF/origin checks) | `http://localhost:8000` |
| `HOST` / `PORT` | bind address the app documents for itself | `127.0.0.1` / `8000` |
| `DATABASE_URL` | SQLAlchemy async URL for PostgreSQL | `postgresql+asyncpg://shopassist:<password>@127.0.0.1:5432/shopassist` |
| `TEST_DATABASE_URL` | separate database the test suite truncates | `...:5432/shopassist_test` |
| `JWT_SECRET` | signs access tokens; 32+ random bytes | generated |
| `DELIVERY_WEBHOOK_SECRET` | HMAC key for carrier webhooks | generated |
| `ACCESS_TOKEN_TTL_MINUTES` | session lifetime (default 60) | 60 |
| `DEMO_OTP_ENABLED` / `DEMO_OTP_CODE` | passwordless demo login — **demo only** | `true` / set in `.env` |
| `CORS_ORIGINS` | comma-separated browser origins allowed to call the API | `http://localhost:8000,http://127.0.0.1:8000` |
| `UPLOAD_DIR` | where uploaded policy files are stored | `./data/uploads` → `backend/data/uploads` |
| `EMBEDDING_MODEL` | local sentence-transformer weights | `sentence-transformers/all-MiniLM-L6-v2` |
| `EMBEDDING_BACKEND` | `auto` (real model), `sentence` (require model), `hash` (offline fallback) | `auto` |
| `RAG_CHUNK_WORDS` / `RAG_CHUNK_OVERLAP` / `RAG_TOP_K` | chunking and retrieval depth | `350` / `50` / `4` |
| `OPENAI_ENABLED` | optional grounded policy-answer rewrite; requires a valid API key | `true` locally; off by default for fresh installs |
| `REDIS_URL` | optional cross-worker event bridge; empty = single worker | empty |
| `LOG_LEVEL` | structured JSON log level | `INFO` |

Two traps that cost real time:

1. **Use a writable upload directory.** The API stores uploaded source files under
   `./data/uploads` relative to the documented `backend/` working directory.
2. **Vectors are in PostgreSQL.** The `document_chunks.embedding` column and its HNSW
   cosine index are created by Alembic; there is no separate FAISS index directory.

Changing `.env` requires restarting the API (`Settings` is read at import time).

---

## 5. Python environment

Already installed here. Verify:

```bash
cd ~/Desktop/shopassist-live
.venv/bin/python -c "import sys,fastapi,sqlalchemy,asyncpg,alembic,pgvector; print(sys.version.split()[0], fastapi.__version__, pgvector.__file__)"
```

Fresh machine (2–3 GB download, 5–10 minutes, mostly PyTorch):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Pinned and verified: FastAPI 0.115.6, Uvicorn 0.34.0, SQLAlchemy 2.0.36, asyncpg 0.30.0,
Alembic 1.14.0, Pydantic 2.10.4, PyMuPDF 1.25.1, python-docx 1.1.2, pgvector 0.5.1,
sentence-transformers 3.3.1, pytest 8.3.4, httpx 0.28.1. Do not blanket-upgrade them.

---

## 6. Migrations

Enable pgvector once in each database with an administrator as described in §3 before
running migrations or creating test tables. The app role may not have permission to install it.

```bash
cd ~/Desktop/shopassist-live/backend        # alembic.ini lives here
../.venv/bin/alembic current                # b8c2f71d6a90 (policy + product vectors)
../.venv/bin/alembic upgrade head
../.venv/bin/alembic heads                  # exactly one head, or the history has branched
```

The pgvector migration adds a nullable `vector(384)` embedding and model name to
`document_chunks`, then creates an HNSW cosine index. Existing document text is preserved;
the app regenerates embeddings when needed.

Verify the tables exist (never re-create them by hand):

```bash
psql -h 127.0.0.1 -U shopassist -d shopassist -c "\dt"
psql -h 127.0.0.1 -U shopassist -d shopassist -Atc \
  "select count(*) from information_schema.tables where table_schema='public';"
```

Expected: **27** rows in `public` — the 26 application tables plus `alembic_version` — including `customers`, `products`, `product_variants`, `inventory`,
`orders`, `order_items`, `payments`, `shipments`, `delivery_events`, `returns`, `return_items`,
`refunds`, `chat_sessions`, `chat_messages`, `support_tickets`, `notifications`,
`uploaded_documents`, `document_chunks`, `order_events`, `audit_logs`, `outbox`.

Rules: never edit an applied migration, never `downgrade` a database that holds data, and
never drop tables — the migration is forward-only.

---

## 7. Demo data

The seed is deterministic (`random.Random(4242)`) and idempotent: running it twice without
flags does not duplicate rows.

```bash
cd ~/Desktop/shopassist-live/backend
../.venv/bin/python -m seed.seed            # create what is missing
../.venv/bin/python -m seed.seed --reset --yes   # DESTRUCTIVE: wipe + rebuild (demo only)
```

**Do not run `--reset` on the current database** unless you intend to lose the extra rows
created by your own demo actions. On a fresh database you do need it once.

Verified volume in `shopassist` right now:

| Table | Rows | | Table | Rows |
|---|---:|---|---|---:|
| customers | 201 | | returns | 37 |
| customer_addresses | 200 | | refunds | 28 |
| products | 300 | | support_tickets | 30 |
| product_variants | 1,580 | | notifications | 23 |
| inventory | 1,580 | | chat_sessions | 15 |
| orders | 500 | | chat_messages | 58 |
| order_items | 1,254 | | uploaded_documents | 7 |
| payments | 500 | | document_chunks | 8 |
| shipments | 359 | | delivery_events | 1,673 |

Verify with SQL:

```sql
select 'customers' t, count(*) from customers
union all select 'products', count(*) from products
union all select 'orders', count(*) from orders
union all select 'order_items', count(*) from order_items
union all select 'payments', count(*) from payments
union all select 'shipments', count(*) from shipments
union all select 'delivery_events', count(*) from delivery_events
union all select 'returns', count(*) from returns
union all select 'refunds', count(*) from refunds
union all select 'support_tickets', count(*) from support_tickets
union all select 'uploaded_documents', count(*) from uploaded_documents
union all select 'document_chunks', count(*) from document_chunks;
```

### Demo logins

| Role | Email | Login |
|---|---|---|
| Customer 1 | `aaravsharma@demo.test` | `DEMO_OTP_CODE` from `.env` |
| Other customers (2–200) | Other `<first><last>@demo.test` accounts, e.g. `ananyasharma@demo.test` | `DEMO_OTP_CODE` from `.env` |
| Administrator | `admin@demo.test` | `DEMO_OTP_CODE` from `.env` |

The demo OTP comes from your local `.env` (see `.env.example`). If
`DEMO_OTP_ENABLED=false`, the seed script stores Argon2 password hashes; the
mock OTP is refused when `APP_ENV=production`.

`aaravsharma@demo.test` has six orders. Four are the useful ones:

| Order | Status | Amount |
|---|---|---|
| `ORD-100001` | DELIVERED | ₹11,996.00 |
| `ORD-100002` | PACKED (cancellable, no shipment) | ₹20,594.00 |
| `ORD-100003` | OUT_FOR_DELIVERY (`SATRK900003`) | ₹2,198.00 |
| `ORD-100004` | DELAYED | ₹7,798.00 |

---

## 8. RAG (documents → embeddings → PostgreSQL/pgvector)

How it works: policies are uploaded by an admin (or seeded from `policies/*.txt`), extracted
(PyMuPDF for PDF, python-docx for DOCX, plain text/CSV), chunked by paragraph with overlap,
embedded with the configured backend, and saved on their `document_chunks` rows in
PostgreSQL's `vector(384)` column. An HNSW cosine index accelerates nearest-neighbor
retrieval. `uploaded_documents` metadata is joined during search so every answer can cite a
file and page. Existing text chunks are preserved and receive vectors on reindex or the first
RAG request after the migration.

State verified against the local database on **2 December 2026**:

```bash
ls -la backend/data/uploads    # the 7 seeded policy files, renamed with a hash prefix
```

| Item | Value |
|---|---|
| Documents | 7 (`shipping`, `returns`, `refunds`, `cancellation`, `warranty`, `faq`, `terms`) |
| Policy chunks | 62 total after splitting policies by numbered section and FAQ Q&A |
| Product embeddings | 300 active catalogue products, generated on first semantic search |
| Dimensions | 384 |
| Embedder actually used | `sentence` — `sentence-transformers/all-MiniLM-L6-v2` |
| Vector store | PostgreSQL + pgvector |
| pgvector extension | 0.8.6 |

Verify from the running app:

```bash
curl -s http://127.0.0.1:8000/api/policies
```

The response includes a policy `index` object with the live chunk/document counts, embedder,
model, dimensions, and store. The current result is 62 chunks, 7 documents, `sentence`,
`sentence-transformers/all-MiniLM-L6-v2`, 384 dimensions, and `postgresql+pgvector`.

Embeddings persist in PostgreSQL with their document chunks and are available after an API restart.

Product text search also uses the same Sentence Transformer model. Product names, categories,
descriptions, and offered variants are embedded in `product_embeddings`; the index refreshes
when product text changes. Semantic similarity ranks products, while exact PostgreSQL filters
continue to enforce current category, price, size, colour, and stock. Search from chat or use
`/api/products/search?q=comfortable+shoes&max_price=200000` (prices are in paise).

Reindex after adding documents (admin token required):

```bash
curl -s -X POST http://127.0.0.1:8000/api/admin/documents/reindex \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{}'
```

Upload a new policy:

```bash
curl -s -X POST http://127.0.0.1:8000/api/admin/documents/upload \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -F "file=@policies/samples/returns_policy.pdf"
```

The model weights are stored in `~/.cache/huggingface` (or `HF_HOME`). The current `.env`
uses `EMBEDDING_BACKEND=auto`: it loads the Sentence Transformer when its weights are
available and falls back to hash embeddings if the model cannot load. Use
`EMBEDDING_BACKEND=sentence` to require the model and fail clearly if it is unavailable.
For an offline setup without model weights, `EMBEDDING_BACKEND=hash` avoids the model
download, but gives weaker meaning-based retrieval. Reindex after changing embedding
backends so stored document vectors use the selected model.

---

## 9. Start the backend

```bash
cd ~/Desktop/shopassist-live/backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run it **from `backend/`**. `uvicorn` imports the package `app`, which only exists there; from
the project root you get `ModuleNotFoundError: No module named 'app'`.

To keep it running after the terminal closes:

```bash
cd ~/Desktop/shopassist-live/backend
nohup ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/sa-app.log 2>&1 &
echo $! > /tmp/sa-app.pid
```

Logs are JSON lines in `/tmp/sa-app.log`:

```bash
tail -f /tmp/sa-app.log
tail -20 /tmp/sa-app.log | python3 -c 'import sys,json;[print(json.loads(l).get("path",""), json.loads(l).get("status","")) for l in sys.stdin if l.startswith("{")]'
```

Startup should look like this (real output):

```text
INFO:     Started server process [20915]
{"message": "ShopRAG-AI started in demo mode"}
{"message": "Outbox worker ... started"}
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

URLs:

| Page | URL |
|---|---|
| Storefront | <http://127.0.0.1:8000/> |
| Admin dashboard | <http://127.0.0.1:8000/admin.html> |
| Swagger | <http://127.0.0.1:8000/docs> |
| OpenAPI JSON | <http://127.0.0.1:8000/openapi.json> |

---

## 10. Frontend

There is **no separate frontend server and no build step**. `backend/app/main.py` mounts
`frontend/` with `StaticFiles(html=True)` at `/`, and every call uses same-origin relative
paths (`window.location.host`), including the WebSocket. So:
`frontend/` + API on the same port = nothing to configure. Changing `CORS_ORIGINS` is
unnecessary when you use `127.0.0.1:8000` (it is already allowlisted).

Files:

| File | Role |
|---|---|
| `frontend/index.html` | storefront: catalogue, login, orders, returns, floating chat |
| `frontend/admin.html` | dashboard: metrics, tickets, documents, returns/refunds, delivery simulator |
| `frontend/css/styles.css` | shared styles |
| `frontend/js/app.js` | storefront logic + chat + WebSocket client |
| `frontend/js/admin.js` | admin logic, uploads, simulator |

Serving them from any other origin (for example a `file://` URL) breaks API calls and the
WebSocket; keep them behind the API.

---

## 11. Verify the running application

```bash
for u in / /admin.html /docs /openapi.json /css/styles.css /js/app.js /js/admin.js; do
  printf "%-18s %s\n" "$u" "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000$u)"
done
```

Measured on this machine: every URL above returned **200**.

### Authentication (verified)

```bash
BASE=http://127.0.0.1:8000
DEMO_OTP=<value of DEMO_OTP_CODE in your .env>
CH=$(curl -s -X POST "$BASE/api/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"aaravsharma@demo.test"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["challenge_id"])')
TOKEN=$(curl -s -X POST "$BASE/api/auth/verify-otp" -H 'Content-Type: application/json' \
  -d "{\"challenge_id\":\"$CH\",\"code\":\"$DEMO_OTP\"}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s "$BASE/api/auth/me" -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/orders" -H "Authorization: Bearer $TOKEN"
```

Verified behaviour:

| Check | Result |
|---|---|
| Anonymous `/api/orders`, `/api/chat/history`, `/api/notifications`, `/api/admin/dashboard` | `401 authentication_required` |
| Wrong OTP | `401 invalid_otp` |
| `/api/auth/me` | `200` with `customer.email`, `customer.role`, `session_expires_at`, `auth_method` |
| ananyasharma reading aaravsharma's order / payment | `404 order_not_found` (never 403 — no existence leak) |
| customer calling `/api/admin/dashboard` | `403 admin_required` |
| logout, then reusing the same token | `401` (server-side session revoked) |
| Guest `GET /api/policies` | `200`, 7 documents, no storage paths |

**Login rate limit:** 10 login attempts per IP per 300 seconds. Running the demo flow many
times in a row from one machine returns `429 rate_limited` with `Retry-After`. That is by
design; wait five minutes (or restart the API, which resets the in-process limiter).

### Chatbot (verified with the exact questions from the brief)

| Question | Intent | Response type | Evidence used |
|---|---|---|---|
| Where is my order? | `TRACK_SHIPMENT` | `clarification` (6 orders → choose one) | PostgreSQL |
| When will my order arrive? | `DELIVERY_ESTIMATE` | `clarification` | PostgreSQL |
| What is my order status? | `ORDER_STATUS` | `clarification` | PostgreSQL |
| Has my payment been successful? | `PAYMENT_STATUS` | `clarification` | PostgreSQL |
| Where is my refund? | `REFUND_STATUS` | `clarification` | PostgreSQL |
| Show me products under ₹2000 | `PRODUCT_SEARCH` | `product_list` | SQL catalogue, 107 matches |
| What is your return policy? | `RETURN_POLICY` | `policy_answer` | 4 cited passages |
| How long does a refund take? | `REFUND_POLICY` | `policy_answer` | 3 cited passages |
| Can I cancel my order? | `CANCEL_ORDER` | `clarification` | PostgreSQL |
| What is your shipping policy? | `SHIPPING_POLICY` | `policy_answer` | 4 cited passages |
| Connect me with customer support. | `UNKNOWN` | `text` + `create_ticket` action | safe fallback |

Notes that matter:

- **Clarification is correct behaviour**, not a bug: aaravsharma has six orders, so the engine
  asks which one instead of guessing. Ask "Where is my **latest** order?" for a direct answer
  (`ORD-100002`, PACKED, with an order card).
- **Follow-up context works**: "Where is my latest order?" then "When will it arrive?" in the
  same `session_id` returns `DELIVERY_ESTIMATE` about the same order and refuses to invent an
  ETA.
- **Unsupported questions fall back safely**: "What is the meaning of life?" → `UNKNOWN`,
  "I do not have enough information to answer that, and I will not invent details", plus a
  `create_ticket` action.
- **Support phrasing:** "I want to talk to a human agent" and "Create a support ticket" map to
  `CREATE_SUPPORT_TICKET`. "Connect me with customer support." is answered by the generic
  fallback — same outcome (the ticket action), different intent label.
- Every answer above had `llm_used: false` and OpenAI disabled: **no paid API is involved**.

### Admin (verified)

`GET /api/admin/dashboard` → 500 orders, 280 delivered, 66 shipped/out-for-delivery, 13
delayed, 200 customers, 300 products, 20 open tickets, revenue ₹34,75,323.00.

(The seeded baseline is 279 delivered / 67 shipped / ₹34,73,224.00. The difference is the
delivery drill in §12, which advanced one test order; re-seeding without `--reset` will not
restore it, `--reset` will.)

---

## 12. Realtime WebSocket (verified end-to-end)

Flow: `POST /api/auth/realtime/ticket` → single-use 60-second ticket → connect to
`ws://127.0.0.1:8000/ws/customer?ticket=...`. The server sends `connected`, then a `replay`
of durable notifications, then live `event` messages for **that customer only**, plus a
heartbeat and `pong` for client pings.

Executed on 30 Nov 2026 against `ORD-100403` (vivaansharma@demo.test), with a second socket open as
aaravsharma@demo.test:

| Step | Result |
|---|---|
| Ticket issued | `200`, `{ticket, expires_in_seconds, websocket_url}` |
| Connect | `{"kind":"connected", customer_id: ..., heartbeat_seconds: 25}` |
| Reusing a spent ticket | rejected, handshake `403` |
| `IN_TRANSIT → OUT_FOR_DELIVERY` | `200 applied`, `ORDER_SHIPPED/OUT_FOR_DELIVERY` pushed live to vivaansharma@demo.test |
| Illegal `OUT_FOR_DELIVERY → PICKED_UP` | `409 invalid_transition`, no state change |
| `OUT_FOR_DELIVERY → DELIVERED` | `200 applied`, `ORDER_DELIVERED` pushed live |
| Other customer's socket | **0 messages** — per-customer fan-out holds |
| Reconnect with a fresh ticket | OK |
| Durable notifications after reconnect | `GET /api/notifications` returns both events |

Manual equivalent (from the admin dashboard → **Delivery simulator**, or curl):

```bash
curl -s -X POST "http://127.0.0.1:8000/api/admin/orders/<ORDER_UUID>/simulate-delivery" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"status":"OUT_FOR_DELIVERY","location":"Demo hub"}'
```

Simulator accepts **carrier** statuses only:
`PICKED_UP`, `IN_TRANSIT`, `OUT_FOR_DELIVERY`, `DELIVERED`, `DELAYED`, `FAILED_ATTEMPT`.
Anything else (for example `"SHIPPED"`, `"CONFIRMED"`, `"PACKED"`) is `422 validation_error`,
because those are *order* statuses produced by warehouse/payment steps this demo does not
implement. The order's own status is derived from the shipment event
(`IN_TRANSIT → SHIPPED`, `OUT_FOR_DELIVERY → OUT_FOR_DELIVERY`, `DELIVERED → DELIVERED`).

Side effect of this verification: `ORD-100403` (vivaansharma@demo.test, not used in the demo script) is now
`DELIVERED`, and the `delivered` count is 280 until the next `--reset` seed.

**Simulated, not integrated:** there is no real courier. These events come from the admin
simulator or a signed webhook, not from a carrier API, and the UI says so.

---

## 13. Tests

```bash
cd ~/Desktop/shopassist-live/backend
../.venv/bin/pytest -p no:warnings
```

Verified result on this machine: **129 passed in 59.11s**, exit code 0.

- The suite uses `shopassist_test` (must exist), `NullPool`, a temporary upload
  directory and `EMBEDDING_BACKEND=hash`, and truncates its own tables between tests.
- It does not touch `shopassist`, so your demo data and logins survive.
- If `shopassist_test` is missing: `createdb -h 127.0.0.1 -U shopassist shopassist_test`.

Coverage: `test_auth.py`, `test_orders.py`, `test_returns.py`, `test_products.py`,
`test_chat.py` (DB answers, context, ambiguity, RAG citations, fallback, session isolation),
`test_rag.py` (TXT/DOCX/PDF, scanned PDF, dedupe, reindex), `test_webhook.py` (signature,
stale, duplicate, transitions), `test_websocket.py` (ticket single-use, per-customer),
`test_admin.py`, `test_after_sales.py`, `test_contract.py`, `test_intent.py`, `test_openai.py`.

---

## 14. Daily commands

```bash
# Start PostgreSQL by launching Postgres.app if it is not already running
pg_isready -h 127.0.0.1 -p 5432

# Apply migrations (safe to repeat)
cd ~/Desktop/shopassist-live/backend
../.venv/bin/alembic upgrade head
../.venv/bin/alembic current

# Seed (idempotent; --reset is destructive)
../.venv/bin/python -m seed.seed

# Rebuild embeddings in PostgreSQL from stored document text
curl -s -X POST http://127.0.0.1:8000/api/admin/documents/reindex \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{}'

# Backend (foreground)
cd ~/Desktop/shopassist-live/backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# Backend (background, survives the terminal)
cd ~/Desktop/shopassist-live/backend
nohup ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/sa-app.log 2>&1 &
echo $! > /tmp/sa-app.pid

# Logs
tail -f /tmp/sa-app.log

# Tests
cd ~/Desktop/shopassist-live/backend && ../.venv/bin/pytest -p no:warnings

# Restart the API
kill "$(cat /tmp/sa-app.pid)" 2>/dev/null || kill "$(lsof -ti tcp:8000)"
cd ~/Desktop/shopassist-live/backend
nohup ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/sa-app.log 2>&1 &

# Stop the API and PostgreSQL safely (no data is deleted)
kill "$(lsof -ti tcp:8000)"                 # API
# Stop PostgreSQL from the Postgres.app menu bar control
```

Never needed, and destructive: `alembic downgrade base`, `dropdb shopassist`,
`seed --reset` on data you want to keep.

---

## 15. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'app'` | uvicorn run from the project root | `cd backend` first |
| `ModuleNotFoundError: No module named 'seed'` | seed run from the wrong folder | run from `backend/` |
| `ModuleNotFoundError` for a package | wrong interpreter | use `.venv/bin/python`, never `python3` (3.9.6) |
| `SyntaxError` on `X \| None` | Python 3.9 | use 3.12 from `.venv` |
| `connection refused` on 5432 | PostgreSQL not running | `brew services start postgresql@16`, or start the `/tmp` server |
| `FATAL: role "apple" does not exist` | `psql` without `-U shopassist` | add `-h 127.0.0.1 -U shopassist -d shopassist` |
| `password authentication failed` | `.env` password ≠ role password | recreate the role or fix `DATABASE_URL` |
| `database "shopassist" does not exist` | role/database step skipped | create both databases (§3) |
| tests: `database "shopassist_test" does not exist` | test DB missing | `createdb -h 127.0.0.1 -U shopassist shopassist_test` |
| `[Errno 48] Address already in use` | old API still running | `lsof -nP -iTCP:8000 -sTCP:LISTEN`, then `kill <pid>` |
| `429 rate_limited` on login | 10 logins/5 min per IP | wait, or restart the API |
| `422 validation_error` from the simulator | used an order status (`SHIPPED`, `PACKED`) | use a carrier status (§12) |
| `404 shipment_not_found` from the simulator | order has no shipment row | pick an order that has a tracking number |
| `Permission denied: '/data/uploads'` | absolute `/data/...` paths in `.env` | set `UPLOAD_DIR=./data/uploads` |
| RAG index empty / `indexed: false` | no active chunks or missing vectors | run the admin reindex operation |
| Model download fails | no route to Hugging Face | `EMBEDDING_BACKEND=hash`, reindex |
| WebSocket connects then closes | ticket expired (60 s) or already used | request a fresh ticket, then connect |
| CORS error in the browser | page served from another origin (`file://`) | open `http://127.0.0.1:8000/` |
| `401` with a fresh token | token from a previous API process | log in again |
| `alembic: Can't locate revision` | migration files moved | run from `backend/`, keep `migrations/` intact |

---

## 16. Known limitations (unchanged by this setup)

- **Database in `/tmp`** until §3B is applied; those files are not guaranteed across reboots.
- **No 200-user capacity measurement** — only a 5-user Locust smoke run is documented, and the
  login limiter (10 per IP per 5 min) throttles a same-host load test.
- **Redis multi-worker bridge implemented, not load-tested** — run a single Uvicorn worker.
- **Four catalogued events have no producer**: `ORDER_CONFIRMED`, `ORDER_PACKED`,
  `PAYMENT_SUCCESS`, `PAYMENT_FAILED` (no warehouse/payment-collection step in this demo).
- **No OCR** — scanned PDFs are marked `FAILED`, never silently indexed.
- **Simulated integrations** — carriers and payments are synthetic; no real courier or card
  processing.
- **Frontend not visually inspected** — pages return 200 and the APIs are exercised end to
  end, but this setup did not click through the UI in a browser.
- **No git repository** — nothing is version controlled, so changes cannot be diffed or
  reverted with git. Consider `git init` before further edits.

---

## 17. Quick reference

```text
Project root     ~/Desktop/shopassist-live
Backend          backend/app/main.py        (uvicorn app.main:app, run from backend/)
Frontend         frontend/index.html, frontend/admin.html  (served by FastAPI at /)
Migration        backend/migrations/versions/b8c2f71d6a90_pgvector_product_search.py
Seed             backend/seed/seed.py       (python -m seed.seed)
Policies         policies/*.txt             (7 documents)
Vectors          PostgreSQL document_chunks + product_embeddings (pgvector vector(384))
Uploads          backend/data/uploads/
Env              .env  (gitignored)         Template: .env.example
Tests            backend/tests/             129 tests, shopassist_test database

Storefront       http://127.0.0.1:8000/
Admin            http://127.0.0.1:8000/admin.html
Swagger          http://127.0.0.1:8000/docs
WebSocket        ws://127.0.0.1:8000/ws/customer?ticket=<single-use ticket>

Logins           aaravsharma@demo.test / ananyasharma@demo.test / admin@demo.test
OTP              DEMO_OTP_CODE from your .env  (demo mode only)
Database         shopassist / shopassist_test on 127.0.0.1:5432, user shopassist
```
