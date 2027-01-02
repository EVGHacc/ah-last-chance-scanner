"""Opmaak van de mail: een kaart per product (HTML) met een tekstversie als terugval."""

from __future__ import annotations

from datetime import datetime
from html import escape

from ah_scanner import bakery
from ah_scanner.enrich import JA, NEE, Enrichment
from ah_scanner.models import Item, ScanResult
from ah_scanner.offers import Offer
from ah_scanner.quality import Quality, assess

FREEZE_LABEL = {JA: "Ja", NEE: "Nee"}
MAX_STORAGE_CHARS = 300


def eur(value: object) -> str:
    try:
        return f"€ {float(value):.2f}".replace(".", ",")  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(value or "-")


def nl_date(value: str | None) -> str:
    parts = (value or "").split("-")
    return "-".join(reversed(parts)) if len(parts) == 3 else (value or "-")


def scan_day(scan: ScanResult) -> str | None:
    """Datum (YYYY-MM-DD, Amsterdam) van het scanmoment; None als die niet te lezen is."""
    try:
        return datetime.fromisoformat(scan.scheduled_at).date().isoformat()
    except ValueError:
        return None


def validity(item: Item, today: str | None) -> tuple[str, bool]:
    """(tekst, alleen_vandaag): 'Alleen vandaag' bij einddatum vandaag, anders 'Tot dd-mm-jjjj'."""
    if today and item.expires == today:
        return "Alleen vandaag", True
    return f"Tot {nl_date(item.expires)}", False


def freeze_label(info: Enrichment | None) -> str:
    return FREEZE_LABEL.get(info.freeze, "Onbekend") if info else "Onbekend"


def _storage(info: Enrichment | None) -> str:
    text = (info.storage if info else "")[:MAX_STORAGE_CHARS]
    return text


def _info(info: dict[int, Enrichment], item: Item) -> Enrichment | None:
    return info.get(item.product_id) if isinstance(item.product_id, int) else None


SCOPE = "Vlees, vis en brood"


def summary_line(total: int, added: list[Offer], removed: list[Offer], review: int = 0) -> str:
    line = f"Nu {total} aanbiedingen {SCOPE} ≥ 70% · {len(added)} nieuw · {len(removed)} verdwenen"
    return line + (f" · {review} te beoordelen" if review else "")


def split_review(offers: list[Offer], review: set[int]) -> tuple[list[Offer], list[Offer]]:
    """(gewone aanbiedingen, één aanbieding per Bakkerij-product dat nog beoordeeld moet worden)."""
    main: list[Offer] = []
    pending: dict[int, Offer] = {}
    for offer in offers:
        pid = offer.item.product_id
        if bakery.is_bakery(offer.item.category) and pid in review:
            pending.setdefault(pid, offer)
        else:
            main.append(offer)
    return main, list(pending.values())


def _review_stores(offers: list[Offer], pid: int) -> str:
    return ", ".join(sorted({o.store for o in offers if o.item.product_id == pid}))


REVIEW_TITLE = "Nieuw in Bakkerij: moet dit in de scanner?"


def subject(total: int, added: list[Offer], removed: list[Offer]) -> str:
    counts = f"(+{len(added)} / -{len(removed)})"
    return f"AH Laatste Kans: {total} aanbiedingen {SCOPE} >= 70% {counts}"


def _gram(value: float) -> str:
    return f"{value:.0f} g"


def quality_of(offer: Offer) -> Quality:
    return assess(offer.item.title, offer.item.size, offer.item.stock)


def family_text(q: Quality) -> str:
    """Eén regel over het nut voor een gezin van vier; leeg als het gewicht onbekend is."""
    if q.total_grams is None or q.pack_grams is None:
        return ""
    enough = "genoeg voor 4 personen" if q.enough_for_four else "te weinig voor 4 personen"
    if q.stock >= 2:
        return f"{q.stock:g} × {_gram(q.pack_grams)} = {_gram(q.total_grams)}, {enough}"
    return f"{_gram(q.total_grams)}, {enough}"


def _notes_text(scan: ScanResult, unread: list[str]) -> str:
    note = ""
    if unread:
        note += f"\n\nLet op: niet gelezen (laatst bekende stand getoond): {', '.join(unread)}."
    if scan.late:
        note += f"\nLate scan: gepland {scan.scheduled_at}, gestart {scan.started_at}."
    return note


def _offer_line(offer: Offer, info: dict[int, Enrichment], today: str | None) -> str:
    item, extra = offer.item, _info(info, offer.item)
    when = validity(item, today)[0].lower()
    q = quality_of(offer)
    tags = ("[TOP] " if q.top else "[POPULAIR] " if q.popular else "") + (
        "[NIEUW] " if offer.is_new else ""
    )
    line = (
        f"  {tags}{item.title} ({item.size}) "
        f"{item.discount_pct:.0f}% korting, {eur(item.price_now)} (was {eur(item.price_was)}), "
        f"voorraad {item.stock:g}, {when}, "
        f"invriesbaar: {freeze_label(extra)}"
    )
    if offer.stale:
        line += " (laatst bekend)"
    if family := family_text(q):
        line += f"\n    Gezin van 4: {family}"
    if _storage(extra):
        line += f"\n    Bewaren: {_storage(extra)}"
    return line


def render_text(
    offers: list[Offer],
    added: list[Offer],
    removed: list[Offer],
    unread: list[str],
    scan: ScanResult,
    info: dict[int, Enrichment],
    review: set[int] | None = None,
) -> str:
    everything = offers
    offers, pending = split_review(offers, review or set())
    added = split_review(added, review or set())[0]  # 'nieuw' telt alleen de gewone lijst
    lines = [summary_line(len(offers), added, removed, len(pending))]
    if removed:
        lines += ["", "Verdwenen sinds de vorige mail:"]
        lines += [f"  - {o.store}: {o.item.title} ({o.item.size})" for o in removed]
    for store in scan.stores:
        mine = [o for o in offers if o.store_id == store.store_id]
        lines += ["", f"{store.store} ({len(mine)})"]
        lines += [_offer_line(o, info, scan_day(scan)) for o in mine] or ["  Geen 70%-aanbiedingen"]
    if pending:
        lines += ["", REVIEW_TITLE]
        for o in pending:
            pid = o.item.product_id
            lines.append(
                f"  - {o.item.title} ({o.item.size}), {eur(o.item.price_now)}, "
                f"{_review_stores(everything, pid)}"
            )
            choice = bakery.links(pid, o.item.title)
            if choice:
                lines += [f"    Ja: {choice[0]}", f"    Nee: {choice[1]}"]
    return "\n".join(lines) + _notes_text(scan, unread)


def _hide_button(item: Item) -> str:
    choice = bakery.links(item.product_id, item.title)
    if not choice:
        return ""
    return (
        f'<div style="margin-top:8px"><a href="{escape(choice[1], quote=True)}" '
        'style="display:inline-block;padding:6px 12px;border:1px solid #d0d5dd;border-radius:8px;'
        'color:#475467;font-size:13px;text-decoration:none">Niet meer laten zien</a></div>'
    )


def _card(
    offer: Offer, info: Enrichment | None, today: str | None, *, hideable: bool = True
) -> str:
    e, item = escape, offer.item
    image = (
        f'<img src="{e(info.image_url, quote=True)}" width="120" alt="{e(item.title)}" '
        'style="display:block;border-radius:8px;border:0">'
        if info and info.image_url
        else '<div style="width:120px;height:90px;background:#eee;border-radius:8px"></div>'
    )
    freeze = freeze_label(info)
    colour = {"Ja": "#1a7f37", "Nee": "#b42318"}.get(freeze, "#667085")
    storage = _storage(info)
    life = info.lifespan if info and info.lifespan else ""
    banner = (
        '<tr><td colspan="2" style="background:#1a7f37;color:#fff;font-weight:700;'
        'font-size:13px;letter-spacing:1px;padding:4px 10px;border-radius:8px">'
        "NIEUW</td></tr>"
        if offer.is_new
        else ""
    )
    q = quality_of(offer)
    chips = ""
    if q.top:
        chips += (
            '<span style="background:#175cd3;color:#fff;border-radius:6px;padding:2px 8px;'
            'font-size:12px;font-weight:700">TOPAANBIEDING VOOR 4</span> '
        )
    elif q.popular:
        chips += (
            '<span style="background:#eff8ff;color:#175cd3;border-radius:6px;padding:2px 8px;'
            'font-size:12px;font-weight:700">POPULAIR</span> '
        )
    family = family_text(q)
    family_html = (
        f'<div style="font-size:13px;margin-top:4px"><b>Gezin van 4:</b> {e(family)}</div>'
        if family
        else ""
    )
    stale = (
        '<div style="color:#b42318;font-size:12px">Laatst bekende stand (winkel niet gelezen)</div>'
        if offer.stale
        else ""
    )
    when, only_today = validity(item, today)
    when_html = (
        '<span style="background:#fef0c7;color:#b54708;border-radius:6px;padding:2px 8px;'
        f'font-size:12px;font-weight:700">{e(when.upper())}</span>'
        if only_today
        else f'<span style="font-size:13px">{e(when)}</span>'
    )
    rows = [
        f'<div style="font-weight:700;font-size:16px">{chips}{e(item.title)}</div>',
        f'<div style="color:#667085;font-size:13px">{e(item.brand)} · {e(item.size)}</div>',
        '<div style="margin:6px 0">'
        '<span style="background:#e6007e;color:#fff;border-radius:6px;padding:2px 8px;'
        f'font-weight:700">-{item.discount_pct:.0f}%</span> '
        f'<span style="font-size:18px;font-weight:700">{e(eur(item.price_now))}</span> '
        f'<span style="color:#667085;text-decoration:line-through">{e(eur(item.price_was))}</span>'
        "</div>",
        f'<div style="font-size:13px">voorraad {item.stock:g} · {when_html}</div>',
        family_html,
        '<div style="font-size:14px;margin-top:6px"><b>Invriesbaar:</b> '
        f'<span style="color:{colour};font-weight:700">{freeze}</span></div>',
        stale,
    ]
    if storage:
        rows.append(f'<div style="font-size:12px;color:#475467"><b>Bewaren:</b> {e(storage)}</div>')
    if life:
        rows.append(
            f'<div style="font-size:12px;color:#475467"><b>Houdbaarheid:</b> {e(life)}</div>'
        )
    if hideable:
        rows.append(_hide_button(item))
    return (
        '<table role="presentation" width="100%" style="border:1px solid #e4e7ec;'
        f'border-radius:12px;margin:0 0 12px;padding:10px">{banner}<tr>'
        f'<td width="130" valign="top">{image}</td>'
        f'<td valign="top">{"".join(rows)}</td></tr></table>'
    )


BUTTON = (
    "display:inline-block;padding:8px 18px;border-radius:8px;color:#fff;"
    "font-weight:700;text-decoration:none;margin-right:8px"
)


def _review_html(
    pending: list[Offer], everything: list[Offer], info: dict[int, Enrichment], today: str | None
) -> str:
    e = escape
    parts = [
        '<div style="background:#f9f5ff;border-radius:12px;padding:8px 12px;margin:16px 0">',
        f'<h3 style="margin:8px 0">{e(REVIEW_TITLE)}</h3>',
        '<p style="font-size:13px;color:#475467;margin:0 0 8px">Je antwoord geldt vanaf de '
        "volgende scan.</p>",
    ]
    for offer in pending:
        pid = offer.item.product_id
        parts.append(_card(offer, _info(info, offer.item), today, hideable=False))
        stores = _review_stores(everything, pid)
        parts.append(f'<div style="font-size:13px;margin:-6px 0 6px">Bij: {e(stores)}</div>')
        choice = bakery.links(pid, offer.item.title)
        if choice:
            parts.append(
                '<div style="margin:0 0 16px">'
                f'<a href="{e(choice[0], quote=True)}" style="{BUTTON};background:#1a7f37">Ja</a>'
                f'<a href="{e(choice[1], quote=True)}" style="{BUTTON};background:#b42318">Nee</a>'
                "</div>"
            )
        else:
            parts.append(
                '<div style="font-size:13px;color:#667085;margin:0 0 16px">'
                "Knoppen nog niet ingesteld: geef je antwoord aan Claude.</div>"
            )
    parts.append("</div>")
    return "".join(parts)


def render_html(
    offers: list[Offer],
    added: list[Offer],
    removed: list[Offer],
    unread: list[str],
    scan: ScanResult,
    info: dict[int, Enrichment],
    review: set[int] | None = None,
) -> str:
    e = escape
    everything = offers
    offers, pending = split_review(offers, review or set())
    added = split_review(added, review or set())[0]  # 'nieuw' telt alleen de gewone lijst
    summary = summary_line(len(offers), added, removed, len(pending))
    parts = [
        '<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:640px">',
        f'<h2 style="margin:0 0 8px">{e(summary)}</h2>',
    ]
    if removed:
        items = "".join(
            f"<li>{e(o.store)}: {e(o.item.title)} ({e(o.item.size)})</li>" for o in removed
        )
        parts.append(
            '<div style="background:#fef3f2;border-radius:8px;padding:8px 12px;margin:0 0 12px">'
            f'<b>Verdwenen sinds de vorige mail</b><ul style="margin:4px 0">{items}</ul></div>'
        )
    for store in scan.stores:
        mine = [o for o in offers if o.store_id == store.store_id]
        parts.append(f'<h3 style="margin:16px 0 8px">{e(store.store)} ({len(mine)})</h3>')
        parts += [_card(o, _info(info, o.item), scan_day(scan)) for o in mine] or [
            '<p style="color:#667085;margin:0 0 12px">Geen 70%-aanbiedingen</p>'
        ]
    if pending:
        parts.append(_review_html(pending, everything, info, scan_day(scan)))
    notes = e(_notes_text(scan, unread).strip()).replace("\n", "<br>")
    if notes:
        parts.append(f'<p style="color:#b42318;font-size:13px">{notes}</p>')
    parts.append("</div>")
    return "".join(parts)
