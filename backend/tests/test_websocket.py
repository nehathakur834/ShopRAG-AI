"""WebSocket authentication, single-use tickets and per-customer isolation."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app


def login_sync(client: TestClient, email: str) -> dict:
    start = client.post("/api/auth/login", json={"email": email})
    assert start.status_code == 200, start.text
    verified = client.post(
        "/api/auth/verify-otp",
        json={"challenge_id": start.json()["challenge_id"], "code": "123456"},
    )
    assert verified.status_code == 200, verified.text
    return {"Authorization": f"Bearer {verified.json()['access_token']}"}


def ticket(client: TestClient, headers: dict) -> str:
    response = client.post("/api/auth/realtime/ticket", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["ticket"]


async def test_ticket_is_single_use(world) -> None:
    with TestClient(app) as test_client:
        headers = login_sync(test_client, "customer1@demo.test")
        first_ticket = ticket(test_client, headers)
        with test_client.websocket_connect(f"/ws/customer?ticket={first_ticket}") as ws:
            assert ws.receive_json()["kind"] == "connected"

        with pytest.raises(WebSocketDisconnect) as exc:
            with test_client.websocket_connect(f"/ws/customer?ticket={first_ticket}"):
                pass
        assert exc.value.code == 4401


async def test_websocket_requires_ticket(world) -> None:
    with TestClient(app) as test_client:
        with pytest.raises(WebSocketDisconnect) as exc:
            with test_client.websocket_connect("/ws/customer"):
                pass
        assert exc.value.code == 4401


async def test_events_are_isolated_per_customer(world) -> None:
    with TestClient(app) as test_client:
        customer_headers = login_sync(test_client, "customer1@demo.test")
        admin_headers = login_sync(test_client, "admin@demo.test")
        ws_ticket = ticket(test_client, customer_headers)

        with test_client.websocket_connect(f"/ws/customer?ticket={ws_ticket}") as ws:
            assert ws.receive_json()["kind"] == "connected"

            # Event for another customer must never reach this socket.
            other = test_client.post(
                "/api/admin/simulate/delivery",
                headers=admin_headers,
                json={
                    "order_id": str(world["other_active_order"].id),
                    "status": "OUT_FOR_DELIVERY",
                    "location": "Other customer hub",
                },
            )
            assert other.status_code == 200, other.text

            mine = test_client.post(
                "/api/admin/simulate/delivery",
                headers=admin_headers,
                json={
                    "order_id": str(world["shipped_order"].id),
                    "status": "OUT_FOR_DELIVERY",
                    "location": "Demo hub",
                },
            )
            assert mine.status_code == 200, mine.text

            message = ws.receive_json()
            assert message["kind"] == "event"
            assert message["payload"]["order_number"] == "ORD-100003"
            assert message["payload"].get("tracking_number") != "SATRK100005"
