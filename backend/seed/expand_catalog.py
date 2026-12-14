"""Spread the demo catalogue over more unique product photos.

The seed gives every product *type* one photo, so 300 products currently share
only 29 photos. This idempotent maintenance task renames the most duplicated
products to the new product types that have their own photos in
frontend/img/products, without changing the product count.

Run from backend/:  python -m seed.expand_catalog
"""

from __future__ import annotations

import asyncio
import re

from sqlalchemy import distinct, func, select

from app.database.session import SessionLocal, dispose_engine
from app.models import Product
from seed.data import CATALOG, NEW_PRODUCT_TYPES


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def image_url(category: str, noun: str) -> str:
    """Matches Product.image_url built by seed.seed.product_image_url."""
    return f"/img/products/{slugify(category)}-{slugify(noun)}.jpg"


async def expand_catalog() -> None:
    async with SessionLocal() as session:
        total = 0
        for category, nouns in NEW_PRODUCT_TYPES.items():
            meta = CATALOG[category]
            products = list(
                (
                    await session.execute(
                        select(Product)
                        .where(Product.category == category)
                        .order_by(Product.slug)
                    )
                )
                .scalars()
                .all()
            )
            if not products:
                print(f"{category}: no products found, skipped")
                continue

            counts: dict[str, int] = {}
            for product in products:
                counts[product.image_url] = counts.get(product.image_url, 0) + 1

            new_urls = {image_url(category, noun) for noun in nouns}
            names = {product.name for product in products}

            for noun in nouns:
                url = image_url(category, noun)
                if any(product.image_url == url for product in products):
                    continue
                candidates = [p for p in products if p.image_url not in new_urls]
                if not candidates:
                    break
                # Prefer products whose current photo is the most duplicated.
                target = min(
                    candidates, key=lambda p: (-counts.get(p.image_url, 0), p.slug)
                )
                adjective = target.name.split(" ")[0]
                name = f"{adjective} {noun}"
                suffix = 2
                while name in names:
                    name = f"{adjective} {noun} {suffix}"
                    suffix += 1

                target.name = name
                target.image_url = url
                target.image_emoji = meta["emoji"]
                target.description = (
                    f"{name} made with {meta['material']}. "
                    f"Part of the demo {category} collection; all catalogue data is synthetic."
                )
                names.add(name)
                counts[url] = 1
                total += 1

            await session.commit()
            print(f"{category}: {len(nouns)} product types attached")

        product_count = int(
            await session.scalar(select(func.count()).select_from(Product)) or 0
        )
        distinct_images = int(
            await session.scalar(select(func.count(distinct(Product.image_url)))) or 0
        )
        print(
            f"products: {product_count}, distinct images: {distinct_images}, "
            f"reassigned this run: {total}"
        )


async def main() -> None:
    await expand_catalog()
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
