"""Deterministic, idempotent demo seed for ShopRAG-AI.

Creates 200 customers + admin, 300 products, 500 orders with items, payments,
shipments, delivery events, returns, refunds, tickets and the policy index.

Run from backend/:  python -m seed.seed
Destructive reset (demo only):  python -m seed.seed --reset --yes
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import random
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload

from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.utils import now_utc, safe_filename  # noqa: E402
from app.database.session import SessionLocal, dispose_engine  # noqa: E402
from app.models import (  # noqa: E402
    ChatMessage,
    ChatSession,
    Customer,
    CustomerAddress,
    DeliveryEvent,
    DocumentChunk,
    Inventory,
    Notification,
    Order,
    OrderEvent,
    OrderItem,
    Payment,
    Product,
    ProductVariant,
    Refund,
    Return,
    ReturnItem,
    Shipment,
    SupportTicket,
    UploadedDocument,
)
from app.rag.chunk import chunk_pages  # noqa: E402
from app.rag.extract import extract_pages  # noqa: E402
from app.rag.service import rag_service  # noqa: E402
from seed.data import (  # noqa: E402
    ADMIN_PASSWORD,
    CARRIERS,
    CATALOG,
    CATEGORY_QUOTAS,
    CITIES,
    DELAY_REASONS,
    DEMO_PASSWORD,
    FIRST_NAMES,
    LAST_NAMES,
    PAYMENT_METHODS,
    RETURN_REASONS,
    STREETS,
    TICKET_SUBJECTS,
)

RNG = random.Random(4242)


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def product_image_url(category: str, noun: str) -> str:
    """One catalogue photo per product type lives in frontend/img/products."""
    return f"/img/products/{slugify(category)}-{slugify(noun)}.jpg"
BASE_TIME = now_utc().replace(minute=0, second=0, microsecond=0)
TABLES = [
    "outbox",
    "notifications",
    "audit_logs",
    "idempotency_keys",
    "chat_messages",
    "chat_sessions",
    "document_chunks",
    "uploaded_documents",
    "return_items",
    "returns",
    "refunds",
    "delivery_events",
    "shipments",
    "order_events",
    "order_items",
    "payments",
    "support_tickets",
    "orders",
    "inventory",
    "product_variants",
    "products",
    "customer_addresses",
    "otp_challenges",
    "ws_tickets",
    "auth_sessions",
    "customers",
]


def chunked(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


async def ensure_sequences(session) -> None:
    for name in (
        "order_number_seq",
        "return_number_seq",
        "refund_number_seq",
        "ticket_number_seq",
    ):
        await session.execute(text(f"CREATE SEQUENCE IF NOT EXISTS {name}"))


async def reset_database(session) -> None:
    await session.execute(
        text(f"TRUNCATE TABLE {', '.join(TABLES)} RESTART IDENTITY CASCADE")
    )
    await session.commit()
    print("!! Destructive reset completed (demo database only)")


async def ensure_customers(session) -> tuple[Customer, list[Customer]]:
    existing = {
        row[0]: row[1]
        for row in (
            await session.execute(select(Customer.email, Customer.id))
        ).all()
    }
    demo_hash = hash_password(DEMO_PASSWORD)
    admin_hash = hash_password(ADMIN_PASSWORD)

    admin = None
    admin_row = (
        await session.execute(select(Customer).where(Customer.email == "admin@demo.test"))
    ).scalar_one_or_none()
    if admin_row is None:
        admin_row = Customer(
            email="admin@demo.test",
            full_name="Priya Admin",
            phone="+91 90000 00001",
            role="admin",
            password_hash=admin_hash,
        )
        session.add(admin_row)
        await session.flush()
        print("created admin@demo.test")
    admin = admin_row

    created = 0
    email_to_index: dict[str, int] = {}
    for index in range(1, 201):
        first = FIRST_NAMES[(index - 1) % len(FIRST_NAMES)]
        last = LAST_NAMES[((index - 1) // len(FIRST_NAMES)) % len(LAST_NAMES)]
        email = f"{first.lower()}{last.lower()}@demo.test"
        email_to_index[email] = index
        if email in existing:
            continue
        city, state, postal = CITIES[(index - 1) % len(CITIES)]
        customer = Customer(
            email=email,
            full_name=f"{first} {last}",
            phone=f"+91 9{RNG.randint(100000000, 899999999)}",
            role="customer",
            password_hash=demo_hash,
        )
        session.add(customer)
        session.add(
            CustomerAddress(
                customer=customer,
                label="Home",
                line1=f"{RNG.randint(1, 240)}, {STREETS[(index - 1) % len(STREETS)]}",
                line2=f"Near {first} Park",
                city=city,
                state=state,
                postal_code=postal,
                country="India",
                phone=customer.phone,
                is_default=True,
            )
        )
        created += 1
    await session.flush()
    print(f"customers: {created} created")

    customers = list(
        (
            await session.execute(
                select(Customer).where(Customer.role == "customer")
            )
        )
        .scalars()
        .all()
    )
    customers = [c for c in customers if c.email in email_to_index]
    customers.sort(key=lambda c: email_to_index[c.email])
    return admin, customers


async def ensure_products(session) -> int:
    count = int(await session.scalar(select(func.count()).select_from(Product)) or 0)
    if count:
        print(f"products: {count} already present (not overwritten)")
        return count

    created = 0
    for category, quota in CATEGORY_QUOTAS.items():
        meta = CATALOG[category]
        prefix = "".join(word[0] for word in category.replace("&", "").split()).upper()[:3]
        used_names: set[str] = set()
        for i in range(quota):
            adjective = meta["adjectives"][i % len(meta["adjectives"])]
            noun = meta["nouns"][(i // len(meta["adjectives"])) % len(meta["nouns"])]
            name = f"{adjective} {noun}"
            if name in used_names:
                name = f"{name} {i // (len(meta['adjectives']) * len(meta['nouns'])) + 2}"
            used_names.add(name)

            low, high = meta["price_range"]
            price = RNG.randrange(low, high, 10000)
            idx = created + 1
            slug = f"{category.lower().replace(' & ', '-').replace(' ', '-')}-{idx:03d}"
            product = Product(
                name=name,
                slug=slug,
                category=category,
                description=(
                    f"{name} made with {meta['material']}. "
                    f"Part of the demo {category} collection; all catalogue data is synthetic."
                ),
                price_minor=price,
                currency="INR",
                is_returnable=not (category == "Beauty" and RNG.random() < 0.4),
                image_emoji=meta["emoji"],
                image_url=product_image_url(category, noun),
            )
            session.add(product)
            await session.flush()

            colors = RNG.sample(meta["colors"], k=min(2, len(meta["colors"])))
            for size in meta["sizes"]:
                for color in colors:
                    sku_size = "".join(ch for ch in size.upper() if ch.isalnum())
                    sku = f"{prefix}-{idx:04d}-{sku_size}-{color[:3].upper()}"
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=sku,
                        size=size,
                        color=color,
                    )
                    session.add(variant)
                    await session.flush()
                    available = 0 if RNG.random() < 0.08 else RNG.randint(1, 40)
                    session.add(
                        Inventory(
                            variant_id=variant.id,
                            available=available,
                            reserved=0,
                        )
                    )
            created += 1
        await session.commit()
    print(f"products: {created} created with variants and inventory")
    return created


STATUS_PLAN = (
    ["DELIVERED"] * 277
    + ["SHIPPED"] * 45
    + ["OUT_FOR_DELIVERY"] * 20
    + ["PACKED"] * 30
    + ["PROCESSING"] * 30
    + ["CONFIRMED"] * 25
    + ["PENDING"] * 20
    + ["CANCELLED"] * 30
    + ["DELAYED"] * 12
    + ["FAILED"] * 5
)

EXPLICIT_ORDERS = [
    # index, customer_number, status, payment_status, days_ago, delivered_days_ago, shipment_state
    (1, 1, "DELIVERED", "SUCCESS", 9, 3, "DELIVERED"),
    (2, 1, "PACKED", "SUCCESS", 2, None, None),
    (3, 1, "SHIPPED", "SUCCESS", 4, None, "IN_TRANSIT"),
    (4, 1, "DELAYED", "SUCCESS", 6, None, "DELAYED"),
    (5, 2, "OUT_FOR_DELIVERY", "SUCCESS", 5, None, "OUT_FOR_DELIVERY"),
    (6, 2, "DELIVERED", "SUCCESS", 26, 21, "DELIVERED"),
]


async def ensure_orders(session, customers: list[Customer]) -> int:
    existing = int(await session.scalar(select(func.count()).select_from(Order)) or 0)
    if existing:
        print(f"orders: {existing} already present (not overwritten)")
        return existing

    products = list(
        (
            await session.execute(
                select(Product).options(selectinload(Product.variants))
            )
        )
        .scalars()
        .unique()
        .all()
    )
    if not products:
        raise RuntimeError("Products must be seeded before orders")

    rng_statuses = list(STATUS_PLAN)
    RNG.shuffle(rng_statuses)
    plans: list[tuple] = []
    for idx, (order_index, cust_no, status, pay_status, days_ago, delivered_days, ship_state) in enumerate(
        EXPLICIT_ORDERS, start=1
    ):
        plans.append(
            (
                order_index,
                customers[cust_no - 1],
                status,
                pay_status,
                days_ago,
                delivered_days,
                ship_state,
            )
        )
    next_index = 7
    for status in rng_statuses:
        if next_index > 500:
            break
        customer = customers[(next_index - 1) % len(customers)]
        plans.append((next_index, customer, status, None, None, None, None))
        next_index += 1

    event_rows: list[OrderEvent] = []
    notification_rows: list[Notification] = []
    payments: list[Payment] = []
    shipments: list[Shipment] = []
    delivery_events: list[DeliveryEvent] = []
    order_count = 0
    item_count = 0

    delivered_orders: list[Order] = []
    cancelled_prepaid: list[tuple[Order, Payment]] = []

    for (
        order_index,
        customer,
        status,
        pay_status_override,
        days_ago,
        delivered_days,
        ship_state,
    ) in plans:
        placed_at = BASE_TIME - timedelta(
            days=(days_ago if days_ago is not None else RNG.randint(1, 110)),
            hours=RNG.randint(0, 20),
        )
        order_number = f"ORD-{100000 + order_index}"
        address = (
            customer.addresses[0].as_text()
            if customer.addresses
            else f"{customer.full_name}, Demo Street, Bengaluru, Karnataka, 560001, India"
        )
        order = Order(
            order_number=order_number,
            customer_id=customer.id,
            status=status,
            total_minor=0,
            currency="INR",
            placed_at=placed_at,
            shipping_address=address,
            version=RNG.randint(1, 3),
        )
        session.add(order)
        await session.flush()

        chosen_products = RNG.sample(products, k=RNG.randint(1, 4))
        total = 0
        for product in chosen_products:
            if not product.variants:
                continue
            variant = RNG.choice(product.variants)
            quantity = RNG.randint(1, 2)
            unit_price = product.price_minor
            line_total = unit_price * quantity
            total += line_total
            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    variant_id=variant.id,
                    quantity=quantity,
                    unit_price_minor=unit_price,
                    line_total_minor=line_total,
                    product_name=product.name,
                    sku=variant.sku,
                    size=variant.size,
                    color=variant.color,
                    is_returnable=product.is_returnable,
                )
            )
            item_count += 1
        order.total_minor = total

        method = RNG.choice(PAYMENT_METHODS)
        if pay_status_override == "SUCCESS":
            payment_status = "SUCCESS"
            method = "UPI" if order_index == 1 else "CARD"
        elif status == "FAILED":
            payment_status = "FAILED"
            method = "CARD"
        elif status == "PENDING":
            payment_status = "PENDING"
            method = "UPI" if RNG.random() < 0.5 else "CARD"
        elif status == "CANCELLED":
            if order_index % 5 == 0:
                method = "COD"
                payment_status = "PENDING"
            else:
                payment_status = "SUCCESS"
        elif method == "COD":
            payment_status = "SUCCESS" if status == "DELIVERED" else "PENDING"
        else:
            payment_status = "SUCCESS"

        paid_at = None
        if payment_status == "SUCCESS":
            paid_at = placed_at + timedelta(minutes=RNG.randint(2, 50))
        provider_reference = (
            None if method == "COD" and payment_status != "SUCCESS" else f"PAY-{order_index:06d}-{method[:3]}"
        )
        payment = Payment(
            order_id=order.id,
            method=method,
            status=payment_status,
            amount_minor=total,
            currency="INR",
            provider_reference=provider_reference,
            failure_reason="Card declined by issuer" if payment_status == "FAILED" else None,
            paid_at=paid_at,
        )
        session.add(payment)
        payments.append(payment)

        if status == "CANCELLED":
            order.cancelled_at = placed_at + timedelta(hours=RNG.randint(4, 30))
            order.cancel_reason = "Cancelled by customer before dispatch"
            if payment_status == "SUCCESS":
                cancelled_prepaid.append((order, payment))

        session.add(
            OrderEvent(
                order_id=order.id,
                event_type="ORDER_PLACED",
                description=f"Order placed for {total // 100} INR",
                actor="customer",
                created_at=placed_at,
            )
        )
        session.add(
            OrderEvent(
                order_id=order.id,
                event_type=("PAYMENT_FAILED" if payment_status == "FAILED" else "PAYMENT_SUCCESS")
                if payment_status != "PENDING"
                else "PAYMENT_PENDING",
                description=f"Payment {payment_status.lower()} via {method}",
                actor="payment",
                created_at=placed_at + timedelta(minutes=5),
            )
        )

        shipment_status = ship_state
        if shipment_status is None and status in {"SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED", "DELAYED"}:
            shipment_status = {
                "SHIPPED": "IN_TRANSIT",
                "OUT_FOR_DELIVERY": "OUT_FOR_DELIVERY",
                "DELIVERED": "DELIVERED",
                "DELAYED": "DELAYED",
            }[status]

        if shipment_status:
            carrier = CARRIERS[order_index % len(CARRIERS)]
            delivered_at = None
            eta = placed_at + timedelta(days=RNG.randint(4, 7))
            events_spec: list[tuple[str, datetime, str | None, str | None]] = [
                ("LABEL_CREATED", placed_at + timedelta(hours=6), None, "Demo warehouse, Bengaluru"),
                ("PICKED_UP", placed_at + timedelta(days=1, hours=3), None, "Bengaluru hub"),
                ("IN_TRANSIT", placed_at + timedelta(days=2, hours=2), None, "Line-haul departed"),
            ]
            delay_reason = None
            failed_attempts = 0
            if shipment_status == "DELIVERED":
                delivered_at = (
                    BASE_TIME - timedelta(days=delivered_days)
                    if delivered_days is not None
                    else placed_at + timedelta(days=RNG.randint(3, 6))
                )
                events_spec.extend(
                    [
                        ("OUT_FOR_DELIVERY", delivered_at - timedelta(hours=5), None, "Destination hub"),
                        ("DELIVERED", delivered_at, None, "Delivered to recipient"),
                    ]
                )
                eta = delivered_at
            elif shipment_status == "OUT_FOR_DELIVERY":
                events_spec.append(
                    ("OUT_FOR_DELIVERY", placed_at + timedelta(days=3), None, "Destination hub")
                )
            elif shipment_status == "DELAYED":
                delay_reason = DELAY_REASONS[order_index % len(DELAY_REASONS)]
                failed_attempts = 1 if "Address" in delay_reason else 0
                events_spec.extend(
                    [
                        ("DELAYED", placed_at + timedelta(days=2, hours=18), delay_reason, "Sorting hub"),
                    ]
                )
                eta = placed_at + timedelta(days=8)

            shipment = Shipment(
                order_id=order.id,
                carrier=carrier,
                tracking_number=f"SATRK{900000 + order_index}",
                status=shipment_status,
                eta=eta,
                last_update_at=events_spec[-1][1],
                delay_reason=delay_reason,
                failed_attempts=failed_attempts,
                pickup_point=None,
            )
            session.add(shipment)
            await session.flush()
            shipments.append(shipment)

            for seq, (ev_status, occurred, reason, location) in enumerate(events_spec, start=1):
                if occurred > now_utc():
                    occurred = now_utc() - timedelta(minutes=5)
                delivery_event = DeliveryEvent(
                    shipment_id=shipment.id,
                    external_event_id=f"EVT-{order_index:05d}-{seq}",
                    status=ev_status,
                    occurred_at=occurred,
                    received_at=occurred + timedelta(minutes=1),
                    reason=reason,
                    location=location,
                    sequence=seq,
                    payload={"seed": True},
                )
                delivery_events.append(delivery_event)
                session.add(delivery_event)
                session.add(
                    OrderEvent(
                        order_id=order.id,
                        event_type=ev_status,
                        description=f"Shipment {ev_status.replace('_', ' ').lower()}",
                        actor="carrier",
                        created_at=occurred,
                    )
                )
            if delivered_at and status == "DELIVERED":
                order.delivered_at = delivered_at
                if order_index in (1, 6):
                    notification = Notification(
                        customer_id=customer.id,
                        order_id=order.id,
                        event_type="ORDER_DELIVERED",
                        title=f"Delivered — {order.order_number}",
                        body="Your order was delivered. Returns are open for 7 days if eligible.",
                        payload={"order_number": order.order_number},
                        created_at=delivered_at,
                    )
                    notification_rows.append(notification)
                    session.add(notification)
            if status == "DELAYED":
                notification = Notification(
                    customer_id=customer.id,
                    order_id=order.id,
                    event_type="DELIVERY_DELAYED",
                    title=f"Delivery delayed — {order.order_number}",
                    body=delay_reason or "Carrier reported a delay.",
                    payload={"order_number": order.order_number},
                    created_at=events_spec[-1][1],
                )
                notification_rows.append(notification)
                session.add(notification)

        if status == "DELIVERED":
            delivered_orders.append(order)

        order_count += 1
        if order_count % 100 == 0:
            await session.commit()
            print(f"orders: {order_count}/500")

    await session.commit()
    print(
        f"orders: {order_count}, items: {item_count}, payments: {len(payments)}, "
        f"shipments: {len(shipments)}, delivery events: {len(delivery_events)}"
    )
    await ensure_after_sales(session, delivered_orders, cancelled_prepaid)
    await ensure_tickets(session, customers)
    await ensure_chat(session, customers)
    await session.commit()
    return order_count


async def ensure_after_sales(
    session,
    delivered_orders: list[Order],
    cancelled_prepaid: list[tuple[Order, Payment]],
) -> None:
    if int(await session.scalar(select(func.count()).select_from(Return)) or 0):
        print("returns: already present")
        return

    return_counter = 0
    refund_counter = 0
    statuses = ["APPROVED", "PICKUP_SCHEDULED", "COMPLETED", "REQUESTED", "REJECTED"]
    order_ids = [order.id for order in delivered_orders[:36]]
    loaded = (
        (
            await session.execute(
                select(Order)
                .where(Order.id.in_(order_ids))
                .options(selectinload(Order.items))
                .order_by(Order.placed_at.desc())
            )
        )
        .scalars()
        .unique()
        .all()
    )
    for i, order in enumerate(loaded):
        items = list(order.items)
        if not items:
            continue
        return_counter += 1
        status = "APPROVED" if order.order_number == "ORD-100001" else statuses[i % len(statuses)]
        ret = Return(
            return_number=f"RMA-{100000 + return_counter}",
            order_id=order.id,
            customer_id=order.customer_id,
            type="EXCHANGE" if i % 5 == 0 else "RETURN",
            reason=RETURN_REASONS[i % len(RETURN_REASONS)],
            status=status,
            pickup_slot=BASE_TIME + timedelta(days=(i % 3) + 1, hours=4),
            pickup_address=order.shipping_address,
            rejection_reason="Item was used" if status == "REJECTED" else None,
        )
        session.add(ret)
        await session.flush()
        item = items[0]
        session.add(
            ReturnItem(
                return_id=ret.id,
                order_item_id=item.id,
                quantity=1,
                product_name=item.product_name,
                sku=item.sku,
            )
        )
        if status == "COMPLETED":
            payment = (
                await session.execute(
                    select(Payment).where(Payment.order_id == order.id).limit(1)
                )
            ).scalar_one_or_none()
            if payment is not None:
                refund_counter += 1
                session.add(
                    Refund(
                        refund_number=f"RFD-{100000 + refund_counter}",
                        order_id=order.id,
                        payment_id=payment.id,
                        customer_id=order.customer_id,
                        amount_minor=item.unit_price_minor,
                        currency="INR",
                        status="COMPLETED",
                        reference=f"PRV-{refund_counter:06d}",
                        reason="Return completed",
                        estimated_business_days=7,
                        initiated_at=ret.created_at or BASE_TIME,
                        completed_at=BASE_TIME - timedelta(days=1),
                    )
                )

    for order, payment in cancelled_prepaid[:20]:
        refund_counter += 1
        completed = refund_counter % 3 == 0
        session.add(
            Refund(
                refund_number=f"RFD-{100000 + refund_counter}",
                order_id=order.id,
                payment_id=payment.id,
                customer_id=order.customer_id,
                amount_minor=payment.amount_minor,
                currency="INR",
                status="COMPLETED" if completed else "PROCESSING",
                reference=f"PRV-{refund_counter:06d}" if completed else None,
                reason="Order cancelled before dispatch",
                estimated_business_days=7,
                initiated_at=(order.cancelled_at or BASE_TIME) + timedelta(minutes=5),
                completed_at=(
                    (order.cancelled_at or BASE_TIME) + timedelta(days=4) if completed else None
                ),
            )
        )
    await session.commit()
    print(
        f"returns: {return_counter}, refunds: {refund_counter} "
        f"(all demo records, payments simulated)"
    )


async def ensure_tickets(session, customers: list[Customer]) -> None:
    if int(await session.scalar(select(func.count()).select_from(SupportTicket)) or 0):
        print("tickets: already present")
        return
    categories = list(TICKET_SUBJECTS.keys())
    orders = list((await session.execute(select(Order).limit(40))).scalars().all())
    created = 0
    for i in range(30):
        customer = customers[i % 10]
        category = categories[i % len(categories)]
        order = orders[i] if i < len(orders) else None
        if order is not None and order.customer_id != customer.id:
            order = None
        ticket = SupportTicket(
            ticket_number=f"TKT-{100001 + i}",
            customer_id=customer.id,
            order_id=order.id if order else None,
            category=category,
            subject=TICKET_SUBJECTS[category],
            message=(
                f"Customer message for demo ticket {i + 1}. "
                "This seeded ticket exists so the admin queue has realistic work."
            ),
            status="OPEN" if i % 3 else "RESOLVED",
            admin_response="Thanks for writing in. We are checking this with the team." if i % 3 == 0 else None,
            responded_at=BASE_TIME - timedelta(days=1) if i % 3 == 0 else None,
        )
        session.add(ticket)
        created += 1
    await session.commit()
    print(f"support tickets: {created}")


async def ensure_chat(session, customers: list[Customer]) -> None:
    if int(await session.scalar(select(func.count()).select_from(ChatSession)) or 0):
        print("chat sessions: already present")
        return
    for number, questions in (
        (1, ["Where is my latest order?", "What is my payment status?"]),
        (2, ["Can I return an item after five days?", "Show products under ₹1000"]),
    ):
        customer = customers[number - 1]
        chat = ChatSession(customer_id=customer.id, context={}, last_activity_at=BASE_TIME)
        session.add(chat)
        await session.flush()
        for q in questions:
            session.add(ChatMessage(session_id=chat.id, role="user", text=q))
            session.add(
                ChatMessage(
                    session_id=chat.id,
                    role="assistant",
                    text="Seeded conversation — log in and ask again for a live, database-backed answer.",
                    intent="ORDER_STATUS",
                    confidence=0.9,
                )
            )
    await session.commit()
    print("chat sessions: seeded for the first two customers")


async def ingest_policy_file(session, path: Path, admin_id: uuid.UUID) -> str:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    existing = (
        await session.execute(
            select(UploadedDocument).where(UploadedDocument.file_hash == digest)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return f"skipped {path.name} (already indexed)"

    settings.ensure_runtime_dirs()
    safe = safe_filename(path.name)
    stored_name = f"{digest[:12]}_{safe}"
    stored_path = settings.upload_path / stored_name
    stored_path.write_bytes(data)

    document = UploadedDocument(
        filename=safe,
        safe_filename=stored_name,
        stored_path=str(stored_path),
        content_type="text/plain",
        file_hash=digest,
        size_bytes=len(data),
        version=1,
        status="INDEXING",
        uploaded_by=admin_id,
    )
    session.add(document)
    await session.flush()

    ext = path.suffix.lower()
    pages = extract_pages(path, ext)
    chunks = chunk_pages(
        pages, chunk_words=settings.rag_chunk_words, overlap=settings.rag_chunk_overlap
    )
    for chunk in chunks:
        session.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=chunk.index,
                page_number=chunk.page_number,
                text=chunk.text,
                word_count=chunk.word_count,
            )
        )
    document.page_count = max((p.page_number or 0) for p in pages)
    document.chunk_count = len(chunks)
    document.status = "INDEXED"
    document.indexed_at = now_utc()
    await session.commit()
    return f"indexed {path.name} ({len(chunks)} chunks)"


async def seed_policies(admin_id: uuid.UUID) -> None:
    policy_dir = settings.policies_path
    if not policy_dir.exists():
        print(f"policies: directory {policy_dir} not found, skipping")
        return
    files = sorted(policy_dir.glob("*.txt"))
    if not files:
        print("policies: no .txt policy documents found")
        return
    async with SessionLocal() as session:
        for path in files:
            message = await ingest_policy_file(session, path, admin_id)
            print(f"policies: {message}")
    stats = await rag_service.rebuild()
    print(f"RAG index: {stats}")


async def set_sequence(session, name: str, value: int) -> None:
    await session.execute(text(f"SELECT setval('{name}', :value, true)"), {"value": max(1, value)})


async def verify(session) -> None:
    checks = {
        "customers": select(func.count()).select_from(Customer),
        "products": select(func.count()).select_from(Product),
        "orders": select(func.count()).select_from(Order),
        "order_items": select(func.count()).select_from(OrderItem),
        "payments": select(func.count()).select_from(Payment),
        "shipments": select(func.count()).select_from(Shipment),
        "delivery_events": select(func.count()).select_from(DeliveryEvent),
        "returns": select(func.count()).select_from(Return),
        "refunds": select(func.count()).select_from(Refund),
        "tickets": select(func.count()).select_from(SupportTicket),
        "documents": select(func.count()).select_from(UploadedDocument),
        "chunks": select(func.count()).select_from(DocumentChunk),
    }
    print("--- seed verification ---")
    for name, stmt in checks.items():
        print(f"{name:16s} {int(await session.scalar(stmt) or 0)}")


async def main(reset: bool, skip_policies: bool, policies_only: bool) -> None:
    if reset and not settings.is_demo:
        raise SystemExit("Refusing destructive reset: APP_ENV is not demo")
    async with SessionLocal() as session:
        await ensure_sequences(session)
        if reset:
            await reset_database(session)
        if not policies_only:
            admin, customers = await ensure_customers(session)
            await ensure_products(session)
            await ensure_orders(session, customers)
            await session.commit()
            returns = int(await session.scalar(select(func.count()).select_from(Return)) or 0)
            refunds = int(await session.scalar(select(func.count()).select_from(Refund)) or 0)
            tickets = int(await session.scalar(select(func.count()).select_from(SupportTicket)) or 0)
            await set_sequence(session, "order_number_seq", 500)
            await set_sequence(session, "return_number_seq", returns)
            await set_sequence(session, "refund_number_seq", refunds)
            await set_sequence(session, "ticket_number_seq", tickets)
            await session.commit()
        else:
            admin = (
                await session.execute(select(Customer).where(Customer.role == "admin"))
            ).scalars().first()
            if admin is None:
                raise SystemExit("No admin account found; run the full seed first")
            await session.commit()

    if not skip_policies:
        await seed_policies(admin.id)

    async with SessionLocal() as session:
        await verify(session)
    await dispose_engine()
    print("Seed complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed ShopRAG-AI demo data")
    parser.add_argument("--reset", action="store_true", help="TRUNCATE demo tables first")
    parser.add_argument("--yes", action="store_true", help="required together with --reset")
    parser.add_argument("--skip-policies", action="store_true")
    parser.add_argument("--policies-only", action="store_true")
    args = parser.parse_args()
    if args.reset and not args.yes:
        raise SystemExit("Destructive reset requires --reset --yes (demo database only)")
    asyncio.run(main(args.reset, args.skip_policies, args.policies_only))
