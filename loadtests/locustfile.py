"""Locust load test: 200 concurrent authenticated customers (target, not a guarantee).

Run against a local demo:
    locust -f loadtests/locustfile.py --host http://127.0.0.1:8000 \
        --headless -u 200 -r 10 -t 5m --csv /tmp/shopassist

Each simulated user logs in through the real demo OTP flow (the 200 seeded
demo customer accounts). Chat traffic is intentionally a minority so the mix
reflects browse/order/policy support usage. WebSocket stability is covered by
`WebSocketUser`, enabled with `--class-picker` or by adding it to `--tags`.

Note: the built-in in-process rate limiter allows 40 chat messages/minute per
customer, so this scenario stays below that per user.
"""

from __future__ import annotations

import json
import random

import sys
from pathlib import Path

from locust import HttpUser, between, task
from locust.exception import StopUser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from seed.data import FIRST_NAMES, LAST_NAMES


def demo_email(index: int) -> str:
    first = FIRST_NAMES[(index - 1) % len(FIRST_NAMES)]
    last = LAST_NAMES[((index - 1) // len(FIRST_NAMES)) % len(LAST_NAMES)]
    return f"{first.lower()}{last.lower()}@demo.test"


class ShopUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self) -> None:
        index = random.randint(1, 200)
        email = demo_email(index)
        login = self.client.post("/api/auth/login", json={"email": email}, name="/api/auth/login")
        if login.status_code != 200:
            raise StopUser()
        challenge = login.json()["challenge_id"]
        verified = self.client.post(
            "/api/auth/verify-otp",
            json={"challenge_id": challenge, "code": "123456"},
            name="/api/auth/verify-otp",
        )
        if verified.status_code != 200:
            raise StopUser()
        token = verified.json()["access_token"]
        self.client.headers.update({"Authorization": f"Bearer {token}"})

    @task(3)
    def browse_products(self) -> None:
        with self.client.get("/api/products?page_size=12", name="/api/products", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"products {response.status_code}")

    @task
    def list_orders(self) -> None:
        with self.client.get("/api/orders?page_size=10", name="/api/orders", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"orders {response.status_code}")
                return
            items = response.json().get("items", [])
            if items:
                order_id = random.choice(items)["id"]
                self.client.get(f"/api/orders/{order_id}", name="/api/orders/[id]")

    @task
    def ask_order_status(self) -> None:
        self.client.post(
            "/api/chat/message",
            json={"message": "Where is my latest order?"},
            name="/api/chat/message [order]",
        )

    @task
    def ask_policy(self) -> None:
        self.client.post(
            "/api/chat/message",
            json={"message": "Can I return an item after five days?"},
            name="/api/chat/message [policy]",
        )

    @task(2)
    def check_payment(self) -> None:
        self.client.get("/api/notifications?limit=10", name="/api/notifications")


class WebSocketUser(HttpUser):
    """Minimal websocket connect/receive load. Requires `websocket-client`."""

    wait_time = between(5, 10)
    weight = 1

    def on_start(self) -> None:
        self.ws = None
        try:
            import websocket  # type: ignore
        except ImportError:  # pragma: no cover - optional client dependency
            raise StopUser()

        email = demo_email(random.randint(1, 200))
        login = self.client.post("/api/auth/login", json={"email": email})
        if login.status_code != 200:
            raise StopUser()
        challenge = login.json()["challenge_id"]
        verified = self.client.post(
            "/api/auth/verify-otp", json={"challenge_id": challenge, "code": "123456"}
        )
        if verified.status_code != 200:
            raise StopUser()
        token = verified.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        ticket_response = self.client.post("/api/auth/realtime/ticket", headers=headers)
        if ticket_response.status_code != 200:
            raise StopUser()
        ticket = ticket_response.json()["ticket"]
        url = self.environment.host.replace("http://", "ws://").replace("https://", "wss://")
        self.ws = websocket.create_connection(f"{url}/ws/customer?ticket={ticket}", timeout=10)
        self.ws.recv()

    @task
    def ping(self) -> None:
        if not self.ws:
            return
        self.ws.send("ping")
        try:
            message = json.loads(self.ws.recv())
            if message.get("kind") not in {"pong", "event", "heartbeat"}:
                raise RuntimeError("unexpected websocket frame")
        except Exception as exc:  # noqa: BLE001
            self.environment.events.request.fire(
                request_type="WS", name="/ws/customer", response_time=0,
                exception=exc, response_length=0,
            )

    def on_stop(self) -> None:
        if self.ws:
            self.ws.close()
