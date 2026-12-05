"""Controle op ontbrekende scans, los van de Cloudflare Worker.

Een GitHub-workflow met eigen schedule kijkt om 18:00 Amsterdam of de scans sinds 17:30 zijn
binnengekomen. Zo valt ook een kapotte Worker of een verlopen GitHub-token op, waarbij niets meer
start en dus ook niets meer kan melden.

Een scanmoment telt pas mee als het minstens ``GRACE_MINUTES`` geleden is. Meer dan ``MAX_MISSING``
ontbrekende momenten (of geen scanbestand van vandaag) is een alarm.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ah_scanner import slots, storage

CHECK_HOUR = 18  # uur (Amsterdam) waarop de controle meetelt; de workflow draait ook in DST-uur
GRACE_MINUTES = 10
MAX_MISSING = 2


@dataclass(frozen=True)
class Verdict:
    day: str
    expected: int
    present: int
    missing: tuple[str, ...]

    @property
    def stalled(self) -> bool:
        return len(self.missing) > MAX_MISSING


def should_run(now: datetime, force: bool) -> bool:
    """De geplande run telt alleen in het controle-uur; handmatig (``force``) altijd."""
    return force or now.astimezone(slots.TZ).hour == CHECK_HOUR


def check(data_root: Path, now: datetime) -> Verdict:
    local = now.astimezone(slots.TZ)
    due = [
        s for s in slots.slots_for(local.date()) if s <= local - timedelta(minutes=GRACE_MINUTES)
    ]
    path = data_root / storage.SCANS_DIR / f"{local.date().isoformat()}.jsonl"
    seen: set[datetime] = set()
    for record in storage.read_day(path):
        try:
            seen.add(slots.parse_scheduled_at(str(record["scheduled_at"])))
        except (KeyError, ValueError):
            continue
    missing = tuple(s.strftime("%H:%M") for s in due if s not in seen)
    return Verdict(local.date().isoformat(), len(due), len(due) - len(missing), missing)


def subject(verdict: Verdict) -> str:
    return (
        f"AH scanner: scans lopen niet ({len(verdict.missing)} van {verdict.expected} "
        f"ontbreken op {verdict.day})"
    )


def body(verdict: Verdict) -> str:
    first, last = verdict.missing[0], verdict.missing[-1]
    return "\n".join(
        [
            f"Op {verdict.day} ontbreken {len(verdict.missing)} van de {verdict.expected} "
            f"scanmomenten die al voorbij zijn (eerste {first}, laatste {last}).",
            "",
            "Controleer in deze volgorde:",
            "1. De GitHub-token van de Cloudflare Worker (secret GITHUB_TOKEN): "
            "verlopen of ingetrokken?",
            "2. De Worker ah-scan-trigger in Cloudflare (crons en logs).",
            "3. De runs van de workflow AH scan in GitHub Actions.",
            "",
            "Deze melding komt van de workflow AH watchdog, die los van de Worker draait.",
        ]
    )
