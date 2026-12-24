# ShopRAG-AI Ecommerce Operations Guide

**System Status**: RUNNING ✅  
**Last Verified**: November 30, 2026  
**Application URL**: http://127.0.0.1:8000  
**Swagger Docs**: http://127.0.0.1:8000/docs

---

## 📊 System Overview

ShopRAG-AI is a production-ready ecommerce support chatbot system with:

### ✅ Current Status
- **PostgreSQL Database**: ✅ Running (16.2) with ecommerce schema deployed
- **Python Environment**: ✅ Activated (3.12.16) with all dependencies
- **FastAPI Application**: ✅ Running on port 8000
- **Ecommerce Data**: ✅ Seeded (201 customers, 500 orders, 300 products)
- **RAG System**: ✅ Active (7 policy documents indexed)
- **Realtime Features**: ✅ WebSocket tickets available

### 📁 Database Structure
27 ecommerce tables including:
- Core: `customers`, `products`, `product_variants`, `inventory`
- Orders: `orders`, `order_items`, `payments`, `shipments`
- Support: `returns`, `refunds`, `support_tickets`
- Customer: `chat_sessions`, `chat_messages`, `notifications`
- Operations: `audit_logs`, `outbox`, `delivery_events`

---

## 🔐 Authentication & Demo Logins

### Demo Login Credentials

These accounts are synthetic and local-only; the seed script creates them. Use
the `DEMO_OTP_CODE` value from your `.env` for OTP login (see `.env.example`).
OTP login is refused when `APP_ENV=production`.

| Role | Email |
|------|-------|
| Customer 1 | `aaravsharma@demo.test` |
| Other customers (2–200) | `<first><last>@demo.test`, e.g. `ananyasharma@demo.test` |
| Admin | `admin@demo.test` |

### Authentication Flow
```bash
# Get OTP challenge
curl -X POST http://127.0.0.1:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"aaravsharma@demo.test"}'

# Verify OTP and get token
curl -X POST http://127.0.0.1:8000/api/auth/verify-otp \
  -H 'Content-Type: application/json' \
  -d '{"challenge_id":"CHALLENGE_ID", "code":"<DEMO_OTP_CODE from .env>"}'

# Use token in requests
curl http://127.0.0.1:8000/api/auth/me \
  -H "Authorization: Bearer YOUR_TOKEN"
```

---

## 🛒 Customer Ecommerce Workflows

### 1. Browse Product Catalog
```bash
# Get products (paginated)
curl "http://127.0.0.1:8000/api/products?limit=10&page=1"

# Filter by category
curl "http://127.0.0.1:8000/api/products?category=Apparel"

# Search products under price
curl "http://127.0.0.1:8000/api/products?max_price=200000"
```

### 2. View Orders & Track Shipments
```bash
# List customer orders
curl http://127.0.0.1:8000/api/orders \
  -H "Authorization: Bearer TOKEN"

# Get specific order details
curl http://127.0.0.1:8000/api/orders/ORDER_ID \
  -H "Authorization: Bearer TOKEN"

# Track shipment
curl http://127.0.0.1:8000/api/orders/ORDER_ID/tracking \
  -H "Authorization: Bearer TOKEN"
```

### 3. Initiate Returns
```bash
# Get returnable items
curl http://127.0.0.1:8000/api/returns/eligible \
  -H "Authorization: Bearer TOKEN"

# Create return request
curl -X POST http://127.0.0.1:8000/api/returns \
  -H "Authorization: Bearer TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"order_item_id": "ITEM_ID", "reason": "defective", "notes": "Not working"}'
```

### 4. Use Support Chatbot
```bash
# Ask policy questions (RAG-powered)
curl -X POST http://127.0.0.1:8000/api/chat/message \
  -H "Authorization: Bearer TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"message":"What is your return policy?"}'

# Common ecommerce questions:
# - "Where is my order?"
# - "How long does shipping take?"
# - "Can I cancel my order?"
# - "What is your warranty policy?"
```

---

## 👨‍💼 Admin Ecommerce Management

### 1. Dashboard & Metrics
```bash
# Get business dashboard
curl http://127.0.0.1:8000/api/admin/dashboard \
  -H "Authorization: Bearer ADMIN_TOKEN"

# Metrics include:
# - Total orders (500)
# - Revenue (₹34,75,323.00)
# - Order status breakdown
# - Customer counts
# - Support ticket stats
```

### 2. Manage Returns & Refunds
```bash
# List all returns
curl http://127.0.0.1:8000/api/admin/returns \
  -H "Authorization: Bearer ADMIN_TOKEN"

# Process refund
curl -X POST http://127.0.0.1:8000/api/admin/refunds \
  -H "Authorization: Bearer ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"return_id": "RETURN_ID", "amount_minor": 100000, "notes": "Refund processed"}'
```

### 3. Policy Document Management (RAG)
```bash
# Upload new policy document
curl -X POST http://127.0.0.1:8000/api/admin/documents/upload \
  -H "Authorization: Bearer ADMIN_TOKEN" \
  -F "file=@path/to/policy.pdf"

# Reindex all documents
curl -X POST http://127.0.0.1:8000/api/admin/documents/reindex \
  -H "Authorization: Bearer ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{}'
```

### 4. Delivery Simulation
```bash
# Simulate delivery status change
curl -X POST "http://127.0.0.1:8000/api/admin/orders/ORDER_UUID/simulate-delivery" \
  -H "Authorization: Bearer ADMIN_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"status":"OUT_FOR_DELIVERY","location":"Demo hub"}'

# Valid carrier statuses:
# - PICKED_UP
# - IN_TRANSIT  
# - OUT_FOR_DELIVERY
# - DELIVERED
# - DELAYED
# - FAILED_ATTEMPT
```

---

## 🔄 Realtime Features (WebSocket)

### 1. Get WebSocket Ticket
```bash
curl -X POST http://127.0.0.1:8000/api/auth/realtime/ticket \
  -H "Authorization: Bearer CUSTOMER_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{}'
```

### 2. Connect to WebSocket
```javascript
// Client-side connection
const ticket = "TICKET_FROM_API";
const ws = new WebSocket(`ws://127.0.0.1:8000/ws/customer?ticket=${ticket}`);

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.kind === "event") {
    console.log("Delivery update:", data.event);
  }
};
```

### 3. Supported Real-time Events
- `ORDER_SHIPPED`: Order moved to shipped status
- `ORDER_DELIVERED`: Order delivered to customer
- `ORDER_DELAYED`: Delivery delayed
- `RETURN_STATUS_CHANGED`: Return status updated
- `REFUND_PROCESSED`: Refund completed

---

## 📋 Order Status Workflow

```
PENDING → PROCESSING → CONFIRMED → PACKED → SHIPPED → OUT_FOR_DELIVERY → DELIVERED
    ↓           ↓           ↓         ↓         ↓
 CANCELLED  CANCELLED   CANCELLED   DELAYED   DELAYED
```

### Key Business Rules
1. **Cancellation**: Allowed until order is `SHIPPED`
2. **Returns**: Allowed within 7 days of `DELIVERED` (if product is returnable)
3. **Refunds**: Processed within 7 business days of return approval
4. **Delivery Updates**: Simulated via admin dashboard (no real carrier integration)

---

## 🗂️ Current Demo Data Summary

### Customers
- **Total**: 201 customers
- **Demo Customers**: 200 seeded `<first><last>@demo.test` accounts, e.g. `aaravsharma@demo.test`
- **Admin**: `admin@demo.test`

### Products & Inventory
- **Products**: 300 across categories (Apparel, Electronics, Beauty, Home)
- **Variants**: 1,580 variants with size/color options
- **Inventory**: Real-time stock tracking

### Orders
- **Total Orders**: 500
- **Status Distribution**:
  - DELIVERED: 280 orders
  - SHIPPED/OUT_FOR_DELIVERY: 66 orders  
  - PACKED: 31 orders
  - DELAYED: 13 orders
  - Other statuses: 110 orders

### Customer1's Key Orders
| Order Number | Status | Amount | Notes |
|--------------|--------|--------|-------|
| ORD-100001 | DELIVERED | ₹11,996.00 | Example delivered order |
| ORD-100002 | PACKED | ₹20,594.00 | Cancellable (not shipped) |
| ORD-100003 | OUT_FOR_DELIVERY | ₹2,198.00 | Trackable with SATRK900003 |
| ORD-100004 | DELAYED | ₹7,798.00 | Delivery delayed |

### Policy Documents (RAG)
- **Documents**: 7 policy files
- **Chunks**: 8 searchable chunks
- **Embedder**: `sentence-transformers/all-MiniLM-L6-v2`
- **Dimensions**: 384
- **Built**: 2026-11-30T05:22:36Z

---

## 🚀 Quick Start Commands

### 1. Start System (If Not Running)
```bash
# Start PostgreSQL (if using /tmp server)
/tmp/pgtool/pgserver/pginstall/bin/pg_ctl -D /tmp/shopassist_pgdata \
  -o "-p 5432 -h 127.0.0.1" -l /tmp/shopassist_pg.log start

# Start Application
cd ~/Desktop/shopassist-live/backend
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# OR run in background
nohup ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/sa-app.log 2>&1 &
echo $! > /tmp/sa-app.pid
```

### 2. View Logs
```bash
# Application logs
tail -f /tmp/sa-app.log

# Database logs
tail -f /tmp/shopassist_pg.log
```

---

## ⚠️ Troubleshooting

### Common Issues

**Database Connection Failed**
```bash
# Check PostgreSQL is running
ps aux | grep postgres

# Test connection
export PATH="/tmp/pgtool/pgserver/pginstall/bin:$PATH"
psql -h 127.0.0.1 -U shopassist -d shopassist -c "SELECT 1;"
```

**Application Won't Start**
```bash
# Check port 8000 is free
lsof -nP -iTCP:8000 -sTCP:LISTEN

# Kill existing process
kill $(lsof -ti tcp:8000) 2>/dev/null

# Check Python environment
cd ~/Desktop/shopassist-live
.venv/bin/python -c "import app"
```

**Authentication Rate Limited**
- Demo limit: 10 logins per IP per 5 minutes
- Wait 5 minutes or restart application to reset

**WebSocket Connection Fails**
- Tickets expire in 60 seconds
- Generate new ticket for each connection
- Check WebSocket URL includes correct ticket

---

## 📈 Ecommerce KPIs Monitored

1. **Order Conversion**: Total orders / Active customers
2. **Average Order Value**: Total revenue / Total orders
3. **Return Rate**: Returns / Total orders
4. **Delivery Success Rate**: Delivered / (Delivered + Failed + Delayed)
5. **Customer Support Resolution**: Tickets resolved / Total tickets
6. **Chatbot Effectiveness**: Questions answered / Total questions

---

## 🔧 Maintenance Commands

### Database Operations
```bash
# Backup database
/tmp/pgtool/pgserver/pginstall/bin/pg_dump -h 127.0.0.1 -U shopassist -d shopassist \
  -Fc -f /tmp/shopassist-backup.dump

# Restore from backup
pg_restore -h 127.0.0.1 -U shopassist -d shopassist --no-owner --role=shopassist \
  /tmp/shopassist-backup.dump

# Check table sizes
psql -h 127.0.0.1 -U shopassist -d shopassist -c "
SELECT relname, n_live_tup 
FROM pg_stat_user_tables 
ORDER BY n_live_tup DESC;"
```

### Application Operations
```bash
# Restart application
kill $(cat /tmp/sa-app.pid 2>/dev/null) 2>/dev/null || kill $(lsof -ti tcp:8000)
cd ~/Desktop/shopassist-live/backend
nohup ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/sa-app.log 2>&1 &

# Run tests
cd ~/Desktop/shopassist-live/backend
../.venv/bin/pytest -p no:warnings

# Apply migrations (if needed)
cd ~/Desktop/shopassist-live/backend
../.venv/bin/alembic upgrade head
```

---

## 📞 Support & Contacts

- **Application**: http://127.0.0.1:8000/docs (Swagger UI)
- **Frontend**: http://127.0.0.1:8000/ (Store) & http://127.0.0.1:8000/admin.html (Admin)
- **Database**: PostgreSQL 16.2 on 127.0.0.1:5432
- **Logs**: `/tmp/sa-app.log` (Application) & `/tmp/shopassist_pg.log` (Database)

---

**Note**: This is a demo system with synthetic data. All policies, products, and orders are for demonstration purposes only. The system uses a mock OTP (set via `DEMO_OTP_CODE` in your local `.env`) and demo authentication flows that should be replaced in production.