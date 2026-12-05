import json
from datetime import datetime, timedelta

import pytest

from ah_scanner import cli, policy, slots, watchdog
from ah_scanner.slots import TZ

DAY = datetime(2026, 12, 5, tzinfo=TZ)


def at(hh, mm=0):
    return datetime(2026, 12, 5, hh, mm, tzinfo=TZ)


def write_scans(root, slot_list, day="2026-12-05"):
    path = root / "scans" / f"{day}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"scheduled_at": s.isoformat()}) for s in slot_list]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def slots_until(hh, mm):
    end = at(hh, mm)
    return [s for s in slots.slots_for(DAY.date()) if s <= end]


def test_alle_scans_aanwezig_is_geen_alarm(tmp_path):
    write_scans(tmp_path, slots_until(18, 0))
    verdict = watchdog.check(tmp_path, at(18, 5))
    assert verdict.expected == 6 and verdict.present == 6 and not verdict.stalled


def test_een_scanmoment_geldt_pas_na_de_uitstelperiode(tmp_path):
    write_scans(tmp_path, slots_until(17, 50))  # 17:55 is om 18:00 nog geen 10 min geleden
    verdict = watchdog.check(tmp_path, at(18, 0))
    assert verdict.expected == 5 and not verdict.missing


def test_twee_ontbrekende_scans_is_nog_geen_alarm_drie_wel(tmp_path):
    seen = slots_until(17, 55)
    write_scans(tmp_path, seen[:-2])
    two = watchdog.check(tmp_path, at(18, 5))
    assert two.missing == ("17:50", "17:55") and not two.stalled
    write_scans(tmp_path, seen[:-3])
    three = watchdog.check(tmp_path, at(18, 5))
    assert three.missing == ("17:45", "17:50", "17:55") and three.stalled


def test_geen_bestand_is_een_alarm_en_rommelregels_tellen_niet_mee(tmp_path):
    assert watchdog.check(tmp_path, at(18, 5)).stalled
    path = tmp_path / "scans" / "2026-12-05.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps({"x": 1}) + "\n" + json.dumps({"scheduled_at": "kapot"}) + "\n",
        encoding="utf-8",
    )
    verdict = watchdog.check(tmp_path, at(18, 5))
    assert verdict.present == 0 and verdict.stalled


def test_zomertijd_gebruikt_amsterdamse_tijd_en_utc_invoer():
    utc = datetime.fromisoformat
    assert watchdog.should_run(datetime(2027, 7, 5, 18, 5, tzinfo=TZ), False)
    assert watchdog.should_run(utc("2027-07-05T16:05:00+00:00"), False)  # 18:05 Amsterdam
    assert watchdog.should_run(utc("2026-12-05T17:05:00+00:00"), False)  # 18:05 Amsterdam
    assert not watchdog.should_run(utc("2026-12-05T16:05:00+00:00"), False)  # 17:05 Amsterdam
    assert watchdog.should_run(utc("2026-12-05T16:05:00+00:00"), True)


class Mailer:
    def __init__(self, ok=True):
        self.ok, self.sent = ok, []

    def __call__(self, payload):
        self.sent.append(payload)
        return self.ok


@pytest.fixture
def mail_env(monkeypatch):
    monkeypatch.setenv("AH_MAIL_FROM", "van@example.test")
    monkeypatch.setenv("AH_MAIL_TO", "naar@example.test")
    monkeypatch.setenv("RESEND_API_KEY", "geheim")


def test_cli_buiten_het_controle_uur_doet_niets(tmp_path, capsys):
    code = cli.watchdog_check(tmp_path, True, False, now=lambda: at(20, 0), send=Mailer())
    assert code == cli.EXIT_OK and "skipped" in capsys.readouterr().out


def test_cli_gezond_mailt_niet(tmp_path, mail_env, capsys):
    write_scans(tmp_path, slots_until(18, 0))
    mailer = Mailer()
    code = cli.watchdog_check(tmp_path, True, False, now=lambda: at(18, 5), send=mailer)
    assert code == cli.EXIT_OK and mailer.sent == []
    assert "stalled=False" in capsys.readouterr().out


def test_cli_alarm_mailt_en_geeft_foutcode_zonder_geheimen(tmp_path, mail_env, capsys):
    mailer = Mailer()
    code = cli.watchdog_check(tmp_path, True, False, now=lambda: at(18, 5), send=mailer)
    assert code == cli.EXIT_STALLED and len(mailer.sent) == 1
    payload = mailer.sent[0]
    assert payload["to"] == ["naar@example.test"] and "ontbreken" in payload["subject"]
    assert "GITHUB_TOKEN" in payload["text"] and "geheim" not in payload["text"]
    assert "geheim" not in capsys.readouterr().out


def test_cli_alarm_zonder_mailvlag_of_met_mailfout_of_zonder_config(tmp_path, monkeypatch):
    now = lambda: at(18, 5)  # noqa: E731
    assert cli.watchdog_check(tmp_path, False, False, now=now) == cli.EXIT_STALLED
    for var in ("AH_MAIL_FROM", "AH_MAIL_TO", "RESEND_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert cli.watchdog_check(tmp_path, True, False, now=now) == cli.EXIT_NOTIFY_FAILED
    monkeypatch.setenv("AH_MAIL_FROM", "a@b.test")
    monkeypatch.setenv("AH_MAIL_TO", "c@d.test")
    code = cli.watchdog_check(tmp_path, True, False, now=now, send=Mailer(ok=False))
    assert code == cli.EXIT_NOTIFY_FAILED


def test_cli_force_draait_ook_buiten_het_uur(tmp_path):
    code = cli.watchdog_check(tmp_path, False, True, now=lambda: at(20, 0) + timedelta(0))
    assert code == cli.EXIT_STALLED


def test_cli_main_commando(tmp_path, capsys):
    assert cli.main(["watchdog", "--data-root", str(tmp_path)]) in (cli.EXIT_OK, cli.EXIT_STALLED)
    assert "WATCHDOG" in capsys.readouterr().out


def test_policy_staat_schedule_alleen_voor_de_watchdog_toe(tmp_path):
    wf = tmp_path / ".github/workflows"
    wf.mkdir(parents=True)
    for name in policy.ALLOWED_WORKFLOWS:
        (wf / name).write_text(
            "contents: read\nchanges:\npolicy:\nah-tests:\nindependent-review:\n"
        )
    (wf / "watchdog.yml").write_text("on:\n  schedule:\n")
    assert policy.static_review(tmp_path) == []
    (wf / "export.yml").write_text("on:\n  schedule:\n")
    assert any("export.yml" in i and "schedule" in i for i in policy.static_review(tmp_path))
