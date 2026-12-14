"""Authentication, OTP, revocation and role tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.security import hash_otp
from app.core.utils import now_utc
from app.models import OtpChallenge
from conftest import login


async def test_login_issues_hashed_one_time_challenge(client, world, db) -> None:
    response = await client.post("/api/auth/login", json={"email": "customer1@demo.test"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["otp_required"] is True
    assert payload["demo_otp"] == "123456"

    challenge = (
        await db.execute(
            select(OtpChallenge).where(OtpChallenge.id == payload["challenge_id"])
        )
    ).scalar_one()
    assert challenge.code_hash != "123456"
    assert challenge.code_hash == hash_otp("123456", str(challenge.id))
    assert challenge.consumed_at is None


async def test_unknown_email_returns_uniform_error(client, world) -> None:
    response = await client.post("/api/auth/login", json={"email": "nobody@demo.test"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


async def test_wrong_otp_increments_attempts_and_rejects(client, world, db) -> None:
    start = await client.post("/api/auth/login", json={"email": "customer1@demo.test"})
    challenge_id = start.json()["challenge_id"]
    bad = await client.post(
        "/api/auth/verify-otp", json={"challenge_id": challenge_id, "code": "000000"}
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_otp"

    challenge = await db.get(OtpChallenge, challenge_id)
    await db.refresh(challenge)
    assert challenge.attempts == 1

    good = await client.post(
        "/api/auth/verify-otp", json={"challenge_id": challenge_id, "code": "123456"}
    )
    assert good.status_code == 200
    assert good.json()["access_token"]


async def test_otp_is_single_use(client, world) -> None:
    start = await client.post("/api/auth/login", json={"email": "customer1@demo.test"})
    challenge_id = start.json()["challenge_id"]
    first = await client.post(
        "/api/auth/verify-otp", json={"challenge_id": challenge_id, "code": "123456"}
    )
    assert first.status_code == 200
    reuse = await client.post(
        "/api/auth/verify-otp", json={"challenge_id": challenge_id, "code": "123456"}
    )
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "otp_already_used"


async def test_expired_otp_is_rejected(client, world, db) -> None:
    customer = world["customer1"]
    challenge = OtpChallenge(
        customer_id=customer.id,
        code_hash="placeholder",
        expires_at=now_utc() - timedelta(minutes=1),
    )
    db.add(challenge)
    await db.commit()
    challenge.code_hash = hash_otp("123456", str(challenge.id))
    await db.commit()

    response = await client.post(
        "/api/auth/verify-otp", json={"challenge_id": str(challenge.id), "code": "123456"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "otp_expired"


async def test_me_requires_authentication(client, world) -> None:
    response = await client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_required"


async def test_me_and_logout_revocation(client, world) -> None:
    payload = await login(client, "customer1@demo.test")
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["customer"]["email"] == "customer1@demo.test"

    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 200

    after = await client.get("/api/auth/me")
    assert after.status_code == 401
    assert after.json()["error"]["code"] == "session_revoked"


async def test_customer_cannot_use_admin_endpoints(client, world) -> None:
    await login(client, "customer1@demo.test")
    for path in (
        "/api/admin/dashboard",
        "/api/admin/orders",
        "/api/admin/documents",
        "/api/admin/chatbot/analytics",
    ):
        response = await client.get(path)
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "admin_required"


async def test_admin_can_use_admin_endpoints(client, world) -> None:
    await login(client, "admin@demo.test")
    response = await client.get("/api/admin/dashboard")
    assert response.status_code == 200
    assert "metrics" in response.json()


async def test_cross_customer_order_access_is_404(client, world) -> None:
    await login(client, "customer1@demo.test")
    response = await client.get(f"/api/orders/{world['other_order'].id}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "order_not_found"

    other_cancel = await client.post(
        f"/api/orders/{world['other_order'].id}/cancel/preview", json={}
    )
    assert other_cancel.status_code == 404


async def test_csrf_required_for_cookie_mutations(client, world) -> None:
    await login(client, "customer1@demo.test")
    client.headers.pop("Authorization", None)  # use the HttpOnly cookie only
    without = await client.post("/api/auth/logout")
    assert without.status_code == 403
    assert without.json()["error"]["code"] == "csrf_failed"
