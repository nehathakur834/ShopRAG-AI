"""Catalogue schemas."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

from app.schemas.common import ORMModel, Page


class VariantOut(ORMModel):
    id: uuid.UUID
    sku: str
    size: str
    color: str
    available: int = 0


class ProductOut(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    category: str
    description: str
    price_minor: int
    currency: str
    price_display: str
    is_returnable: bool
    image_emoji: str
    image_url: str | None = None
    in_stock: bool
    total_available: int
    variants: list[VariantOut]


class ProductCatalogPage(Page[ProductOut]):
    categories: list[str] = []


class ProductAvailabilityOut(BaseModel):
    product_id: uuid.UUID
    name: str
    in_stock: bool
    variants: list[VariantOut]
