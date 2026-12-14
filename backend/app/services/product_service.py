"""Product listing/search with semantic retrieval and exact live SQL filters."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.utils import clamp_page
from app.repositories import products as products_repo
from app.rag.product_search import product_search
from app.services import serializers


async def list_products(
    session: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    query: str | None = None,
    category: str | None = None,
    min_price_minor: int | None = None,
    max_price_minor: int | None = None,
    size: str | None = None,
    color: str | None = None,
    in_stock_only: bool = False,
    returnable_only: bool = False,
    semantic_query: str | None = None,
    product_type: str | None = None,
) -> dict:
    page, page_size = clamp_page(page, page_size, max_page_size=60)
    search_text = semantic_query or query
    if search_text:
        products, total = await product_search.search(
            session,
            search_text,
            page=page,
            page_size=page_size,
            category=category,
            min_price_minor=min_price_minor,
            max_price_minor=max_price_minor,
            size=size,
            color=color,
            in_stock_only=in_stock_only,
            returnable_only=returnable_only,
            product_type=product_type,
        )
        # Keep the existing literal search as a fallback for exact names/SKUs
        # whose semantic score falls below the retrieval cutoff.
        if total == 0 and query and not product_type:
            products, total = await products_repo.search_products(
                session,
                page=page,
                page_size=page_size,
                query=query,
                category=category,
                min_price_minor=min_price_minor,
                max_price_minor=max_price_minor,
                size=size,
                color=color,
                in_stock_only=in_stock_only,
                returnable_only=returnable_only,
            )
    else:
        products, total = await products_repo.search_products(
            session,
            page=page,
            page_size=page_size,
            query=None,
            category=category,
            min_price_minor=min_price_minor,
            max_price_minor=max_price_minor,
            size=size,
            color=color,
            in_stock_only=in_stock_only,
            returnable_only=returnable_only,
        )
    return {
        "items": [serializers.product_out(p) for p in products],
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
        "categories": await products_repo.categories(session),
    }


async def availability(
    session: AsyncSession, product_id: uuid.UUID
) -> dict:
    product = await products_repo.get_product(session, product_id)
    if product is None:
        raise NotFoundError("Product not found", code="product_not_found")
    data = serializers.product_out(product)
    return {
        "product_id": product.id,
        "name": product.name,
        "in_stock": data["in_stock"],
        "variants": data["variants"],
    }
