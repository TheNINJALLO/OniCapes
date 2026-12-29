"""Access checks with real catalogue, group and submission files."""
from pathlib import Path

import pytest

from endstone_oni_capes.access_profile import (
    BASE_GROUP, bundled_ids, install_restricted_profile, summary,
)
from endstone_oni_capes.catalogue import install_defaults
from endstone_oni_capes.management import CatalogueManager


ALICE = "xuid:101"
BOB = "uuid:00000000-0000-4000-8000-000000000002"
ROYAL = "tk_royal_standard"


@pytest.fixture()
def club(tmp_path: Path):
    install_defaults(tmp_path)
    manager = CatalogueManager(tmp_path)
    install_restricted_profile(manager)
    return manager


def available(manager, who, *, op=False):
    return {key for key, cape in manager.capes.items()
            if manager.allowed(who, cape, lambda _: False, operator_base=op)}


def test_default_access_in_existing_restricted_profile(club):
    club.remember(ALICE, "Alice")
    assert club.state["groups"][BASE_GROUP]["members"] == []
    paths = (club.root / "catalogue.json", club.state_path)
    before = [p.read_bytes() for p in paths]
    returning = CatalogueManager(club.root)
    install_restricted_profile(returning)
    assert available(returning, ALICE) == available(returning, BOB) == bundled_ids()
    assert len(bundled_ids()) == 300
    assert [p.read_bytes() for p in paths] == before
    assert summary(returning, "Alice")["member"]
    assert returning.snapshot(True)["groups"][BASE_GROUP]["members"] == [ALICE]
    public = returning.snapshot()
    assert all(c["base_access"] for c in public["capes"])
    assert "players" not in public and "groups" not in public


def test_revoke_survives_rejoin_and_other_access_stays_independent(club):
    club.remember(ALICE, "Alice")
    club.act("grant", {"cape": ROYAL, "player": ALICE})
    club.act("group_remove", {"group": BASE_GROUP, "player": "Alice"})
    assert available(club, ALICE) == {ROYAL}
    club.reload()
    install_restricted_profile(club)
    club.remember(ALICE, "AliceRenamed")
    assert not summary(club, ALICE)["member"]
    assert available(club, ALICE) == {ROYAL}
    assert available(club, BOB) == bundled_ids()
    assert ALICE not in club.snapshot(True)["groups"][BASE_GROUP]["members"]
    club.act("group_add", {"group": BASE_GROUP, "player": ALICE})
    assert summary(club, ALICE)["member"]
    assert available(club, ALICE) == bundled_ids()


def test_denies_disabled_and_staff_unlinked_capes(club):
    club.act("deny", {"player": ALICE, "cape": ROYAL})
    club.act("cape_update", {"id": "kingdom_crest", "changes": {"enabled": False}})
    club.act("cape_update", {"id": "oni_shadow", "changes": {"groups": []}})
    assert available(club, ALICE) == bundled_ids() - {ROYAL, "kingdom_crest", "oni_shadow"}
    assert available(club, ALICE, op=True) == bundled_ids() - {ROYAL, "kingdom_crest"}
    assert available(club, BOB) == bundled_ids() - {"kingdom_crest", "oni_shadow"}


def test_kingdom_name_and_category_do_not_unlock_custom_capes(club):
    png = (club.root / "capes" / (ROYAL + ".png")).read_bytes()
    sid = club.submit_player(club.ticket(ALICE), {"name": "TK Royal"}, png)
    change = {"submission": sid, "id": "tk_custom", "category": "The Kingdom (TK)"}
    with pytest.raises(ValueError, match="Base access"):
        club.act("approve", {**change, "groups": [BASE_GROUP]})
    club.act("approve", change)
    assert "tk_custom" in available(club, ALICE)
    assert "tk_custom" not in available(club, BOB)
    assert "tk_custom" not in available(club, BOB, op=True)
    assert not club.snapshot()["capes"][-1]["base_access"]
