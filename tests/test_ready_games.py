"""«تعريبات الفرق»: the list of what other teams translated (1.4.0)."""
import json

import pytest

from arrabha_library import readygames as R
from arrabha_library.common import LibraryError

SRC = [{"id": "team", "name": "فريق", "home": "https://team.example/"}]
GAMES = [{"id": "zoo", "name": "Zoo", "appid": "7", "official": "none", "from": [{"s": "team", "url": "https://team.example/zoo"}]},
         {"id": "ant", "name": "Ant", "official": "text", "from": [{"s": "team", "url": "https://team.example/ant", "by": "FS"}]},
         {"id": "off-site", "name": "X", "from": [{"s": "team", "url": "https://other.example/x"}]},
         {"id": "look-alike", "name": "X", "from": [{"s": "team", "url": "https://team.example.evil.com/x"}]},
         {"id": "script", "name": "X", "from": [{"s": "team", "url": "javascript:alert(1)"}]},
         {"id": "no-team", "name": "X", "from": [{"s": "who", "url": "https://team.example/x"}]}, {"id": "Bad Id", "name": "X", "from": []}, "x"]


@pytest.fixture
def listed(monkeypatch, tmp_path):
    R._MEM.update(t=-1e18, data=None)
    monkeypatch.setattr(R, "cache_path", lambda: tmp_path / "c.json")
    monkeypatch.setattr(R.net, "fetch_bytes", lambda *a, **k: json.dumps({"updated": "2027-01-01", "sources": SRC, "games": GAMES}).encode())
    monkeypatch.setattr(R.mygames, "scan", lambda: [{"store": "steam", "appid": "7", "name": "whatever"}])
    yield
    R._MEM.update(t=-1e18, data=None)


def test_only_addresses_on_the_teams_own_site_and_my_games_first(listed):
    v = R.view()
    assert [(g["id"], g["owned"]) for g in v["games"]] == [("zoo", True), ("ant", False)]
    assert R.address("ant", 0) == "https://team.example/ant"
    for gid, n in (("ant", 1), ("ant", -1), ("off-site", 0), ("nothing", 0)):
        with pytest.raises(LibraryError):
            R.address(gid, n)


def test_the_saved_copy_when_offline(listed, monkeypatch):
    R.load()
    R._MEM.update(t=-1e18, data=None)
    monkeypatch.setattr(R.net, "fetch_bytes", lambda *a, **k: (_ for _ in ()).throw(LibraryError("لا اتصال", "network")))
    assert len(R.load()["games"]) == 2
    R._MEM.update(t=-1e18, data=None)
    R.cache_path().unlink()
    with pytest.raises(LibraryError):
        R.load()


def test_a_picture_only_of_a_listed_game_that_has_one(listed, monkeypatch):
    asked = []
    monkeypatch.setattr(R.covers, "_cached", lambda key, urls, now: asked.append((key, urls)) or (b"x", "image/webp"))
    monkeypatch.setitem(GAMES[0], "pic", True)
    assert R.picture("zoo", "cover") and asked == [("ready--zoo--cover", ["https://fastkiwi.app/ar/games/ready/zoo/cover.webp"])]
    assert R.picture("ant", "cover") is None and R.picture("nothing", "wide") is None and R.picture("zoo", "x") is None
