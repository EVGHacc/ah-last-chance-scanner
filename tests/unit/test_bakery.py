import json

import pytest

from ah_scanner import bakery
from ah_scanner.models import Item
from ah_scanner.offers import Offer


def item(pid, title="AH Brood", cat="Bakkerij"):
    return Item(pid, title, "AH", "800 g", cat, 70.0, 2, "3.00", "0.90", "2026-12-27")


def offer(pid, cat="Bakkerij", store_id=1348):
    i = item(pid, cat=cat)
    return Offer(store_id, "AH Zandvoortselaan", i, f"{store_id}|{pid}|{i.expires}")


def test_seed_bevat_de_eerste_antwoorden(tmp_path):
    decisions = bakery.load_decisions(tmp_path)
    assert len(decisions) == 21
    assert decisions[bakery.SEED_ID_KAISER] == "ja"  # AH Kaiserbroodjes
    assert sum(d == "ja" for d in decisions.values()) == 5  # rond volkoren telt 2 producten


def test_bestand_op_data_branch_gaat_voor_seed(tmp_path):
    (tmp_path / bakery.FILE).write_text(
        json.dumps({str(bakery.SEED_ID_KAISER): {"title": "x", "decision": "nee"}}),
        encoding="utf-8",
    )
    assert bakery.load_decisions(tmp_path)[bakery.SEED_ID_KAISER] == "nee"


def test_kapot_bestand_valt_terug_op_seed(tmp_path):
    (tmp_path / bakery.FILE).write_text("{kapot", encoding="utf-8")
    assert len(bakery.load_decisions(tmp_path)) == 21


def test_classify_ja_blijft_nee_verdwijnt_onbekend_ter_beoordeling():
    decisions = {1: "ja", 2: "nee"}
    current = [offer(1), offer(2), offer(3), offer(3, store_id=1463), offer(9, cat="Vlees")]
    kept, review = bakery.classify(current, decisions)
    assert [o.item.product_id for o in kept] == [1, 3, 3, 9]  # nee eruit
    assert review == {3}  # alleen onbekende Bakkerij-producten


def test_classify_nee_geldt_ook_buiten_bakkerij():
    kept, review = bakery.classify([offer(7, cat="Vis"), offer(8, cat="Vlees")], {7: "nee"})
    assert [o.item.product_id for o in kept] == [8] and review == set()


def test_record_schrijft_beslissing_en_valideert(tmp_path):
    bakery.record(tmp_path, 123, "ja", "AH Tijger wit heel")
    data = json.loads((tmp_path / bakery.FILE).read_text(encoding="utf-8"))
    assert data["123"] == {"title": "AH Tijger wit heel", "decision": "ja"}
    assert bakery.load_decisions(tmp_path)[123] == "ja"
    with pytest.raises(ValueError):
        bakery.record(tmp_path, 123, "misschien", "x")
    with pytest.raises(ValueError):
        bakery.record(tmp_path, -5, "ja", "x")


def test_links_alleen_met_url_en_geheim(monkeypatch):
    monkeypatch.delenv("BAKERY_URL", raising=False)
    monkeypatch.delenv("BAKERY_LINK_SECRET", raising=False)
    assert bakery.links(123, "AH Brood") is None
    monkeypatch.setenv("BAKERY_URL", "https://w.example/")
    monkeypatch.setenv("BAKERY_LINK_SECRET", "geheim")
    yes, no = bakery.links(123, "AH Brood & Co")
    assert yes.startswith("https://w.example/bakkerij?") and "d=ja" in yes and "d=nee" in no
    assert "s=" + bakery.sign("geheim", 123, "ja", "AH Brood & Co") in yes
    assert "t=AH+Brood+%26+Co" in yes


def test_handtekening_hangt_af_van_alle_velden():
    base = bakery.sign("k", 1, "ja", "A")
    assert base == bakery.sign("k", 1, "ja", "A")
    assert len({base, bakery.sign("k", 2, "ja", "A"), bakery.sign("k", 1, "nee", "A"),
                bakery.sign("k", 1, "ja", "B"), bakery.sign("x", 1, "ja", "A")}) == 5  # fmt: skip


def test_handtekening_is_gelijk_aan_worker_vector():
    # Zelfde vector staat in worker/test/bakery.test.js; houdt Python en Worker in de pas.
    expected = "acb5c4312d99465a04982b841eb50f85ec4f97c5e666c2e52642a7e39a3ab25f"
    assert bakery.sign("geheim", 123, "ja", "AH Brood") == expected


def test_cli_legt_beslissing_vast_en_weigert_rommel(tmp_path):
    from ah_scanner import cli

    assert cli.main(["bakery-decision", "--data-root", str(tmp_path), "--product-id", "77",
                     "--decision", "nee", "--title", "AH Tijger"]) == 0  # fmt: skip
    assert bakery.load_decisions(tmp_path)[77] == "nee"
    assert cli.main(["bakery-decision", "--data-root", str(tmp_path), "--product-id", "7;rm",
                     "--decision", "ja"]) != 0  # fmt: skip
    assert cli.main(["bakery-decision", "--data-root", str(tmp_path), "--product-id", "7",
                     "--decision", "wellicht"]) != 0  # fmt: skip
