# Demo Guide — ShopRAG-AI

A 15–18 minute scripted walkthrough. Every answer below comes from PostgreSQL or
from retrieved policy text; nothing is hardcoded per customer.

## 0. Start the application

```bash
cp .env.example .env          # first time only; set JWT_SECRET / DELIVERY_WEBHOOK_SECRET
```

Then (verified path):

```bash
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/python -m seed.seed            # idempotent; add --reset --yes for a clean demo
# Stay in backend/ so the "app" package is importable
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:
- Storefront — <http://127.0.0.1:8000/>
- Admin — <http://127.0.0.1:8000/admin.html>
- API docs — <http://127.0.0.1:8000/docs>

**Demo credentials** (OTP is shown on screen in demo mode):

| Role | Email | OTP |
|---|---|---|
| Customer 1 | `aaravsharma@demo.test` | `DEMO_OTP_CODE` from `.env` |
| Other customers (2–200) | Other `<first><last>@demo.test` accounts, e.g. `ananyasharma@demo.test` | `DEMO_OTP_CODE` from `.env` |
| Administrator | `admin@demo.test` | `DEMO_OTP_CODE` from `.env` |

Useful seeded orders for `aaravsharma@demo.test`:

| Order | Scenario |
|---|---|
| `ORD-100001` | DELIVERED, return-window eligible |
| `ORD-100002` | PACKED, cancellable |
| `ORD-100003` | SHIPPED, tracking `SATRK900003` |
| `ORD-100004` | DELAYED with a reason |

## 1. Customer authentication

1. Open the storefront and click **Sign in**.
2. Enter `aaravsharma@demo.test`; the demo OTP is pre-filled; submit.
3. Open **My Orders**. Only aaravsharma's orders appear.

Say: "Login is OTP-based with a short-lived JWT, a server-side session and a
CSRF-protected cookie. Customer IDs are taken from the token, never from the
browser."

## 2. Database-backed chatbot + context

Open the chat and ask, in this order, in one conversation:

1. `Where is my latest order?`
   → returns `ORD-100002` with its real status and an order card.
2. `When will it arrive?`
   → the follow-up resolves the same order from session context; because that
   order has no shipment, it says so instead of inventing an ETA.
3. `Where is order ORD-100003?`
   → carrier, tracking number and last scan come from shipment rows.
4. `What is its payment status?`
   → payment method, amount and status for the same order.

Point out: "No customer identifier is sent by the browser. The session is bound
to the authenticated customer, and asking for another customer's order number
returns 'not found' without disclosure."

## 3. Policy Q&A (RAG with citations)

Ask:

1. `Can I return a product after five days?`
2. `How long does a refund take?`

Each answer quotes retrieved passages with the document name and page, shown in
the source list under the message. If a document is not indexed, the bot says it
could not find a sufficient passage and offers a ticket instead of guessing.

## 4. Product search (SQL, not vectors)

Ask: `Show me shoes under ₹2,000`.

Products come from exact SQL filters on price, category and stock, and the cards
show real prices and availability. Try `Show products under ₹1,000` too.

## 5. Real-time delivery update (no refresh)

1. Keep the customer chat page open in one window (signed in as aaravsharma).
2. In a second window open the admin dashboard as `admin@demo.test`.
3. In **Delivery simulator**, pick `ORD-100003` and set status
   `OUT_FOR_DELIVERY`; submit.
4. Watch the customer window: a toast/notification arrives over WebSocket, the
   chat status updates, and an open order card refreshes — no page reload.
5. Repeat with `DELIVERED`; re-open the order to show the persisted timeline.

Explain: "The event is written with the shipment/order update and an outbox row
in one transaction, committed, and only then published. A reconnect replays
missed notifications from the database."

## 6. Return, approval and refund

1. Still as aaravsharma, open **My Orders** → `ORD-100001` → **Return or
   exchange**.
2. Tick one eligible item, choose reason `Wrong size delivered`, submit. The
   request is created as `REQUESTED` (or `PICKUP_SCHEDULED` with a slot).
3. Switch to the admin page → **Returns and refunds**. The new return is listed
   with its items and reason.
4. Click **Approve**. The panel now shows the refund created from the captured
   payment and the returned items (`RFD-…`, amount, status `REQUESTED`).
   An `EXCHANGE` is approved without a refund.
5. Click **Mark completed** and accept the provider reference. This simulates
   the payment provider's confirmation.
6. Back in the customer window, the order's refund card and the chat question
   "What is my refund status for ORD-100001?" now report `COMPLETED` with that
   reference. The customer also received `RETURN_APPROVED`, `REFUND_INITIATED`
   and `REFUND_COMPLETED` notifications.
7. Point out the guardrail: before approval nothing is refunded, and completion
   is only recorded by this explicit admin action — never by elapsed time.

## 7. Dynamic knowledge base

1. As admin, open **Knowledge base** and upload
   `policies/samples/returns_policy.pdf` (or a new TXT policy you prepared).
2. Wait for status `INDEXED` (chunk count appears).
3. Ask a question whose answer exists only in that document; show the citation
   naming the uploaded file and page.
4. Show `DELETE` (remove document) — the index is rebuilt and the answer falls
   back to other documents or the safe fallback.

## 8. Unknown question

Ask: `What is the meaning of life?`

The bot refuses to invent an answer and offers to create a support ticket.

## 9. Security isolation

1. In a private window, sign in as `ananyasharma@demo.test`.
2. Request aaravsharma's order id or chat session id (via chat or the API).
3. Result is `404 order_not_found` / `chat_session_not_found`; no data leaks.
4. Try an admin endpoint with ananyasharma's token: `403 admin_required`.

## 10. OpenAI modes

The demo never depends on OpenAI: database answers, RAG and realtime all work
with `OPENAI_ENABLED=false`. This checkout has `OPENAI_ENABLED=true` and a key
that OpenAI accepts, but the account currently reports
`429 insufficient_quota`, so policy answers fall back to verbatim cited
passages (`llm_used: false`) — say this plainly rather than implying a rewrite
happened. With credits on the account, the same passages are rewritten in
natural language with validated `[n]` citations; any API error, timeout or
invalid citation falls back to the retrieval-only answer.
Failures are recorded in the application log.

## 11. Closing slide points

- PostgreSQL is the source of truth for every business fact.
- RAG answers are grounded and cited, with a safe refusal path.
- Chat can preview a cancellation but never execute it; the dialog + confirmation
  token + idempotency key do that.
- Realtime events are persisted before broadcast and replayable.
- The whole demo runs without OpenAI, Redis or a paid service.
