"""Pruebas unitarias para ArsenyxClient, créditos de autor, variantes y encaje de capacidad."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from relicscanner.builds.catalog import BuildsCatalog
from relicscanner.builds.client import ArsenyxClient, assess_capacity_fit, resolve_author_credit
from tests.test_builds_catalog import _fake_fetcher


class _FakeResp:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> Any:
        return self._payload


class _FakeSession:
    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.headers: dict[str, str] = {}
        self.calls: list[str] = []

    def get(self, url: str, timeout: float = 12.0) -> _FakeResp:
        self.calls.append(url)
        for suffix, payload in self.routes.items():
            if suffix in url:
                return _FakeResp(payload)
        raise AssertionError(f"Ruta no mockeada: {url}")


def test_capacity_fit_and_author_credits() -> None:
    assert assess_capacity_fit(0, 60).status == "ok"
    assert assess_capacity_fit(2, 60).status == "mid"
    assert assess_capacity_fit(5, 60).status == "warn"
    assert assess_capacity_fit(5, 80).status == "ok"
    assert assess_capacity_fit(0, 30).status == "ok"
    assert assess_capacity_fit(1, 30).status == "warn"

    assert resolve_author_credit({"user": {"displayUsername": "M8RA", "name": "Walleen"}}) == ("M8RA", False)
    assert resolve_author_credit(
        {"hideAuthor": True, "user": {"displayUsername": "Secret"}, "organization": {"name": "Clan Tenno"}}
    ) == ("Clan Tenno", True)


def test_arsenyx_client_list_detail_variants_and_cache(tmp_path: Path) -> None:
    cat = BuildsCatalog(cache_dir=tmp_path, fetcher=_fake_fetcher)
    cat.ensure_loaded()

    item_uniq = "/Lotus/Weapons/Infested/InfestedLich/LongGuns/1999InfShotgun/1999InfShotgunWeapon"
    routes = {
        "/builds?item=": {
            "builds": [
                {
                    "slug": "lowVotes",
                    "name": "Build B",
                    "likeCount": 1,
                    "viewCount": 50,
                    "formaCount": 2,
                    "item": {"uniqueName": item_uniq, "name": "Coda Bassocyst", "category": "primary"},
                    "user": {"displayUsername": "Alpha"},
                },
                {
                    "slug": "8dkDQt2CKy",
                    "name": "Max Bassocyst",
                    "likeCount": 4,
                    "viewCount": 435,
                    "formaCount": 5,
                    "item": {"uniqueName": item_uniq, "name": "Coda Bassocyst", "category": "primary"},
                    "user": {"displayUsername": "M8RA"},
                },
            ]
        },
        "/builds/8dkDQt2CKy": {
            "slug": "8dkDQt2CKy",
            "name": "Max Bassocyst",
            "likeCount": 4,
            "viewCount": 435,
                    "formaCount": 5,
            "item": {"uniqueName": item_uniq, "name": "Coda Bassocyst", "category": "primary"},
            "user": {"displayUsername": "M8RA"},
            "buildData": {
                "hasReactor": True,
                "lichBonusElement": "Magnetic",
                "slots": {},
                "arcanes": [],
                "variants": [
                    {
                        "id": "v0",
                        "label": "Corrosive + Heat",
                        "slots": {
                            "exilus": {
                                "rank": 5,
                                "mod": {
                                    "uniqueName": "/Lotus/Upgrades/Mods/Sets/Vigilante/PrimaryVigilanteSuppliesMod",
                                    "name": "Vigilante Supplies",
                                    "baseDrain": 4,
                                    "fusionLimit": 5,
                                    "polarity": "naramon",
                                    "isExilus": True,
                                },
                            }
                        },
                        "arcanes": [
                            {
                                "rank": 5,
                                "arcane": {
                                    "uniqueName": "/Lotus/Upgrades/CosmeticEnhancers/Offensive/PrimaryDamageOnNoMelee",
                                    "name": "Primary Deadhead",
                                    "rarity": "Rare",
                                    "slotType": "Primary",
                                },
                            }
                        ],
                    },
                    {"id": "v1", "label": "Viral + Electricity", "slots": {}, "arcanes": []},
                ],
            },
        },
    }

    sess = _FakeSession(routes)
    client = ArsenyxClient(cache_dir=tmp_path, catalog=cat, session=sess)  # type: ignore[arg-type]

    top = client.list_builds(item_uniq)
    assert [b.slug for b in top] == ["8dkDQt2CKy", "lowVotes"]
    assert top[0].author == "M8RA"

    det = client.get_build("8dkDQt2CKy")
    assert det.lich_bonus_element == "Magnetic"
    assert [v.label for v in det.variants] == ["Corrosive + Heat", "Viral + Electricity"]
    ex = det.variants[0].slots["exilus"]
    assert ex.display_name("es") == "Suministro del vigilante"
    assert ex.drain_at_rank == 9
    assert det.variants[0].arcanes[0].display_name("es") == "Crueldad primaria"

    # Llamada repetida debe usar caché local sin hacer nuevas peticiones HTTP.
    prev_calls = len(sess.calls)
    _ = client.list_builds(item_uniq)
    _ = client.get_build("8dkDQt2CKy")
    assert len(sess.calls) == prev_calls
