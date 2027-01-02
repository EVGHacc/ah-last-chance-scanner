"""Per product beslist de gebruiker of het in de mail hoort (ja/nee).

- ``SEED`` (in de code) bevat de eerste antwoorden; ``bakkerij.json`` op de data-branch gaat voor.
- Een onbekend Bakkerij-product komt apart in de mail met Ja/Nee-knoppen ("te beoordelen").
- Elk ander product heeft de knop "Niet meer laten zien"; die legt ``nee`` vast, ook voor Vlees/Vis.
- Een knop opent de Worker (``BAKERY_URL``); die controleert de HMAC-handtekening en start de
  workflow ``bakkerij.yml``, die ``record`` aanroept. Het antwoord geldt vanaf de volgende scan.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from urllib.parse import urlencode

from ah_scanner.bakery_seed import SEED
from ah_scanner.offers import Offer

FILE = "bakkerij.json"
CATEGORY = "Bakkerij"
DECISIONS = ("ja", "nee")
SEED_ID_KAISER = next(pid for pid, (title, _) in SEED.items() if title == "AH Kaiserbroodjes")
MAX_TITLE = 120


def is_bakery(category: str) -> bool:
    return category.strip().casefold() == CATEGORY.casefold()


def _read(root: Path) -> dict:
    try:
        data = json.loads((root / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_decisions(root: Path) -> dict[int, str]:
    """{productnummer: 'ja'|'nee'}; het bestand op de data-branch gaat voor de seed."""
    decisions = {pid: decision for pid, (_, decision) in SEED.items()}
    for key, entry in _read(root).items():
        decision = entry.get("decision") if isinstance(entry, dict) else None
        if str(key).isdigit() and decision in DECISIONS:
            decisions[int(key)] = decision
    return decisions


def record(root: Path, product_id: int, decision: str, title: str) -> None:
    """Leg één beslissing vast in ``bakkerij.json`` (overschrijft een eerdere voor dat product)."""
    if not isinstance(product_id, int) or product_id <= 0:
        raise ValueError("ongeldig productnummer")
    if decision not in DECISIONS:
        raise ValueError("beslissing moet 'ja' of 'nee' zijn")
    data = _read(root)
    data[str(product_id)] = {"title": title.strip()[:MAX_TITLE], "decision": decision}
    ordered = dict(sorted(data.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 0))
    (root / FILE).write_text(
        json.dumps(ordered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def classify(offers: list[Offer], decisions: dict[int, str]) -> tuple[list[Offer], set[int]]:
    """(aanbiedingen zonder 'nee'-producten, productnummers van onbekende Bakkerij-producten)."""
    kept: list[Offer] = []
    review: set[int] = set()
    for offer in offers:
        decision = decisions.get(offer.item.product_id)
        if decision == "nee":
            continue
        if decision is None and is_bakery(offer.item.category):
            review.add(offer.item.product_id)
        kept.append(offer)
    return kept, review


def sign(secret: str, product_id: int, decision: str, title: str) -> str:
    """HMAC-SHA256 (hex) over 'productnummer\\nbeslissing\\ntitel'; gelijk aan de Worker."""
    message = f"{product_id}\n{decision}\n{title}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def links(product_id: int, title: str) -> tuple[str, str] | None:
    """(ja-link, nee-link), of None zolang ``BAKERY_URL``/``BAKERY_LINK_SECRET`` ontbreken."""
    base, secret = os.getenv("BAKERY_URL", "").rstrip("/"), os.getenv("BAKERY_LINK_SECRET", "")
    if not (base and secret):
        return None
    title = title[:MAX_TITLE]

    def link(decision: str) -> str:
        query = {"p": product_id, "d": decision, "t": title}
        query["s"] = sign(secret, product_id, decision, title)
        return f"{base}/bakkerij?{urlencode(query)}"

    return link("ja"), link("nee")
