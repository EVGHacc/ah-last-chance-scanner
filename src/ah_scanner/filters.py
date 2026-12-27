"""Filterregels: categorie exact 'Vlees' of 'Vis', plus 'Bakkerij' vanaf 70% korting.

Of een Bakkerij-product in de mail komt, beslist de gebruiker per product (zie ``bakery``).
De namen ``meat_items``/``meat70`` zijn historisch: ze bevatten nu alle gevolgde categorieën.
Opgeslagen scans houden daardoor hetzelfde formaat.
"""

from __future__ import annotations

from collections.abc import Iterable

from ah_scanner.models import Item

CATEGORY = "Vlees"  # het weekrapport blijft bij deze categorie
CATEGORIES = ("Vlees", "Vis")  # volledig gevolgd, alle kortingspercentages bewaard
BAKERY = "Bakkerij"  # alleen vanaf MIN_DISCOUNT bewaard (grote categorie)
MIN_DISCOUNT = 70.0


def _num(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def to_item(row: dict) -> Item:
    markdown = row.get("markdown") or {}
    product = row.get("product") or {}
    price = row.get("bargainPrice") or {}
    return Item(
        product_id=product.get("id"),
        title=str(product.get("title") or ""),
        brand=str(product.get("brand") or ""),
        size=str(product.get("salesUnitSize") or ""),
        category=str(row.get("categoryTitle") or ""),
        discount_pct=_num(markdown.get("markdownPercentage")),
        stock=_num(row.get("stock")),
        price_was=price.get("priceWas"),
        price_now=price.get("priceNow"),
        expires=markdown.get("markdownExpirationDate"),
    )


def _category(row: dict) -> str:
    return str(row.get("categoryTitle") or "").strip().casefold()


def is_meat(row: dict) -> bool:
    """Exact 'Vlees' of 'Vis' (dus niet 'Vleeswaren'), of 'Bakkerij' vanaf 70% korting."""
    category = _category(row)
    if category in {c.casefold() for c in CATEGORIES}:
        return True
    pct = _num((row.get("markdown") or {}).get("markdownPercentage"))
    return category == BAKERY.casefold() and pct >= MIN_DISCOUNT


def meat_items(rows: Iterable[dict]) -> list[Item]:
    return [to_item(r) for r in rows if is_meat(r)]


def meat70(items: Iterable[Item]) -> list[Item]:
    return [i for i in items if i.discount_pct >= MIN_DISCOUNT]
