# ShopAssist Live — full ER diagram

The full-size diagram is available as [PNG](diagrams/shopassist-full-database-er-diagram.png) and [zoomable SVG](diagrams/shopassist-full-database-er-diagram.svg).

This reference is generated from the current SQLAlchemy model metadata in `backend/app/models` and covers 26 tables. It documents the modeled schema; it does not include customer row data.

## Key legend

- `PK`: primary key.
- `FK -> table.column`: foreign key reference.
- `UQ`: participates in a unique constraint or unique index; compound unique keys are listed below each table.
- `NULL`: nullable column. Columns without this marker are non-nullable.

## Tables and columns

### `customers`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `email` | `VARCHAR(320)` | UQ |
| `full_name` | `VARCHAR(160)` | — |
| `phone` | `VARCHAR(32)` | NULL |
| `role` | `VARCHAR(16)` | — |
| `password_hash` | `VARCHAR(255)` | NULL |
| `is_active` | `BOOLEAN` | — |
| `last_login_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(email)`.

### `products`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `name` | `VARCHAR(200)` | — |
| `slug` | `VARCHAR(220)` | UQ |
| `category` | `VARCHAR(80)` | — |
| `description` | `TEXT` | — |
| `price_minor` | `INTEGER` | — |
| `currency` | `VARCHAR(3)` | — |
| `is_returnable` | `BOOLEAN` | — |
| `is_active` | `BOOLEAN` | — |
| `image_emoji` | `VARCHAR(8)` | — |
| `image_url` | `VARCHAR(300)` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(slug)`.

### `audit_logs`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `actor_id` | `UUID` | FK → `customers.id`, NULL |
| `actor_role` | `VARCHAR(16)` | NULL |
| `action` | `VARCHAR(80)` | — |
| `resource_type` | `VARCHAR(40)` | — |
| `resource_id` | `VARCHAR(64)` | NULL |
| `ip_address` | `VARCHAR(64)` | NULL |
| `user_agent` | `VARCHAR(400)` | NULL |
| `meta` | `JSONB` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |

### `auth_sessions`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id` |
| `jti` | `VARCHAR(64)` | UQ |
| `user_agent` | `VARCHAR(400)` | NULL |
| `ip_address` | `VARCHAR(64)` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `last_seen_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `revoked_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |

Unique key: `(jti)`.

### `chat_sessions`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id` |
| `context` | `JSONB` | — |
| `started_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `last_activity_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `is_active` | `BOOLEAN` | — |
| `id` | `UUID` | PK |

### `customer_addresses`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id`, UQ |
| `label` | `VARCHAR(40)` | UQ |
| `line1` | `VARCHAR(200)` | — |
| `line2` | `VARCHAR(200)` | NULL |
| `city` | `VARCHAR(100)` | — |
| `state` | `VARCHAR(100)` | — |
| `postal_code` | `VARCHAR(20)` | — |
| `country` | `VARCHAR(60)` | — |
| `phone` | `VARCHAR(32)` | NULL |
| `is_default` | `BOOLEAN` | — |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(customer_id, label)`.

### `idempotency_keys`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `actor_id` | `UUID` | FK → `customers.id`, UQ |
| `operation` | `VARCHAR(60)` | UQ |
| `key` | `VARCHAR(120)` | UQ |
| `request_hash` | `VARCHAR(64)` | — |
| `response_status` | `INTEGER` | — |
| `response_body` | `JSONB` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(actor_id, operation, key)`.

### `orders`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `order_number` | `VARCHAR(24)` | UQ |
| `customer_id` | `UUID` | FK → `customers.id` |
| `status` | `VARCHAR(24)` | — |
| `total_minor` | `INTEGER` | — |
| `currency` | `VARCHAR(3)` | — |
| `placed_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `delivered_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `cancelled_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `cancel_reason` | `VARCHAR(300)` | NULL |
| `shipping_address` | `TEXT` | — |
| `version` | `INTEGER` | — |
| `notes` | `TEXT` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(order_number)`.

### `otp_challenges`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id` |
| `code_hash` | `VARCHAR(128)` | — |
| `purpose` | `VARCHAR(32)` | — |
| `attempts` | `INTEGER` | — |
| `max_attempts` | `INTEGER` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `consumed_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |

### `outbox`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `aggregate_type` | `VARCHAR(40)` | — |
| `aggregate_id` | `UUID` | — |
| `customer_id` | `UUID` | FK → `customers.id`, NULL |
| `event_type` | `VARCHAR(40)` | — |
| `payload` | `JSONB` | — |
| `status` | `VARCHAR(16)` | — |
| `attempts` | `INTEGER` | — |
| `available_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `published_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `last_error` | `TEXT` | NULL |
| `id` | `UUID` | PK |

### `product_variants`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `product_id` | `UUID` | FK → `products.id` |
| `sku` | `VARCHAR(64)` | UQ |
| `size` | `VARCHAR(16)` | — |
| `color` | `VARCHAR(32)` | — |
| `is_active` | `BOOLEAN` | — |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(sku)`.

### `uploaded_documents`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `filename` | `VARCHAR(255)` | — |
| `safe_filename` | `VARCHAR(255)` | — |
| `stored_path` | `VARCHAR(500)` | — |
| `content_type` | `VARCHAR(120)` | — |
| `file_hash` | `VARCHAR(64)` | UQ |
| `size_bytes` | `INTEGER` | — |
| `version` | `INTEGER` | — |
| `status` | `VARCHAR(16)` | — |
| `error` | `TEXT` | NULL |
| `uploaded_by` | `UUID` | FK → `customers.id`, NULL |
| `page_count` | `INTEGER` | — |
| `chunk_count` | `INTEGER` | — |
| `indexed_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `superseded_by` | `UUID` | FK → `uploaded_documents.id`, NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(file_hash)`.

### `chat_messages`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `session_id` | `UUID` | FK → `chat_sessions.id` |
| `role` | `VARCHAR(16)` | — |
| `text` | `TEXT` | — |
| `intent` | `VARCHAR(40)` | NULL |
| `confidence` | `FLOAT` | NULL |
| `source_refs` | `JSONB` | NULL |
| `cards` | `JSONB` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |

### `document_chunks`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `document_id` | `UUID` | FK → `uploaded_documents.id`, UQ |
| `chunk_index` | `INTEGER` | UQ |
| `page_number` | `INTEGER` | NULL |
| `text` | `TEXT` | — |
| `word_count` | `INTEGER` | — |
| `embedding_ref` | `VARCHAR(80)` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |

Unique key: `(document_id, chunk_index)`.

### `inventory`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `variant_id` | `UUID` | FK → `product_variants.id`, UQ |
| `available` | `INTEGER` | — |
| `reserved` | `INTEGER` | — |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(variant_id)`.

### `notifications`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id` |
| `order_id` | `UUID` | FK → `orders.id`, NULL |
| `event_type` | `VARCHAR(40)` | — |
| `title` | `VARCHAR(160)` | — |
| `body` | `VARCHAR(500)` | — |
| `payload` | `JSONB` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `read_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |

### `order_events`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `order_id` | `UUID` | FK → `orders.id` |
| `event_type` | `VARCHAR(40)` | — |
| `description` | `VARCHAR(400)` | — |
| `actor` | `VARCHAR(40)` | — |
| `payload` | `JSONB` | NULL |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |

### `order_items`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `order_id` | `UUID` | FK → `orders.id` |
| `product_id` | `UUID` | FK → `products.id` |
| `variant_id` | `UUID` | FK → `product_variants.id` |
| `quantity` | `INTEGER` | — |
| `unit_price_minor` | `INTEGER` | — |
| `line_total_minor` | `INTEGER` | — |
| `product_name` | `VARCHAR(200)` | — |
| `sku` | `VARCHAR(64)` | — |
| `size` | `VARCHAR(16)` | — |
| `color` | `VARCHAR(32)` | — |
| `is_returnable` | `BOOLEAN` | — |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `id` | `UUID` | PK |

### `payments`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `order_id` | `UUID` | FK → `orders.id` |
| `method` | `VARCHAR(16)` | — |
| `status` | `VARCHAR(24)` | — |
| `amount_minor` | `INTEGER` | — |
| `currency` | `VARCHAR(3)` | — |
| `provider_reference` | `VARCHAR(80)` | UQ, NULL |
| `failure_reason` | `VARCHAR(300)` | NULL |
| `paid_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(provider_reference)`.

### `returns`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `return_number` | `VARCHAR(24)` | UQ |
| `order_id` | `UUID` | FK → `orders.id` |
| `customer_id` | `UUID` | FK → `customers.id` |
| `type` | `VARCHAR(16)` | — |
| `reason` | `VARCHAR(300)` | — |
| `status` | `VARCHAR(24)` | — |
| `pickup_slot` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `pickup_address` | `TEXT` | NULL |
| `rejection_reason` | `VARCHAR(400)` | NULL |
| `admin_note` | `TEXT` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(return_number)`.

### `shipments`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `order_id` | `UUID` | FK → `orders.id`, UQ |
| `carrier` | `VARCHAR(60)` | — |
| `tracking_number` | `VARCHAR(64)` | UQ |
| `status` | `VARCHAR(24)` | — |
| `eta` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `last_update_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `delay_reason` | `VARCHAR(300)` | NULL |
| `failed_attempts` | `INTEGER` | — |
| `pickup_point` | `VARCHAR(200)` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(order_id)`.

Unique key: `(tracking_number)`.

### `support_tickets`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `ticket_number` | `VARCHAR(24)` | UQ |
| `customer_id` | `UUID` | FK → `customers.id` |
| `order_id` | `UUID` | FK → `orders.id`, NULL |
| `category` | `VARCHAR(48)` | — |
| `subject` | `VARCHAR(160)` | — |
| `message` | `TEXT` | — |
| `status` | `VARCHAR(24)` | — |
| `admin_response` | `TEXT` | NULL |
| `responded_by` | `UUID` | FK → `customers.id`, NULL |
| `responded_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(ticket_number)`.

### `ws_tickets`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `customer_id` | `UUID` | FK → `customers.id` |
| `session_id` | `UUID` | FK → `auth_sessions.id` |
| `jti` | `VARCHAR(64)` | UQ |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `expires_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `used_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `meta` | `JSONB` | NULL |
| `id` | `UUID` | PK |

Unique key: `(jti)`.

### `delivery_events`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `shipment_id` | `UUID` | FK → `shipments.id`, UQ |
| `external_event_id` | `VARCHAR(100)` | UQ |
| `status` | `VARCHAR(24)` | — |
| `occurred_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `received_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `reason` | `VARCHAR(300)` | NULL |
| `location` | `VARCHAR(160)` | NULL |
| `sequence` | `INTEGER` | UQ |
| `payload` | `JSONB` | NULL |
| `id` | `UUID` | PK |

Unique key: `(external_event_id)`.

Unique key: `(shipment_id, sequence)`.

### `refunds`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `refund_number` | `VARCHAR(24)` | UQ |
| `order_id` | `UUID` | FK → `orders.id` |
| `payment_id` | `UUID` | FK → `payments.id` |
| `customer_id` | `UUID` | FK → `customers.id` |
| `amount_minor` | `INTEGER` | — |
| `currency` | `VARCHAR(3)` | — |
| `status` | `VARCHAR(24)` | — |
| `reference` | `VARCHAR(80)` | UQ, NULL |
| `reason` | `VARCHAR(300)` | NULL |
| `estimated_business_days` | `INTEGER` | — |
| `initiated_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `completed_at` | `TIMESTAMP WITH TIME ZONE` | NULL |
| `id` | `UUID` | PK |
| `created_at` | `TIMESTAMP WITH TIME ZONE` | — |
| `updated_at` | `TIMESTAMP WITH TIME ZONE` | — |

Unique key: `(reference)`.

Unique key: `(refund_number)`.

### `return_items`

| Column | PostgreSQL type | Keys |
|---|---|---|
| `return_id` | `UUID` | FK → `returns.id` |
| `order_item_id` | `UUID` | FK → `order_items.id` |
| `quantity` | `INTEGER` | — |
| `product_name` | `VARCHAR(200)` | — |
| `sku` | `VARCHAR(64)` | — |
| `id` | `UUID` | PK |

## Relationships

| Referencing table.column | Referenced table.column |
|---|---|
| `audit_logs.actor_id` | `customers.id` |
| `auth_sessions.customer_id` | `customers.id` |
| `chat_sessions.customer_id` | `customers.id` |
| `customer_addresses.customer_id` | `customers.id` |
| `idempotency_keys.actor_id` | `customers.id` |
| `orders.customer_id` | `customers.id` |
| `otp_challenges.customer_id` | `customers.id` |
| `outbox.customer_id` | `customers.id` |
| `product_variants.product_id` | `products.id` |
| `uploaded_documents.superseded_by` | `uploaded_documents.id` |
| `uploaded_documents.uploaded_by` | `customers.id` |
| `chat_messages.session_id` | `chat_sessions.id` |
| `document_chunks.document_id` | `uploaded_documents.id` |
| `inventory.variant_id` | `product_variants.id` |
| `notifications.customer_id` | `customers.id` |
| `notifications.order_id` | `orders.id` |
| `order_events.order_id` | `orders.id` |
| `order_items.order_id` | `orders.id` |
| `order_items.product_id` | `products.id` |
| `order_items.variant_id` | `product_variants.id` |
| `payments.order_id` | `orders.id` |
| `returns.customer_id` | `customers.id` |
| `returns.order_id` | `orders.id` |
| `shipments.order_id` | `orders.id` |
| `support_tickets.customer_id` | `customers.id` |
| `support_tickets.order_id` | `orders.id` |
| `support_tickets.responded_by` | `customers.id` |
| `ws_tickets.customer_id` | `customers.id` |
| `ws_tickets.session_id` | `auth_sessions.id` |
| `delivery_events.shipment_id` | `shipments.id` |
| `refunds.customer_id` | `customers.id` |
| `refunds.order_id` | `orders.id` |
| `refunds.payment_id` | `payments.id` |
| `return_items.order_item_id` | `order_items.id` |
| `return_items.return_id` | `returns.id` |

This file and the diagram are generated from ORM metadata. If migrations change the physical schema without matching model updates, compare against the applied Alembic migration before treating this inventory as the live database definition.
