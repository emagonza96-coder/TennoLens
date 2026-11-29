"""Pruebas para el catálogo bilingüe ES/EN de equipos, mods y arcanos desde PublicExport."""

from __future__ import annotations

from pathlib import Path

from relicscanner.builds.catalog import BuildsCatalog


def _fake_fetcher(filename: str) -> dict[str, object]:
    data = {
        "dict.en.json": {
            "/Lotus/Language/Suits/InkblotName": "Follie",
            "/Lotus/Language/Weapons/CodaBassocyst": "Coda Bassocyst",
            "/Lotus/Language/Weapons/Cedo": "Cedo",
            "/Lotus/Language/Weapons/CedoPrime": "Cedo Prime",
            "/Lotus/Language/Weapons/ArcaPlasmor": "Arca Plasmor",
            "/Lotus/Language/Weapons/TenetArcaPlasmor": "Tenet Arca Plasmor",
            "/Lotus/Language/Weapons/TenetAgendus": "Tenet Agendus",
            "/Lotus/Language/Weapons/AcceltraPrime": "Acceltra Prime",
            "/Lotus/Language/Mods/VigilanteSupplies": "Vigilante Supplies",
            "/Lotus/Language/Arcanes/Deadhead": "Primary Deadhead",
        },
        "dict.es.json": {
            "/Lotus/Language/Suits/InkblotName": "Follie",
            "/Lotus/Language/Weapons/CodaBassocyst": "Bassocyst Coda",
            "/Lotus/Language/Weapons/Cedo": "Cedo",
            "/Lotus/Language/Weapons/CedoPrime": "Cedo Prime",
            "/Lotus/Language/Weapons/ArcaPlasmor": "Plasmor Arca",
            "/Lotus/Language/Weapons/TenetArcaPlasmor": "Plasmor Arca Tenet",
            "/Lotus/Language/Weapons/TenetAgendus": "Agendus Tenet",
            "/Lotus/Language/Weapons/AcceltraPrime": "Acceltra Prime",
            "/Lotus/Language/Mods/VigilanteSupplies": "Suministro del vigilante",
            "/Lotus/Language/Arcanes/Deadhead": "Crueldad primaria",
        },
        "ExportWarframes.json": {
            "/Lotus/Powersuits/Inkblot/Inkblot": {
                "name": "/Lotus/Language/Suits/InkblotName",
                "productCategory": "Suits",
            },
            "/Lotus/Powersuits/Sentinel/Carrier": {
                "name": "/Lotus/Language/Suits/InkblotName",
                "productCategory": "Sentinel",
            },
        },
        "ExportWeapons.json": {
            "/Lotus/Weapons/Infested/InfestedLich/LongGuns/1999InfShotgun/1999InfShotgunWeapon": {
                "name": "/Lotus/Language/Weapons/CodaBassocyst",
                "productCategory": "LongGuns",
            },
            "/Lotus/Weapons/Tenno/LongGuns/Cedo/Cedo": {
                "name": "/Lotus/Language/Weapons/Cedo",
                "productCategory": "LongGuns",
            },
            "/Lotus/Weapons/Tenno/LongGuns/PrimeCedo/PrimeCedo": {
                "name": "/Lotus/Language/Weapons/CedoPrime",
                "productCategory": "LongGuns",
            },
            "/Lotus/Weapons/Corpus/LongGuns/ArcaPlasmor/ArcaPlasmor": {
                "name": "/Lotus/Language/Weapons/ArcaPlasmor",
                "productCategory": "LongGuns",
            },
            "/Lotus/Weapons/Corpus/BoardExec/Primary/CrpBEArcaPlasmor/CrpBEArcaPlasmor": {
                "name": "/Lotus/Language/Weapons/TenetArcaPlasmor",
                "productCategory": "LongGuns",
            },
            "/Lotus/Weapons/Corpus/Melee/ShieldAndSword/CrpHammerShield/CrpHammerShield": {
                "name": "/Lotus/Language/Weapons/TenetAgendus",
                "productCategory": "Melee",
            },
            "/Lotus/Weapons/Tenno/LongGuns/PrimeAcceltra/PrimeAcceltra": {
                "name": "/Lotus/Language/Weapons/AcceltraPrime",
                "productCategory": "LongGuns",
            },
        },
        "ExportUpgrades.json": {
            "/Lotus/Upgrades/Mods/Sets/Vigilante/PrimaryVigilanteSuppliesMod": {
                "name": "/Lotus/Language/Mods/VigilanteSupplies",
            },
        },
        "ExportArcanes.json": {
            "/Lotus/Upgrades/CosmeticEnhancers/Offensive/PrimaryDamageOnNoMelee": {
                "name": "/Lotus/Language/Arcanes/Deadhead",
            },
        },
    }
    return data[filename]  # type: ignore[return-value]


def test_bilingual_resolution_handles_reversed_es_en_weapon_names(tmp_path: Path) -> None:
    cat = BuildsCatalog(cache_dir=tmp_path, fetcher=_fake_fetcher)
    cat.ensure_loaded()
    assert cat.equipment_count == 8  # Sentinel filtrado

    m_es = cat.match_equipment("BASSOCYST CODA")
    m_en = cat.match_equipment("Coda Bassocyst")
    assert m_es.status == "accepted"
    assert m_en.status == "accepted"
    assert m_es.item is not None and m_en.item is not None
    assert m_es.item.unique_name == m_en.item.unique_name
    assert m_es.item.category == "primary"

    # Palabras sueltas de variante nunca deben falsopositivar en Acceltra Prime / Tenet Agendus.
    assert cat.match_equipment("PRIME").status == "unrecognized"
    assert cat.match_equipment("TENET").status == "unrecognized"

    # Lectura OCR imperfecta de Plasmor Arca Tenet debe preferir Tenet sobre Agendus o base.
    m_plasmor = cat.match_equipment("PLRSMOR TENET")
    assert m_plasmor.status == "accepted"
    assert m_plasmor.item is not None
    assert m_plasmor.item.name_en == "Tenet Arca Plasmor"

    # Variantes de arma agrupadas en orden base -> Prime / Tenet.
    cedo_prime = cat.match_equipment("CEDO PRIME").item
    assert [v.name_en for v in cat.get_equipment_variants(cedo_prime)] == ["Cedo", "Cedo Prime"]
    plasmor_tenet = cat.match_equipment("Tenet Arca Plasmor").item
    assert [v.name_en for v in cat.get_equipment_variants(plasmor_tenet)] == [
        "Arca Plasmor",
        "Tenet Arca Plasmor",
    ]
    assert cat.get_equipment_variants(cat.match_equipment("Tenet Agendus").item) == []

    m_wf = cat.match_equipment("FOLLIE")
    assert m_wf.status == "accepted"
    assert m_wf.item is not None
    assert m_wf.item.unique_name == "/Lotus/Powersuits/Inkblot/Inkblot"
    assert m_wf.item.category == "warframes"

    # Ítem con nombre idéntico ES/EN también debe encontrarse filtrando por language='es'.
    m_wf_es = cat.match_equipment("FOLLIE", language="es")
    assert m_wf_es.status == "accepted"
    assert m_wf_es.item is not None and m_wf_es.item.name_es == "Follie"


def test_translate_mod_and_arcane_and_disk_cache(tmp_path: Path) -> None:
    calls = {"count": 0}

    def counting_fetcher(filename: str) -> dict[str, object]:
        calls["count"] += 1
        return _fake_fetcher(filename)

    cat1 = BuildsCatalog(cache_dir=tmp_path, fetcher=counting_fetcher)
    cat1.ensure_loaded()
    assert calls["count"] == 6
    assert (
        cat1.translate_mod(
            "/Lotus/Upgrades/Mods/Sets/Vigilante/PrimaryVigilanteSuppliesMod",
            "Vigilante Supplies",
            language="es",
        )
        == "Suministro del vigilante"
    )
    assert (
        cat1.translate_arcane(
            "/Lotus/Upgrades/CosmeticEnhancers/Offensive/PrimaryDamageOnNoMelee",
            "Primary Deadhead",
            language="es",
        )
        == "Crueldad primaria"
    )

    # Segunda instancia debe hidratarse desde caché en disco sin red.
    cat2 = BuildsCatalog(cache_dir=tmp_path, fetcher=counting_fetcher)
    cat2.ensure_loaded()
    assert calls["count"] == 6
    assert len(cat2.suggest_equipment("basso")) == 1
