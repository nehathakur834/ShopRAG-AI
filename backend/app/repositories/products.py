"""Catalogue data access with exact SQL filters."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Inventory, Product, ProductVariant


def _load():
    return selectinload(Product.variants).selectinload(ProductVariant.inventory)


async def get_product(session: AsyncSession, product_id: uuid.UUID) -> Product | None:
    stmt = select(Product).where(Product.id == product_id).options(_load())
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def search_products(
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
) -> tuple[list[Product], int]:
    filters = [Product.is_active.is_(True)]
    if query:
        like = f"%{query.strip()}%"
        filters.append(
            or_(
                Product.name.ilike(like),
                Product.description.ilike(like),
                Product.category.ilike(like),
            )
        )
    if category:
        filters.append(func.lower(Product.category) == category.strip().lower())
    if min_price_minor is not None:
        filters.append(Product.price_minor >= min_price_minor)
    if max_price_minor is not None:
        filters.append(Product.price_minor <= max_price_minor)
    if returnable_only:
        filters.append(Product.is_returnable.is_(True))

    stmt = select(Product).where(*filters).options(_load())
    if size or color or in_stock_only:
        stmt = stmt.join(ProductVariant, ProductVariant.product_id == Product.id)
        stmt = stmt.join(Inventory, Inventory.variant_id == ProductVariant.id)
        stmt = stmt.where(ProductVariant.is_active.is_(True))
        if size:
            stmt = stmt.where(func.upper(ProductVariant.size) == size.strip().upper())
        if color:
            stmt = stmt.where(func.lower(ProductVariant.color) == color.strip().lower())
        if in_stock_only:
            stmt = stmt.where(Inventory.available > 0)
        stmt = stmt.distinct()

    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = await session.scalar(count_stmt) or 0

    stmt = (
        stmt.order_by(Product.price_minor.asc(), Product.name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await session.execute(stmt)
    return list(result.scalars().unique().all()), int(total)


async def categories(session: AsyncSession) -> list[str]:
    result = await session.execute(
        select(Product.category).where(Product.is_active.is_(True)).distinct().order_by(Product.category)
    )
    return [row[0] for row in result.all()]


async def variant_available(session: AsyncSession, variant_id: uuid.UUID) -> int:
    from app.models import Inventory

    value = await session.scalar(
        select(Inventory.available).where(Inventory.variant_id == variant_id)
    )
    return int(value or 0)
