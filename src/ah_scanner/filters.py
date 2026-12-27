"""Filterregels: categorie exact 'Vlees' of 'Vis', of brood uit 'Bakkerij'; korting >= 70%.

De namen ``meat_items``/``meat70`` zijn historisch: ze bevatten nu alle gevolgde categorieën.
Opgeslagen scans houden daardoor hetzelfde formaat.
"""

from __future__ import annotations

from collections.abc import Iterable

from ah_scanner.models import Item

CATEGORY = "Vlees"  # het weekrapport blijft bij deze categorie
CATEGORIES = ("Vlees", "Vis")  # exacte AH-categorieën die volledig meetellen
BREAD_CATEGORY = "Bakkerij"
# Bakkerij telt alleen mee als de titel brood is (deelstring, hoofdletterongevoelig) ...
BREAD_WORDS = (
    "brood", "bol", "baguette", "ciabatta", "focaccia", "flatbread", "pistolet", "kaiser",
    "volkoren", "waldkorn", "desem", "tijger", "rogge", "pita", "naan",
)  # fmt: skip
# ... en geen zoete of hartige snack, bakmix of taart is (deze woorden winnen altijd).
NOT_BREAD_WORDS = ("mix", "koek", "cake", "croissant", "stengel", "taart", "muffin", "donut")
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


def is_bread(title: str) -> bool:
    text = title.casefold()
    return any(w in text for w in BREAD_WORDS) and not any(w in text for w in NOT_BREAD_WORDS)


def is_meat(row: dict) -> bool:
    """Exact 'Vlees' of 'Vis' (dus niet 'Vleeswaren'), of brood uit 'Bakkerij'."""
    category = str(row.get("categoryTitle") or "").strip().casefold()
    if category in {c.casefold() for c in CATEGORIES}:
        return True
    title = str((row.get("product") or {}).get("title") or "")
    return category == BREAD_CATEGORY.casefold() and is_bread(title)


def meat_items(rows: Iterable[dict]) -> list[Item]:
    return [to_item(r) for r in rows if is_meat(r)]


def meat70(items: Iterable[Item]) -> list[Item]:
    return [i for i in items if i.discount_pct >= MIN_DISCOUNT]
