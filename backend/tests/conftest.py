"""Test configuration: isolated PostgreSQL database, fixtures and factories."""

from __future__ import annotations

import os
import tempfile
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

os.environ["APP_ENV"] = "test"
os.environ["TESTING"] = "true"
os.environ.setdefault("JWT_SECRET", "test-secret-key-for-shopassist-live-tests-0123456789")
os.environ["DELIVERY_WEBHOOK_SECRET"] = "test-webhook-secret"
os.environ["DEMO_OTP_ENABLED"] = "true"
os.environ["DEMO_OTP_CODE"] = "123456"
os.environ["OPENAI_ENABLED"] = "false"
os.environ["EMBEDDING_BACKEND"] = "hash"
os.environ["REDIS_URL"] = ""
os.environ["APP_ORIGIN"] = "http://testserver"
os.environ["CORS_ORIGINS"] = "http://testserver"

_TEST_URL = os.environ.get("TEST_DATABASE_URL")
if _TEST_URL:
    os.environ["DATABASE_URL"] = _TEST_URL
else:  # pragma: no cover - only for unusual local setups
    from urllib.parse import urlsplit, urlunsplit

    base = os.environ.get("DATABASE_URL", "")
    parts = urlsplit(base)
    if not parts.path.rstrip("/").endswith("_test"):
        base = urlunsplit(parts._replace(path=parts.path.rstrip("/") + "_test"))
    os.environ["DATABASE_URL"] = base

_TMP = Path(tempfile.mkdtemp(prefix="shopassist-tests-"))
os.environ["UPLOAD_DIR"] = str(_TMP / "uploads")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.utils import now_utc  # noqa: E402
from app.database.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    Customer,
    CustomerAddress,
    DocumentChunk,
    Inventory,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductVariant,
    Shipment,
    UploadedDocument,
)
from app.models.enums import OrderStatus  # noqa: E402
from app.rag.service import rag_service  # noqa: E402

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

SEQUENCES = ["order_number_seq", "return_number_seq", "refund_number_seq", "ticket_number_seq"]


_SCHEMA_READY = False


@pytest.fixture(autouse=True)
async def prepare_database():
    global _SCHEMA_READY
    if not _SCHEMA_READY:
        settings.ensure_runtime_dirs()
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
            for sequence in SEQUENCES:
                await conn.execute(text(f"CREATE SEQUENCE IF NOT EXISTS {sequence}"))
        _SCHEMA_READY = True
    yield


@pytest.fixture(autouse=True)
async def clean_state(prepare_database):
    limiter.reset()
    async with SessionLocal() as session:
        await session.execute(
            text(f"TRUNCATE TABLE {', '.join(TABLES)} RESTART IDENTITY CASCADE")
        )
        for sequence in SEQUENCES:
            await session.execute(text(f"ALTER SEQUENCE {sequence} RESTART WITH 1"))
        await session.commit()
    rag_service._loaded = False
    yield


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


# --------------------------------------------------------------------------- #
# Factories
# --------------------------------------------------------------------------- #
async def make_customer(
    db,
    email: str,
    *,
    role: str = "customer",
    full_name: str = "Test Customer",
    with_address: bool = True,
) -> Customer:
    customer = Customer(
        email=email,
        full_name=full_name,
        phone="+91 90000 00000",
        role=role,
        password_hash=hash_password("Demo@12345"),
    )
    db.add(customer)
    await db.flush()
    if with_address:
        db.add(
            CustomerAddress(
                customer_id=customer.id,
                label="Home",
                line1="12, Demo Street",
                city="Bengaluru",
                state="Karnataka",
                postal_code="560001",
                country="India",
                is_default=True,
            )
        )
    await db.commit()
    return customer


async def make_product(
    db,
    name: str = "Linen Shirt",
    *,
    category: str = "Apparel",
    price_minor: int = 149900,
    returnable: bool = True,
    available: int = 10,
    size: str = "M",
    color: str = "white",
    suffix: str = "001",
) -> Product:
    product = Product(
        name=name,
        slug=f"{category.lower().replace(' ', '-')}-{suffix}",
        category=category,
        description=f"{name} for demo tests",
        price_minor=price_minor,
        currency="INR",
        is_returnable=returnable,
        image_emoji="👕",
    )
    db.add(product)
    await db.flush()
    variant = ProductVariant(
        product_id=product.id,
        sku=f"SKU-{suffix}-{size}",
        size=size,
        color=color,
    )
    db.add(variant)
    await db.flush()
    db.add(Inventory(variant_id=variant.id, available=available, reserved=0))
    await db.commit()
    await db.refresh(product, attribute_names=["variants"])
    return product


async def make_order(
    db,
    customer: Customer,
    product: Product,
    *,
    status: str = OrderStatus.DELIVERED.value,
    order_number: str = "ORD-100001",
    quantity: int = 1,
    days_ago: int = 3,
    delivered_days_ago: int | None = 2,
    payment_status: str = "SUCCESS",
    payment_method: str = "UPI",
    shipment_status: str | None = "DELIVERED",
    total_minor: int | None = None,
) -> Order:
    placed = now_utc() - timedelta(days=days_ago)
    variant = product.variants[0]
    total = total_minor if total_minor is not None else product.price_minor * quantity
    order = Order(
        order_number=order_number,
        customer_id=customer.id,
        status=status,
        total_minor=total,
        currency="INR",
        placed_at=placed,
        delivered_at=(
            placed + timedelta(days=1)
            if status in {OrderStatus.DELIVERED.value, OrderStatus.CANCELLED.value}
            else None
        ),
        shipping_address="12, Demo Street, Bengaluru, Karnataka, 560001, India",
        version=1,
    )
    if delivered_days_ago is not None and status == OrderStatus.DELIVERED.value:
        order.delivered_at = now_utc() - timedelta(days=delivered_days_ago)
    db.add(order)
    await db.flush()
    db.add(
        OrderItem(
            order_id=order.id,
            product_id=product.id,
            variant_id=variant.id,
            quantity=quantity,
            unit_price_minor=product.price_minor,
            line_total_minor=total,
            product_name=product.name,
            sku=variant.sku,
            size=variant.size,
            color=variant.color,
            is_returnable=product.is_returnable,
        )
    )
    db.add(
        Payment(
            order_id=order.id,
            method=payment_method,
            status=payment_status,
            amount_minor=total,
            currency="INR",
            provider_reference=f"PAY-{order_number[-6:]}-{payment_method[:3]}",
            paid_at=placed if payment_status == "SUCCESS" else None,
        )
    )
    if shipment_status:
        shipment = Shipment(
            order_id=order.id,
            carrier="Delhivery",
            tracking_number=f"SATRK{order_number[-6:]}",
            status=shipment_status,
            eta=now_utc() + timedelta(days=2),
            last_update_at=now_utc() - timedelta(hours=6),
        )
        db.add(shipment)
        await db.flush()
        from app.models import DeliveryEvent

        db.add(
            DeliveryEvent(
                shipment_id=shipment.id,
                external_event_id=f"SEED-{order_number[-6:]}-1",
                status=shipment_status,
                occurred_at=now_utc() - timedelta(hours=6),
                reason=None,
                location="Demo hub",
                sequence=1,
            )
        )
    await db.commit()
    refreshed = await db.get(Order, order.id)
    return refreshed


async def make_policy_document(
    db,
    *,
    filename: str = "returns_policy.txt",
    text: str = (
        "Return policy. You may return eligible unused items within 7 calendar days of "
        "delivery. Items marked non-returnable are excluded. Refunds follow the refund policy."
    ),
    page_number: int = 1,
) -> UploadedDocument:
    document = UploadedDocument(
        filename=filename,
        safe_filename=filename,
        stored_path=str(_TMP / filename),
        content_type="text/plain",
        file_hash=f"hash-{filename}-{len(text)}",
        size_bytes=max(1, len(text.encode())),
        version=1,
        status="INDEXED",
        page_count=1,
        chunk_count=1,
        indexed_at=now_utc(),
    )
    db.add(document)
    await db.flush()
    db.add(
        DocumentChunk(
            document_id=document.id,
            chunk_index=0,
            page_number=page_number,
            text=text,
            word_count=len(text.split()),
        )
    )
    await db.commit()
    await rag_service.rebuild()
    return document


# --------------------------------------------------------------------------- #
# Auth helpers
# --------------------------------------------------------------------------- #
async def login(http: AsyncClient, email: str, code: str = "123456") -> dict:
    response = await http.post("/api/auth/login", json={"email": email})
    assert response.status_code == 200, response.text
    challenge_id = response.json()["challenge_id"]
    verified = await http.post(
        "/api/auth/verify-otp",
        json={"challenge_id": challenge_id, "code": code},
    )
    assert verified.status_code == 200, verified.text
    payload = verified.json()
    http.headers["Authorization"] = f"Bearer {payload['access_token']}"
    return payload


@pytest.fixture
async def world(db):
    """Deterministic minimal world used by API/chat tests."""
    customer1 = await make_customer(db, "customer1@demo.test", full_name="Asha Rao")
    customer2 = await make_customer(db, "customer2@demo.test", full_name="Bilal Khan")
    admin = await make_customer(db, "admin@demo.test", role="admin", full_name="Priya Admin")

    shirt = await make_product(
        db, "Coastal Linen Shirt", category="Apparel", price_minor=149900,
        available=12, suffix="001",
    )
    headphones = await make_product(
        db, "Nova Wireless Earbuds", category="Electronics", price_minor=249900,
        returnable=False, available=4, size="Standard", suffix="002",
    )

    delivered_order = await make_order(
        db, customer1, shirt, status="DELIVERED", order_number="ORD-100001",
        days_ago=9, delivered_days_ago=3, shipment_status="DELIVERED",
    )
    packed_order = await make_order(
        db, customer1, shirt, status="PACKED", order_number="ORD-100002",
        days_ago=2, delivered_days_ago=None, shipment_status=None,
    )
    shipped_order = await make_order(
        db, customer1, headphones, status="SHIPPED", order_number="ORD-100003",
        days_ago=4, delivered_days_ago=None, shipment_status="IN_TRANSIT",
    )
    other_order = await make_order(
        db, customer2, shirt, status="DELIVERED", order_number="ORD-100004",
        days_ago=30, delivered_days_ago=20, shipment_status="DELIVERED",
    )
    other_active_order = await make_order(
        db, customer2, headphones, status="SHIPPED", order_number="ORD-100005",
        days_ago=3, delivered_days_ago=None, shipment_status="IN_TRANSIT",
    )
    return {
        "customer1": customer1,
        "customer2": customer2,
        "admin": admin,
        "shirt": shirt,
        "headphones": headphones,
        "delivered_order": delivered_order,
        "packed_order": packed_order,
        "shipped_order": shipped_order,
        "other_order": other_order,
        "other_active_order": other_active_order,
    }


@pytest.fixture
async def authed(world):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        await login(http, "customer1@demo.test")
        yield http


@pytest.fixture
async def admin_client(world):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        await login(http, "admin@demo.test")
        yield http
