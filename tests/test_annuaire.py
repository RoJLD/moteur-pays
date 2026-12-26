from datetime import date

from packs.format import ICI, lire_pack
from packs.fr import annuaire


def test_the_directory_file_comes_from_its_extract():
    assert (annuaire.DOSSIER.racine / "administrations.toml").read_text(encoding="utf-8") == annuaire.administrations()


def test_every_directorate_leads_back_to_the_state():
    i = lire_pack(ICI / "fr").institutions
    services = [c for c, a in i.acteurs.items() if a.nature == "administration"]
    assert len(services) > 100 and {i.secteur_de(c) for c in services} == {"S1311"}
    assert ("comprend", "direction_generale_du_tresor") in i.au(date(2026, 12, 1)).liens("ministere_economie")


def test_independent_authorities_are_in_no_ministry():
    i = lire_pack(ICI / "fr").institutions
    autorites = {c for c, a in i.acteurs.items() if a.nature == "autorite"}
    ministeres = {c for c, a in i.acteurs.items() if a.nature == "ministere"}
    assert len(autorites) == 24
    assert not [r for r in i.relations if {r.de, r.vers} & autorites and {r.de, r.vers} & ministeres]
