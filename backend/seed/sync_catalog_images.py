"""Make sure every catalogue photo on disk is represented in the database.

Every file in frontend/img/products is a product photo named
"<category-slug>-<product-type-slug>.jpg". This idempotent task creates a
product (with variants and inventory) for any photo that no product uses yet,
in the category encoded in its filename.

Run from backend/:  python -m seed.sync_catalog_images
"""

from __future__ import annotations

import asyncio
import random
import re
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import settings
from app.database.session import SessionLocal, dispose_engine
from app.models import Inventory, Product, ProductVariant
from seed.data import CATALOG

RNG = random.Random(4242)


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


CATEGORY_SLUGS = sorted(
    ((slugify(category), category) for category in CATALOG), key=lambda item: -len(item[0])
)


def parse_filename(name: str) -> tuple[str, str] | None:
    """Return (category, product type) for a catalogue photo filename."""
    stem = name[: -len(".jpg")]
    for category_slug, category in CATEGORY_SLUGS:
        prefix = f"{category_slug}-"
        if not stem.startswith(prefix):
            continue
        type_slug = stem[len(prefix):]
        for noun in CATALOG[category]["nouns"]:
            if slugify(noun) == type_slug:
                return category, noun
        return category, " ".join(word.capitalize() for word in type_slug.split("-"))
    return None


def sku_prefix(category: str) -> str:
    return "".join(word[0] for word in category.replace("&", "").split()).upper()[:3]


async def sync_images() -> None:
    products_dir = settings.frontend_path / "img" / "products"
    files = sorted(products_dir.glob("*.jpg"))
    if not files:
        print(f"no catalogue photos found in {products_dir}")
        return

    async with SessionLocal() as session:
        existing_urls = {
            url
            for (url,) in (await session.execute(select(Product.image_url))).all()
            if url
        }
        existing_names = {
            name for (name,) in (await session.execute(select(Product.name))).all()
        }
        slugs = {
            slug for (slug,) in (await session.execute(select(Product.slug))).all()
        }
        highest = 0
        for slug in slugs:
            match = re.search(r"-(\d+)$", slug)
            if match:
                highest = max(highest, int(match.group(1)))

        created = 0
        skipped = 0
        for path in files:
            url = f"/img/products/{path.name}"
            if url in existing_urls:
                skipped += 1
                continue
            parsed = parse_filename(path.name)
            if parsed is None:
                print(f"skipped {path.name}: no category matched")
                continue
            category, noun = parsed
            meta = CATALOG[category]

            highest += 1
            idx = highest
            product_slug = (
                f"{category.lower().replace(' & ', '-').replace(' ', '-')}-{idx:03d}"
            )
            while product_slug in slugs:
                highest += 1
                idx = highest
                product_slug = (
                    f"{category.lower().replace(' & ', '-').replace(' ', '-')}-{idx:03d}"
                )

            adjective = meta["adjectives"][idx % len(meta["adjectives"])]
            name = f"{adjective} {noun}"
            suffix = 2
            while name in existing_names:
                name = f"{adjective} {noun} {suffix}"
                suffix += 1

            low, high = meta["price_range"]
            product = Product(
                name=name,
                slug=product_slug,
                category=category,
                description=(
                    f"{name} made with {meta['material']}. "
                    f"Part of the demo {category} collection; all catalogue data is synthetic."
                ),
                price_minor=RNG.randrange(low, high, 10000),
                currency="INR",
                is_returnable=not (category == "Beauty" and RNG.random() < 0.4),
                image_emoji=meta["emoji"],
                image_url=url,
            )
            session.add(product)
            await session.flush()

            colors = RNG.sample(meta["colors"], k=min(2, len(meta["colors"])))
            for size in meta["sizes"]:
                for color in colors:
                    sku_size = "".join(ch for ch in size.upper() if ch.isalnum())
                    variant = ProductVariant(
                        product_id=product.id,
                        sku=f"{sku_prefix(category)}-{idx:04d}-{sku_size}-{color[:3].upper()}",
                        size=size,
                        color=color,
                    )
                    session.add(variant)
                    await session.flush()
                    session.add(
                        Inventory(
                            variant_id=variant.id,
                            available=0 if RNG.random() < 0.08 else RNG.randint(1, 40),
                            reserved=0,
                        )
                    )

            existing_urls.add(url)
            existing_names.add(name)
            slugs.add(product_slug)
            created += 1
            print(f"created {name} ({category}) -> {url}")

        await session.commit()

        product_count = int(
            await session.scalar(select(func.count()).select_from(Product)) or 0
        )
        distinct_images = int(
            await session.scalar(
                select(func.count(func.distinct(Product.image_url)))
            )
            or 0
        )
        print(
            f"photos on disk: {len(files)}, already linked: {skipped}, "
            f"products created: {created}, products now: {product_count}, "
            f"distinct images now: {distinct_images}"
        )


async def main() -> None:
    await sync_images()
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
