"""Catalogue endpoints with semantic text search and exact catalogue filters."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_session
from app.schemas.common import Page
from app.schemas.product import (
    ProductAvailabilityOut,
    ProductCatalogPage,
    ProductOut,
)
from app.services import product_service

router = APIRouter(prefix="/api/products", tags=["products"])


@router.get("", response_model=ProductCatalogPage)
async def list_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=60),
    q: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=80),
    min_price: int | None = Query(None, ge=0, description="Minimum price in minor units (paise)"),
    max_price: int | None = Query(None, ge=0, description="Maximum price in minor units (paise)"),
    size: str | None = Query(None, max_length=8),
    color: str | None = Query(None, max_length=32),
    in_stock: bool = Query(False),
    returnable: bool = Query(False),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await product_service.list_products(
        session,
        page=page,
        page_size=page_size,
        query=q,
        category=category,
        min_price_minor=min_price,
        max_price_minor=max_price,
        size=size,
        color=color,
        in_stock_only=in_stock,
        returnable_only=returnable,
    )


@router.get("/search", response_model=Page[ProductOut])
async def search_products(
    q: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=80),
    min_price: int | None = Query(None, ge=0),
    max_price: int | None = Query(None, ge=0),
    size: str | None = Query(None, max_length=8),
    color: str | None = Query(None, max_length=32),
    in_stock: bool = Query(False),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=60),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await product_service.list_products(
        session,
        page=page,
        page_size=page_size,
        query=q,
        category=category,
        min_price_minor=min_price,
        max_price_minor=max_price,
        size=size,
        color=color,
        in_stock_only=in_stock,
    )


@router.get("/{product_id}/availability", response_model=ProductAvailabilityOut)
async def availability(
    product_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> dict:
    return await product_service.availability(session, product_id)
