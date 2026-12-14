# Test Report — ShopAssist Live

**Run date:** 30 November 2026
**Environment:** macOS 14.5 (x86_64), Python 3.12.16, PostgreSQL 16.2
(socket `/tmp/shopassist_pgdata`), FastAPI 0.115.6, SQLAlchemy 2.0.36.
**OpenAI:** disabled. **Embedding backend:** `sentence` (all-MiniLM-L6-v2,
cached weights), 384 dimensions.

## 1. Automated test suite

```bash
cd backend
../.venv/bin/pytest -p no:warnings
```

```text
129 passed in 85.50s
```

Status: **PASS** — 129 passed, 0 failed, 0 skipped, 0 errors.

The suite uses the isolated `shopassist_test` database, `NullPool`, a temporary
FAISS index/upload directory and `EMBEDDING_BACKEND=hash`. Tables are truncated
between tests, so demo data is never touched.

### Coverage by file

| File | Tests | Result | Covers |
|---|---:|---|---|
| `test_auth.py` | 11 | PASS | OTP one-time/expiry/attempts, logout revocation, roles, CSRF |
| `test_orders.py` | 9 | PASS | Ownership, latest/history/detail, cancel preview + confirmation, idempotency, stale version |
| `test_returns.py` | 7 | PASS | Eligibility, window, non-returnable item, duplicate, exchange, refund |
| `test_products.py` | 6 | PASS | Public catalogue, exact SQL filters, stock, pagination bounds |
| `test_chat.py` | 11 | PASS | DB answers, context follow-up, ambiguity, RAG citations, safe fallback, session isolation |
| `test_intent.py` | 31 (param.) | PASS | Intent priority, entities, personal refund vs policy, unknown |
| `test_contract.py` | 19 | PASS | New intents, policy-vs-eligibility split, response contract fields, document deletion, health aliases, simulator path route, public policy browsing |
| `test_rag.py` | 10 | PASS | Upload validation, chunk overlap, TXT/DOCX/PDF/CSV, scanned PDF, dedupe, reindex |
| `test_webhook.py` | 8 | PASS | Signature, stale timestamp, duplicate, out-of-order, transitions |
| `test_websocket.py` | 3 | PASS | Ticket single-use, unauthenticated close, per-customer isolation |
| `test_admin.py` | 6 | PASS | Dashboard metrics, analytics, ticket reply, customer denial |
| `test_after_sales.py` | 4 | PASS | Return approval, refund creation/completion, reference conflict, customer denial, expired-row cleanup |
| `test_openai.py` | 4 | PASS | Disabled/missing key, citation validation, no-LLM path |

New tests are in `test_contract.py` (10 test functions, 19 cases including
parametrization): 5 from the first implementation pass, 3 from the follow-up
simulator audit and 2 for public guest policy browsing. The after-sales pass
added `test_after_sales.py` (4 tests) and a CSV extraction case in `test_rag.py`.
The per-file counts above were re-collected on 30 Nov 2026 and correct earlier
estimates for `test_products.py`, `test_returns.py`, `test_intent.py`,
`test_webhook.py`, `test_websocket.py`, `test_rag.py` and `test_openai.py`.

## 2. Database and migration checks

| Check | Command | Result |
|---|---|---|
| Migration applies to empty DB | `alembic upgrade head` | PASS — `834048875c1d` |
| Current revision | `alembic current` | PASS — `834048875c1d (head)` |
| Seed is complete | `python -m seed.seed` | PASS |
| Seeded volume | verification output | 201 customers, 300 products, 500 orders, 1,254 items, 500 payments, 359 shipments, 1,669 delivery events, 36 returns, 27 refunds, 30 tickets, 7 documents, 8 chunks |
| Real embeddings indexed | seed output | PASS — `embedder: sentence` |
| Persisted demo order count | `GET /api/orders` as customer1 | PASS — 6 orders |

## 3. Live end-to-end smoke check

Executed against the running server with seeded demo data (script output
abridged):

| Scenario | Observed | Result |
|---|---|---|
| OTP login customer1 | `role=customer` | PASS |
| "Where is my latest order?" | `TRACK_SHIPMENT` / `order_card`, `ORD-100002`, no invented tracking | PASS |
| Follow-up "When will it arrive?" | `DELIVERY_ESTIMATE` / `order_card`, same order via session context | PASS |
| "Can I return a product after five days?" | `RETURN_POLICY` / `policy_answer`, 4 sources, `returns_policy.txt` | PASS |
| "Show me shoes under ₹2,000" | `PRODUCT_SEARCH` / `product_list`, 4 cards, ₹1,499 | PASS |
| customer2 requests customer1's order | `404 order_not_found` | PASS |
| Admin dashboard | 500 orders, 200 customers, 279 delivered | PASS |
| Admin documents | 7 documents, 8 chunks, `embedder=sentence` | PASS |
| Customer calls admin API | `403` | PASS |
| WebSocket ticket + connect | `connected` | PASS |
| Admin simulates `OUT_FOR_DELIVERY` | `200 applied` | PASS |
| Customer receives event without refresh | `OUT_FOR_DELIVERY` / "Out for delivery — ORD-100003" | PASS |
| Persisted state after event | order and shipment both `OUT_FOR_DELIVERY` | PASS |

Overall smoke result: **PASS** (`SMOKE_RESULT: PASS`).

### 3.1 Follow-up audit (30 November 2026, second pass)

The order-scoped simulator, the admin document delete action and the chat
follow-up chips were re-checked against the restarted server:

| Scenario | Observed | Result |
|---|---|---|
| `POST /api/admin/orders/{id}/simulate-delivery` with only `{"status": "OUT_FOR_DELIVERY"}` | `200 applied`, shipment `OUT_FOR_DELIVERY`, `ORD-100003` | PASS |
| `/api/admin/simulate/delivery` without `order_id` | `422 order_id_required` | PASS |
| Path route with a conflicting body `order_id` | `422 order_id_mismatch` | PASS |
| `pytest` after the fix | `122 passed in 57.82s` | PASS |
| `node --check` on `frontend/js/app.js`, `frontend/js/admin.js` | no syntax errors | PASS |

The admin document delete button and the chat follow-up chips were verified by
code inspection, JS syntax check and the API tests only; they were **not**
clicked through in a browser.

### 3.2 Master-prompt pass (30 November 2026, third pass)

| Scenario | Observed | Result |
|---|---|---|
| `GET /api/policies` without a token | `200`, 7 indexed documents, index `8 chunks / sentence` | PASS |
| `GET /api/policies/search?q=return window days` without a token | `200`, 1 passage, `returns_policy.txt` | PASS |
| `GET /health` after enabling OpenAI | `openai_enabled: true`, database `ok` | PASS |
| `POST /api/chat/message` "Can I return a product after five days?" with OpenAI enabled | `200`, `RETURN_POLICY`, 4 cited sources, **`llm_used: false`** | PASS (fallback) |
| `GET https://api.openai.com/v1/models` with the configured key | `200` — the key itself is valid | PASS |
| `POST https://api.openai.com/v1/chat/completions` with the configured key | `429 insufficient_quota` / `credit_balance_exhausted` — the account has no credits | **BLOCKED (external)** |

### 3.3 After-sales lifecycle live smoke (30 November 2026, fourth pass)

| Scenario | Observed | Result |
|---|---|---|
| Customer requests a return on delivered `ORD-100001` | `201`, `RMA-100037`, status `REQUESTED` | PASS |
| Admin lists pending returns | `200`, 8 requested returns | PASS |
| Admin approves the return | `200`, `APPROVED`, refund `RFD-100028` for ₹999.00 | PASS |
| Admin completes the refund with `RF-LIVE-0001` | `200`, `COMPLETED`, `reference: RF-LIVE-0001` | PASS |
| Customer `GET /api/orders/{id}/refund` | `200`, `COMPLETED`, ₹999.00 | PASS |
| Chat "What is my refund status for ORD-100001?" | "Refund RFD-100028 … is COMPLETED … Provider reference: RF-LIVE-0001" | PASS |
| Repeat completion call | `200`, `already_completed: true`, original reference kept | PASS |

This live run wrote one synthetic return, one refund and their notifications to
the demo database; the rest of the seeded data is untouched. The cleanup worker
was exercised through `cleanup_expired()` in the test suite, not by waiting for
its 300-second schedule.

The OpenAI failure is an account-billing condition, not an application defect:
the adapter logged the 429, returned `None` and the chat served the retrieved
passages with citations. `llm_used` stayed `false`, so the demo never claims an
LLM wrote the answer. No grounded rewrite could be observed until credits are
added.

## 4. Not executed

| Item | Reason | Status |
|---|---|---|
| 200-user Locust capacity run | No distributed load generator; per-IP login rate limit would skew a same-host run | UNEXECUTED |
| Live OpenAI rewrite | Key accepted but the account returns `429 insufficient_quota`; fallback verified | BLOCKED (external billing) |
| Redis multi-worker fan-out | `REDIS_URL` empty, single worker used | UNEXECUTED (optional) |
| Browser visual/interaction suite | No automated browser suite in the repository; API and live HTTP checked | UNEXECUTED |

No failures were observed in the checks that ran. The unexecuted items are
environmental or optional, not passing tests.

## 5. Performance

A prior 5-user, 15-second Locust smoke run logged in, browsed, chatted and opened
WebSockets; it is not a capacity measurement and is not reproduced here. **No
claim of 200-user support is made.** Response times observed during this smoke
run were sub-100 ms for health and order calls on localhost; that is not a load
test result.
