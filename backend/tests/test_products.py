"""Public catalogue tests: exact SQL filters, stock and availability."""

from __future__ import annotations

from conftest import make_product


async def test_catalogue_is_public(client, world) -> None:
    response = await client.get("/api/products")
    assert response.status_code == 200
    payload = response.json()
    assert payload["meta"]["total"] == 2
    assert payload["categories"] == ["Apparel", "Electronics"]


async def test_price_filter(client, world) -> None:
    response = await client.get("/api/products?max_price=200000")
    names = [item["name"] for item in response.json()["items"]]
    assert names == ["Coastal Linen Shirt"]

    response = await client.get("/api/products?min_price=200000")
    names = [item["name"] for item in response.json()["items"]]
    assert names == ["Nova Wireless Earbuds"]


async def test_category_and_search_filter(client, world) -> None:
    response = await client.get("/api/products?category=Electronics")
    assert [item["name"] for item in response.json()["items"]] == ["Nova Wireless Earbuds"]

    response = await client.get("/api/products?q=linen")
    assert [item["name"] for item in response.json()["items"]] == ["Coastal Linen Shirt"]


async def test_size_and_stock_filters(client, world, db) -> None:
    await make_product(
        db, "Aero Running Shoes", category="Shoes", price_minor=299900,
        size="9", color="blue", available=0, suffix="003",
    )
    size_filter = await client.get("/api/products?size=9")
    assert [item["name"] for item in size_filter.json()["items"]] == ["Aero Running Shoes"]

    in_stock = await client.get("/api/products?size=9&in_stock=true")
    assert in_stock.json()["items"] == []


async def test_availability_endpoint(client, world) -> None:
    product = world["shirt"]
    response = await client.get(f"/api/products/{product.id}/availability")
    assert response.status_code == 200
    payload = response.json()
    assert payload["in_stock"] is True
    assert payload["variants"][0]["available"] == 12

    missing = await client.get("/api/products/00000000-0000-0000-0000-000000000000/availability")
    assert missing.status_code == 404


async def test_pagination_bounds(client, world) -> None:
    response = await client.get("/api/products?page=1&page_size=1")
    assert len(response.json()["items"]) == 1
    assert response.json()["meta"]["total_pages"] == 2

    invalid = await client.get("/api/products?page_size=1000")
    assert invalid.status_code == 422
