# API Examples — ShopRAG-AI

Base URL: `http://127.0.0.1:8000`. All JSON errors use:

```json
{"error": {"code": "order_not_found", "message": "Order not found", "details": null},
 "request_id": "..."}
```

## Authentication (demo OTP)

```bash
BASE=http://127.0.0.1:8000
DEMO_OTP=<value of DEMO_OTP_CODE in your .env>

CHALLENGE=$(curl -s -X POST "$BASE/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"email":"aaravsharma@demo.test"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["challenge_id"])')

TOKEN=$(curl -s -X POST "$BASE/api/auth/verify-otp" \
  -H 'Content-Type: application/json' \
  -d "{\"challenge_id\":\"$CHALLENGE\",\"code\":\"$DEMO_OTP\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s "$BASE/api/auth/me" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$BASE/api/auth/logout" -H "Authorization: Bearer $TOKEN"
```

The verify response also sets an HttpOnly session cookie plus a readable
`sa_csrf` cookie. Cookie-authenticated mutations need `X-CSRF-Token`.

## Orders

```bash
curl -s "$BASE/api/orders?page=1&page_size=10" -H "Authorization: Bearer $TOKEN"

ORDER_ID=$(curl -s "$BASE/api/orders" -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["items"][0]["id"])')

curl -s "$BASE/api/orders/$ORDER_ID"           -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/orders/$ORDER_ID/status"    -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/orders/$ORDER_ID/tracking"  -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/orders/$ORDER_ID/payment"   -H "Authorization: Bearer $TOKEN"
curl -s "$BASE/api/orders/$ORDER_ID/refund"    -H "Authorization: Bearer $TOKEN"
```

Another customer's order id returns `404 order_not_found` (never 403), so ids
cannot be probed.

### Cancellation (preview → explicit confirmation)

```bash
PREVIEW=$(curl -s -X POST "$BASE/api/orders/$ORDER_ID/cancel/preview" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{}')
echo "$PREVIEW"

TOKEN_CANCEL=$(echo "$PREVIEW" | python3 -c 'import sys,json;print(json.load(sys.stdin)["confirmation_token"])')

curl -s -X POST "$BASE/api/orders/$ORDER_ID/cancel" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"confirmation_token\":\"$TOKEN_CANCEL\",\"reason\":\"Changed my mind\",\"idempotency_key\":\"demo-cancel-1\"}"
```

The confirmation token is bound to the customer, order and order version and
expires after 300 seconds. Repeating the call with the same idempotency key
returns the original result (`idempotent_replay: true`).

## Products (public)

```bash
curl -s "$BASE/api/products?page=1&page_size=12"
curl -s "$BASE/api/products/search?q=shoes&category=Shoes&max_price=200000&in_stock=true"
curl -s "$BASE/api/products/$PRODUCT_ID/availability"
```

Prices are integer minor units (`max_price=200000` = ₹2,000).

## Policies (public, no login)

```bash
curl -s "$BASE/api/policies"
curl -s "$BASE/api/policies/search?q=return%20window&top_k=3"
```

`/api/policies` lists indexed documents only (filename, pages, chunks,
`indexed_at`). `/api/policies/search` returns the retrieved passages with
`document`, `page`, `snippet`, `score` and `answered_from_documents`; an empty
list plus `false` is the safe "nothing relevant" result. Uploads and storage
paths are never exposed, and search is rate-limited per client IP.

## Returns

```bash
curl -s "$BASE/api/orders/$ORDER_ID/returns/eligibility" -H "Authorization: Bearer $TOKEN"

curl -s -X POST "$BASE/api/returns" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{
        "order_id": "'"$ORDER_ID"'",
        "type": "RETURN",
        "reason": "Wrong size delivered",
        "items": [{"order_item_id": "'"$ITEM_ID"'", "quantity": 1}],
        "idempotency_key": "demo-return-1"
      }'

curl -s "$BASE/api/returns/$RETURN_ID" -H "Authorization: Bearer $TOKEN"
```

## Chatbot

```bash
curl -s -X POST "$BASE/api/chat/session" -H "Authorization: Bearer $TOKEN"

curl -s -X POST "$BASE/api/chat/message" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"Where is my latest order?"}'

# Continue the same conversation
curl -s -X POST "$BASE/api/chat/message" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"When will it arrive?","session_id":"<session-id>"}'

curl -s "$BASE/api/chat/history?session_id=<session-id>" -H "Authorization: Bearer $TOKEN"
```

Response shape (fields are always present):

```json
{
  "message_id": "…",
  "session_id": "…",
  "intent": "ORDER_STATUS",
  "answer": "Order ORD-100002 is Packed. …",
  "response_type": "order_card",
  "data": {"order_number": "ORD-100002", "status": "PACKED", "can_cancel": true},
  "cards": [{"type": "order", "data": {"order_number": "ORD-100002"}}],
  "sources": [],
  "actions": [{"type": "open_order", "label": "View order details"}],
  "suggested_questions": ["When will it arrive?", "Track my shipment", "What is my payment status?"],
  "llm_used": false,
  "timestamp": "2026-11-30T10:00:00Z",
  "created_at": "2026-11-30T10:00:00Z"
}
```

`response_type` is one of `text`, `order_card`, `tracking_timeline`,
`payment_card`, `refund_card`, `product_list`, `policy_answer`,
`clarification`, `confirmation`, `support_ticket`.

Policy answer example: `sources[0]` contains `document`, `page`, `snippet`,
`document_id`, `chunk_id` and `score`.

## Support tickets

```bash
curl -s -X POST "$BASE/api/support/tickets" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"category":"LOST_DELIVERY","subject":"Parcel not received","message":"Tracking has not moved for 4 days."}'

curl -s "$BASE/api/support/tickets" -H "Authorization: Bearer $TOKEN"
```

## Admin

```bash
DEMO_OTP=<value of DEMO_OTP_CODE in your .env>
ADMIN_CHALLENGE=$(curl -s -X POST "$BASE/api/auth/login" -H 'Content-Type: application/json' \
  -d '{"email":"admin@demo.test"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["challenge_id"])')
ADMIN_TOKEN=$(curl -s -X POST "$BASE/api/auth/verify-otp" -H 'Content-Type: application/json' \
  -d "{\"challenge_id\":\"$ADMIN_CHALLENGE\",\"code\":\"$DEMO_OTP\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')

curl -s "$BASE/api/admin/dashboard"        -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s "$BASE/api/admin/chatbot/analytics"-H "Authorization: Bearer $ADMIN_TOKEN"
curl -s "$BASE/api/admin/orders?search=ORD-100003" -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s "$BASE/api/admin/tickets"          -H "Authorization: Bearer $ADMIN_TOKEN"

# Documents
curl -s -X POST "$BASE/api/admin/documents/upload" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -F "file=@policies/samples/returns_policy.pdf"
curl -s "$BASE/api/admin/documents"        -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s -X POST "$BASE/api/admin/documents/reindex" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{}'
curl -s -X DELETE "$BASE/api/admin/documents/<document-id>" -H "Authorization: Bearer $ADMIN_TOKEN"

# Simulate a carrier event (both forms are supported)
curl -s -X POST "$BASE/api/admin/simulate/delivery" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"order_id":"'"$ORDER_ID"'","status":"OUT_FOR_DELIVERY","location":"Demo hub"}'

curl -s -X POST "$BASE/api/admin/orders/$ORDER_ID/simulate-delivery" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"status":"DELIVERED"}'
```

The path-scoped form takes the order id from the URL and only needs `status`.
Sending a body `order_id` that differs from the path returns
`422 order_id_mismatch`; the body-scoped route returns `422 order_id_required`
when `order_id` is omitted.

# Returns and refunds (demo after-sales lifecycle)
curl -s "$BASE/api/admin/returns?status=REQUESTED" -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s -X POST "$BASE/api/admin/returns/<return-id>/approve" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"note":"Item unused, approved after inspection"}'

curl -s "$BASE/api/admin/refunds?status=REQUESTED" -H "Authorization: Bearer $ADMIN_TOKEN"
curl -s -X POST "$BASE/api/admin/refunds/<refund-id>/complete" \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"reference":"RF-2026-0001"}'
```

Approving a `RETURN` creates its refund from the captured payment and the
returned quantities; approving an `EXCHANGE` creates none. Both calls are
idempotent for an already-approved return or completed refund
(`already_completed: true`), and a provider reference already used by another
refund returns `409 refund_reference_conflict`.

A customer token on any `/api/admin/*` route returns `403 admin_required`.

## WebSocket

```bash
TICKET=$(curl -s -X POST "$BASE/api/auth/realtime/ticket" \
  -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["ticket"])')

# ws://127.0.0.1:8000/ws/customer?ticket=$TICKET
```

The ticket is single-use and expires in 60 seconds; the token is never placed in
the URL. Messages: `connected`, `replay` (missed notifications), `event`,
`heartbeat`, `pong`. Unauthenticated or reused tickets close with code 4401.

