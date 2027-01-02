"""Producten die de gebruiker niet in de mail wil, ongeacht categorie.

Sleutel = AH-productnummer. De scans zelf blijven volledig opgeslagen; alleen de mail slaat ze over.
Bakkerij-producten horen hier niet: die beslist de gebruiker met Ja/Nee in de mail (``bakery``).
"""

from __future__ import annotations

from ah_scanner.offers import Offer, Snapshot

EXCLUDED: dict[int, str] = {
    197614: "Johma Zalm salade",  # 02-01-2027
}


def without_excluded(offers: list[Offer]) -> list[Offer]:
    return [o for o in offers if o.item.product_id not in EXCLUDED]


def snapshot_without_excluded(previous: Snapshot) -> Snapshot:
    """Vorige stand zonder uitgesloten producten, zodat ze niet als 'verdwenen' worden gemeld."""
    return {
        key: entry
        for key, entry in previous.items()
        if (entry.get("item") or {}).get("product_id") not in EXCLUDED
    }
