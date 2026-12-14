"""Semantic product retrieval with live SQL filters for catalogue facts."""

from __future__ import annotations

import asyncio
import hashlib

import anyio
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.database.session import session_scope
from app.models import Inventory, Product, ProductEmbedding, ProductVariant
from app.rag.embeddings import DIMENSION, get_embedder


class ProductSearch:
    """Index product descriptions and search them by semantic similarity."""

    def __init__(self) -> None:
        self._sync_lock = asyncio.Lock()

    @staticmethod
    async def _get_embedder():
        return await anyio.to_thread.run_sync(get_embedder)

    @staticmethod
    def _model_name(embedder) -> str:
        if embedder.kind == "sentence":
            return settings.embedding_model
        return f"hash-{DIMENSION}"

    @staticmethod
    def _search_text(product: Product) -> str:
        variants = sorted(
            {
                (variant.size.strip(), variant.color.strip())
                for variant in product.variants
                if variant.is_active
            }
        )
        variant_text = "; ".join(
            f"size {size}, color {color}" for size, color in variants
        )
        return (
            f"Product: {product.name}. Category: {product.category}. "
            f"Description: {product.description}. "
            f"Variants offered: {variant_text or 'not specified'}."
        )

    async def ensure_index(self) -> None:
        """Create missing embeddings and refresh rows when product text changes."""
        async with self._sync_lock:
            embedder = await self._get_embedder()
            model_name = self._model_name(embedder)
            async with session_scope() as session:
                products = (
                    (
                        await session.execute(
                            select(Product)
                            .where(Product.is_active.is_(True))
                            .options(selectinload(Product.variants))
                            .order_by(Product.id)
                        )
                    )
                    .scalars()
                    .all()
                )
                product_ids = [product.id for product in products]
                if product_ids:
                    existing = (
                        await session.execute(
                            select(
                                ProductEmbedding.product_id,
                                ProductEmbedding.content_hash,
                                ProductEmbedding.embedding_model,
                            ).where(ProductEmbedding.product_id.in_(product_ids))
                        )
                    ).all()
                    await session.execute(
                        delete(ProductEmbedding).where(
                            ProductEmbedding.product_id.not_in(product_ids)
                        )
                    )
                else:
                    existing = []
                    await session.execute(delete(ProductEmbedding))

                current = {
                    product_id: (content_hash, embedding_model)
                    for product_id, content_hash, embedding_model in existing
                }
                changed: list[tuple[Product, str, str]] = []
                for product in products:
                    text = self._search_text(product)
                    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    if current.get(product.id) != (content_hash, model_name):
                        changed.append((product, text, content_hash))
                if not changed:
                    return

                vectors = await anyio.to_thread.run_sync(
                    embedder.encode, [text for _, text, _ in changed]
                )
                if vectors.ndim != 2 or vectors.shape != (len(changed), DIMENSION):
                    raise ValueError(
                        f"Product embedding model must return {DIMENSION}-dimensional vectors; "
                        f"received {getattr(vectors, 'shape', None)}."
                    )
                rows = [
                    {
                        "product_id": product.id,
                        "content_hash": content_hash,
                        "embedding": vector.tolist(),
                        "embedding_model": model_name,
                    }
                    for (product, _text, content_hash), vector in zip(
                        changed, vectors, strict=True
                    )
                ]
                statement = pg_insert(ProductEmbedding).values(rows)
                await session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[ProductEmbedding.product_id],
                        set_={
                            "content_hash": statement.excluded.content_hash,
                            "embedding": statement.excluded.embedding,
                            "embedding_model": statement.excluded.embedding_model,
                        },
                    )
                )

    async def search(
        self,
        session: AsyncSession,
        query: str,
        *,
        page: int,
        page_size: int,
        category: str | None = None,
        min_price_minor: int | None = None,
        max_price_minor: int | None = None,
        size: str | None = None,
        color: str | None = None,
        in_stock_only: bool = False,
        returnable_only: bool = False,
        product_type: str | None = None,
    ) -> tuple[list[Product], int]:
        await self.ensure_index()
        embedder = await self._get_embedder()
        model_name = self._model_name(embedder)
        vector = await anyio.to_thread.run_sync(embedder.encode, [query])
        if vector.ndim != 2 or vector.shape != (1, DIMENSION):
            raise ValueError(
                f"Product query embedding must have shape (1, {DIMENSION}); "
                f"received {getattr(vector, 'shape', None)}."
            )

        distance = ProductEmbedding.embedding.cosine_distance(
            vector[0].tolist()
        ).label("distance")
        # Product descriptions are shorter than policy passages, so semantic
        # matches need a lower product-specific floor than policy retrieval.
        relevance_threshold = min(embedder.relevance_threshold, 0.18)
        filters = [
            Product.is_active.is_(True),
            ProductEmbedding.embedding.is_not(None),
            ProductEmbedding.embedding_model == model_name,
            distance <= 1.0 - relevance_threshold,
        ]
        if category:
            filters.append(func.lower(Product.category) == category.strip().lower())
        if min_price_minor is not None:
            filters.append(Product.price_minor >= min_price_minor)
        if max_price_minor is not None:
            filters.append(Product.price_minor <= max_price_minor)
        if returnable_only:
            filters.append(Product.is_returnable.is_(True))
        if product_type in {"shirt", "tshirt"}:
            normalized_name = func.regexp_replace(
                func.lower(Product.name), r"[^a-z0-9]", "", "g"
            )
            if product_type == "tshirt":
                filters.append(
                    or_(
                        normalized_name.contains("tshirt"),
                        normalized_name.contains("teeshirt"),
                        normalized_name.endswith("tee"),
                    )
                )
            else:
                filters.append(normalized_name.contains("shirt"))
        if size or color or in_stock_only:
            variant_query = (
                select(1)
                .select_from(ProductVariant)
                .join(Inventory, Inventory.variant_id == ProductVariant.id)
                .where(
                    ProductVariant.product_id == Product.id,
                    ProductVariant.is_active.is_(True),
                )
            )
            if size:
                variant_query = variant_query.where(
                    func.upper(ProductVariant.size) == size.strip().upper()
                )
            if color:
                variant_query = variant_query.where(
                    func.lower(ProductVariant.color) == color.strip().lower()
                )
            if in_stock_only:
                variant_query = variant_query.where(Inventory.available > 0)
            filters.append(variant_query.exists())

        candidates = (
            select(Product.id)
            .join(ProductEmbedding, ProductEmbedding.product_id == Product.id)
            .where(*filters)
            .subquery()
        )
        total = int(await session.scalar(select(func.count()).select_from(candidates)) or 0)
        rows = (
            await session.execute(
                select(Product, distance)
                .join(ProductEmbedding, ProductEmbedding.product_id == Product.id)
                .where(*filters)
                .options(
                    selectinload(Product.variants).selectinload(ProductVariant.inventory)
                )
                .order_by(distance, Product.name)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [product for product, _distance in rows], total


product_search = ProductSearch()
