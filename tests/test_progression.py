"""Integration tests against the real manager, templates, HTTP handler and persisted data."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import pytest

from endstone_oni_capes import designs, progression
from endstone_oni_capes.access_profile import BASE_GROUP, install_restricted_profile
from endstone_oni_capes.backend import Backend, DEFAULT_BACKEND, install_backend_files
from endstone_oni_capes.catalogue import install_defaults
from endstone_oni_capes.management import CatalogueManager
from endstone_oni_capes.progression import BY_CAPE, PACKS
from endstone_oni_capes.storage import Preferences, atomic_json


A, B = "xuid:102", "xuid:103"


@pytest.fixture
def manager(tmp_path):
    install_defaults(tmp_path)
    m = CatalogueManager(tmp_path, enable_progression=True)
    install_restricted_profile(m)
    m.remember(A, "Alice")
    m.remember(B, "Bob")
    return m


def available(m, who=A):
    return {key for key, c in m.wearables().items() if m.allowed(who, c, lambda _: False)}


def png(m, n=0):
    return (m.root / "capes" / (PACKS["kingdom"].ids[n]+".png")).read_bytes()


def test_starter_set_and_old_selection(tmp_path: Path):
    install_defaults(tmp_path)
    m = CatalogueManager(tmp_path)
    install_restricted_profile(m)
    prefs = Preferences(tmp_path/"players.json")
    saved = PACKS["winter"].ids[0]
    prefs.set(A, saved)
    before = (tmp_path/"players.json").read_bytes()
    m = CatalogueManager(tmp_path, enable_progression=True)
    starter = set(PACKS["kingdom"].ids)
    assert len(starter) == 5 and len(BY_CAPE) == 300
    assert available(m) == starter | {saved} and available(m, B) == starter
    assert (tmp_path/"players.json").read_bytes() == before
    m.act("deny", {"player": A, "cape": saved})
    assert saved not in available(m)
    m.act("grant", {"player": B, "cape": saved})
    assert saved in available(m, B)
    m.act("group_remove", {"player": B, "group": BASE_GROUP})
    assert available(m, B) == {saved}
    atomic_json(tmp_path/"progression.json", progression.SETTINGS | {"enabled": False})
    m.reload()
    assert len(available(m)) == 299


def test_milestones_idle_time_and_community_progress(manager):
    p = manager.progress
    p.configure(progression.SETTINGS | {"idle_seconds": 10})
    t = [0]
    p.clock = lambda: t[0]

    def sample(n, x=0):
        t[0] = n
        p.sample(A, (0, x, 0, 64), True)

    sample(0)
    sample(1)
    sample(2, 100)
    assert p.status(A)["seconds"] == 0
    for n in range(3, 30):
        sample(n, 101)
    assert p.status(A)["seconds"] == 11
    sample(9000, 102)
    assert p.status(A)["seconds"] == 11
    p.forget(A)
    sample(9010, 100)
    assert p.status(A)["seconds"] == 11
    for hours, total, count in ((25, 15, 2), (50, 25, 2), (100, 35, 3), (250, 45, 5)):
        p.users[A]["seconds"] = hours * 3600 - 1
        t[0] += 1
        sample(t[0], 100+t[0]%2)
        assert len(available(manager)) == total
        assert p.count(A) == count
    for _ in range(2):
        manager.act("progress_award", {"track": "contest", "player": "Alice"})
    assert p.count(A) == 6 and p.count(B) == 1
    for event, n in (("break:deepslate_iron_ore", 16), ("place:furnace", 1), ("place:stone_bricks", 64)):
        for _ in range(n):
            p.action(A, event)
    assert set(PACKS["exiled"].ids) <= available(manager)
    p.flush(force=True)
    again = CatalogueManager(manager.root)
    assert again.progress.count(A) == 6
    assert available(again) == available(manager)


def test_winter_objectives_and_calendar(manager):
    p = manager.progress
    assert "christmas" in p.active(datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert "winter" not in p.active(datetime(2026, 8, 1, tzinfo=timezone.utc))
    p.configure(progression.SETTINGS | {"seasons": ["winter"], "holidays": []})
    t = [0]
    p.clock = lambda: t[0]
    p.sample(A, (0, 0, 0, 64), True, True)
    p.action(A, "place:campfire")
    for _ in range(16):
        p.action(A, "break:spruce_log")
    assert len(available(manager)) == 5
    for i in range(1, 21):
        t[0] = i
        p.sample(A, (0, i*5, 0, 64), True, True)
    assert len(available(manager)) == 15
    p.configure(progression.SETTINGS | {"seasons": [], "holidays": []})
    p.action(B, "place:campfire")
    assert "winter" not in p.status(B)["scores"]
    assert set(PACKS["winter"].ids) <= available(manager)
    manager.act("progress_award", {"player": A, "track": "christmas"})
    assert len(available(manager)) == 25
    one, two, three = PACKS["christmas"].ids[:3]
    manager.act("deny", {"cape": one, "player": A})
    manager.act("cape_update", {"id": two, "changes": {"groups": []}})
    manager.act("cape_update", {"id": three, "changes": {"enabled": False}})
    assert len(available(manager)) == 22
    for key in [one, two, three]:
        assert not manager.can_preview(A, manager.capes[key])


def test_slot_approval_survives_purge_and_redesign_is_atomic(manager, monkeypatch):
    now = [1900000000]
    monkeypatch.setattr(designs.time, "time", lambda: now[0])
    with pytest.raises(ValueError):
        manager.ticket(A, 2)
    link = manager.link_creator(manager.ticket(A))
    session = link["session"]
    with pytest.raises(ValueError):
        manager.submit_linked(session, 2, {"name": "Over limit"}, png(manager))
    sid = manager.submit_linked(session, 1, {"name": "First"}, png(manager))
    with pytest.raises(PermissionError):
        manager.submit_linked(session, 1, {"name": "Again"}, png(manager))
    with pytest.raises(ValueError, match="awaiting review"):
        manager.submit_player(manager.ticket(A), {"name": "Second"}, png(manager))
    with pytest.raises(ValueError, match="owner"):
        manager.act("approve", {"submission": sid, "access": "public"})
    key = manager.act("approve", {"submission": sid})["id"]
    assert key in available(manager) and key not in available(manager, B)
    assert manager.notices(A)[0][0] == sid
    assert manager.notices(B) == []
    manager.acknowledge(A, [sid])
    assert manager.notices(A) == []
    assert key not in manager.live_capes()
    assert not manager.allowed(B, manager.wearables()[key], lambda _: True, operator_base=True)
    assert key not in json.dumps(manager.snapshot())
    manager.act("purge_reviewed", {"confirm": True})
    manager = CatalogueManager(manager.root)
    old = manager.wearables()[key]
    assert key in available(manager)
    now[0] += progression.REDESIGN - 1
    with pytest.raises(ValueError, match="30 days"):
        manager.submit_player(manager.ticket(A), {"name": "Too soon"}, png(manager, 1))
    now[0] += 1
    sid = manager.submit_player(manager.ticket(A), {"name": "Rework"}, png(manager, 1))
    assert manager.wearables()[key] == old
    manager.act("reject", {"submission": sid, "note": "Try teal"})
    assert manager.wearables()[key] == old
    link = manager.link_creator(manager.ticket(A))
    assert link["slots"][0]["note"] == "Try teal"
    sid = manager.submit_linked(link["session"], 1, {"name": "New"}, png(manager, 2))
    assert manager.act("approve", {"submission": sid})["id"] == key
    assert old.pixels.digest != manager.wearables()[key].pixels.digest
    manager.act("deny", {"cape": key, "player": A})
    assert key not in available(manager)


def test_single_use_link_race_and_new_code_invalidates_session(manager):
    code = manager.ticket(A)

    def take(_):
        try:
            return manager.link_creator(code)["session"]
        except PermissionError:
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        sessions = [k for k in pool.map(take, range(3)) if k]
    assert len(sessions) == 1
    manager.ticket(A)
    with pytest.raises(PermissionError):
        manager.submit_linked(sessions[0], 1, {"name": "Stale"}, png(manager))


def test_live_creator_api(manager):
    install_backend_files(manager.root)
    server = Backend(manager.root, manager, config=DEFAULT_BACKEND | {"port": 0})
    url = "http://127.0.0.1:" + str(server.port)

    def post(path, auth, data):
        request = Request(url + "/api/creator/" + path, json.dumps(data).encode(),
                          headers={"Authorization": auth, "Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            return json.load(response)["result"]

    try:
        for path in ("/creator", "/advanced", "/creator.js", "/creator.css", "/icons.js", "/scene.js"):
            with urlopen(url + path, timeout=5) as response:
                assert response.status == 200
        auth = "Submission " + manager.ticket(A)
        result = post("link", auth, {})
        assert "identity" not in result
        with pytest.raises(HTTPError) as reuse:
            post("link", auth, {})
        assert reuse.value.code == 403
        form = {"metadata": {"name": "Test"}, "slot": 1, "rights": True,
                "png_base64": base64.b64encode(png(manager)).decode()}
        session = "Creator " + result["session"]
        for bad in ({"rights": False}, {"identity": B}, {"slot": True}, {"slot": None}):
            with pytest.raises(HTTPError) as failed:
                post("submit", session, form | bad)
            assert failed.value.code == 400
        submitted = post("submit", session, form)
        assert submitted["status"] == "pending"
        assert manager.state["submissions"][submitted["submission"]]["identity"] == A
        with pytest.raises(HTTPError):
            post("submit", session, form)
    finally:
        server.stop()
