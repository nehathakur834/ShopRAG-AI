"""Customer-scoped semantic retrieval for locating live commerce records."""

from __future__ import annotations

import asyncio
import hashlib

import anyio
from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.database.session import session_scope
from app.models import CustomerRecordEmbedding, Order
from app.rag.embeddings import DIMENSION, get_embedder


class CustomerRecordSearch:
    """Use embeddings to identify a customer's record, never to invent its facts."""

    def __init__(self) -> None:
        self._sync_lock = asyncio.Lock()

    @staticmethod
    async def _get_embedder():
        return await anyio.to_thread.run_sync(get_embedder)

    @staticmethod
    def _model_name(embedder) -> str:
        return settings.embedding_model if embedder.kind == "sentence" else f"hash-{DIMENSION}"

    @staticmethod
    def _item_summary(order: Order) -> str:
        return "; ".join(
            f"{item.quantity} x {item.product_name}, size {item.size}, color {item.color}"
            for item in order.items
        ) or "no item details"

    @classmethod
    def _records(cls, order: Order) -> list[tuple[str, object, str]]:
        items = cls._item_summary(order)
        shipment = order.shipment
        shipment_text = (
            f" Delivery status {shipment.status}; carrier {shipment.carrier}; "
            f"tracking {shipment.tracking_number}."
            if shipment else ""
        )
        base = (
            f"Order {order.order_number}, placed {order.placed_at.date().isoformat()}, "
            f"status {order.status}, items: {items}, total {order.total_minor} "
            f"{order.currency}.{shipment_text}"
        )
        rows: list[tuple[str, object, str]] = [("order", order.id, base)]
        for payment in order.payments:
            rows.append((
                "payment", payment.id,
                f"Payment for {base} Payment status {payment.status}, method "
                f"{payment.method}, amount {payment.amount_minor} {payment.currency}.",
            ))
        for refund in order.refunds:
            rows.append((
                "refund", refund.id,
                f"Refund {refund.refund_number} for {base} Refund status {refund.status}, "
                f"amount {refund.amount_minor} {refund.currency}, reason {refund.reason or 'unspecified'}.",
            ))
        for return_request in order.returns:
            return_items = "; ".join(item.product_name for item in return_request.items)
            rows.append((
                "return", return_request.id,
                f"Return {return_request.return_number} for {base} Return type "
                f"{return_request.type}, status {return_request.status}, reason "
                f"{return_request.reason}, items {return_items or items}.",
            ))
        return rows

    async def _sync_customer(self, customer_id) -> tuple[object, str]:
        async with self._sync_lock:
            embedder = await self._get_embedder()
            model_name = self._model_name(embedder)
            async with session_scope() as session:
                orders = (
                    await session.execute(
                        select(Order)
                        .where(Order.customer_id == customer_id)
                        .options(
                            selectinload(Order.items),
                            selectinload(Order.payments),
                            selectinload(Order.refunds),
                            selectinload(Order.returns),
                            selectinload(Order.shipment),
                        )
                        .order_by(Order.created_at.desc())
                    )
                ).scalars().all()
                records = [
                    (order.id, kind, record_id, content)
                    for order in orders
                    for kind, record_id, content in self._records(order)
                ]
                existing_rows = (
                    await session.execute(
                        select(
                            CustomerRecordEmbedding.record_type,
                            CustomerRecordEmbedding.record_id,
                            CustomerRecordEmbedding.content_hash,
                            CustomerRecordEmbedding.embedding_model,
                        ).where(CustomerRecordEmbedding.customer_id == customer_id)
                    )
                ).all()
                existing = {
                    (kind, record_id): (content_hash, stored_model)
                    for kind, record_id, content_hash, stored_model in existing_rows
                }
                current_keys = {(kind, record_id) for _, kind, record_id, _ in records}
                stale_keys = set(existing) - current_keys
                if stale_keys:
                    await session.execute(
                        delete(CustomerRecordEmbedding).where(
                            CustomerRecordEmbedding.customer_id == customer_id,
                            tuple_(
                                CustomerRecordEmbedding.record_type,
                                CustomerRecordEmbedding.record_id,
                            ).in_(stale_keys),
                        )
                    )
                changed = []
                for order_id, kind, record_id, content in records:
                    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
                    if existing.get((kind, record_id)) != (content_hash, model_name):
                        changed.append((order_id, kind, record_id, content, content_hash))
                if changed:
                    vectors = await anyio.to_thread.run_sync(
                        embedder.encode, [record[3] for record in changed]
                    )
                    if vectors.ndim != 2 or vectors.shape != (len(changed), DIMENSION):
                        raise ValueError(
                            f"Customer record embeddings must be {DIMENSION}-dimensional; "
                            f"received {getattr(vectors, 'shape', None)}."
                        )
                    rows = [
                        {
                            "customer_id": customer_id,
                            "record_type": kind,
                            "record_id": record_id,
                            "order_id": order_id,
                            "content_hash": content_hash,
                            "embedding": vector.tolist(),
                            "embedding_model": model_name,
                        }
                        for (order_id, kind, record_id, _content, content_hash), vector
                        in zip(changed, vectors, strict=True)
                    ]
                    statement = pg_insert(CustomerRecordEmbedding).values(rows)
                    await session.execute(
                        statement.on_conflict_do_update(
                            index_elements=[
                                CustomerRecordEmbedding.customer_id,
                                CustomerRecordEmbedding.record_type,
                                CustomerRecordEmbedding.record_id,
                            ],
                            set_={
                                "order_id": statement.excluded.order_id,
                                "content_hash": statement.excluded.content_hash,
                                "embedding": statement.excluded.embedding,
                                "embedding_model": statement.excluded.embedding_model,
                            },
                        )
                    )
            return embedder, model_name

    async def search(
        self,
        session: AsyncSession,
        customer_id,
        query: str,
        *,
        limit: int = 5,
        record_types: tuple[str, ...] | None = None,
    ) -> list[tuple[Order, float]]:
        embedder, model_name = await self._sync_customer(customer_id)
        vector = await anyio.to_thread.run_sync(embedder.encode, [query])
        if vector.ndim != 2 or vector.shape != (1, DIMENSION):
            raise ValueError(
                f"Customer record query embedding must be {DIMENSION}-dimensional; "
                f"received {getattr(vector, 'shape', None)}."
            )
        distance = CustomerRecordEmbedding.embedding.cosine_distance(
            vector[0].tolist()
        ).label("distance")
        threshold = min(embedder.relevance_threshold, 0.18)
        filters = [
            CustomerRecordEmbedding.customer_id == customer_id,
            CustomerRecordEmbedding.embedding_model == model_name,
            CustomerRecordEmbedding.embedding.is_not(None),
            distance <= 1.0 - threshold,
        ]
        if record_types:
            filters.append(CustomerRecordEmbedding.record_type.in_(record_types))
        rows = (
            await session.execute(
                select(CustomerRecordEmbedding.order_id, distance)
                .where(*filters)
                .order_by(distance)
                .limit(40)
            )
        ).all()
        best_by_order: dict[object, float] = {}
        for order_id, cosine_distance in rows:
            similarity = 1.0 - float(cosine_distance)
            best_by_order[order_id] = max(best_by_order.get(order_id, -1.0), similarity)
        ranked = sorted(best_by_order.items(), key=lambda pair: pair[1], reverse=True)[:limit]
        if not ranked:
            return []
        order_ids = [order_id for order_id, _score in ranked]
        orders = (
            await session.execute(
                select(Order)
                .where(Order.customer_id == customer_id, Order.id.in_(order_ids))
                .options(
                    selectinload(Order.items),
                    selectinload(Order.payments),
                    selectinload(Order.refunds),
                    selectinload(Order.returns),
                    selectinload(Order.shipment),
                )
            )
        ).scalars().all()
        by_id = {order.id: order for order in orders}
        return [(by_id[order_id], score) for order_id, score in ranked if order_id in by_id]


customer_record_search = CustomerRecordSearch()
