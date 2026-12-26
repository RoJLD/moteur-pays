import json
from datetime import date

import pytest

from modules.deliberation.actes import Acte, Registre, ReglesActes, lire_registre, lire_regles_actes
from modules.deliberation.textes import Texte
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Calendrier, Delai, Irregularite

FICHIERS = sorted((RACINE / "regles" / "actes").glob("*.toml"))
COMMUNE = lire_regles_actes(RACINE / "regles" / "actes" / "fr-commune.toml")
VILLE = "fr/commune_exemple"
J = date(2027, 1, 11)


def acte(objet="Tarifs", **options):
    champs = {"institution": VILLE, "organe": "Conseil municipal", "type": "deliberation", "decide_le": J}
    champs |= {"signataire": "A. Martin", "qualite": "maire", "texte": Texte(objet, {"1": ("Texte.",)})}
    return Acte(objet=objet, **champs | options)


def registre(*actes, **options):
    r = Registre(COMMUNE, VILLE, **options)
    for a in actes:
        r.enregistrer(a, J)
    return r


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    assert lire_regles_actes(chemin).types


@pytest.mark.parametrize(
    ("delai", "fin"),
    [
        # The four examples of a published method, for an act notified on 10 March
        (Delai(jours=7, franc=True), date(2025, 3, 18)),
        (Delai(mois=2, franc=True), date(2025, 5, 11)),
        (Delai(jours=7), date(2025, 3, 17)),
        (Delai(mois=2), date(2025, 5, 10)),
        (Delai(mois=2, franc=True, report=True), date(2025, 5, 12)),  # 11 May 2025 is a Sunday
    ],
)
def test_time_limits(delai, fin):
    assert delai.fin(date(2025, 3, 10)) == fin


def test_time_limits_at_the_end_of_a_month_and_on_holidays():
    assert Delai(mois=2).fin(date(2026, 12, 31)) == date(2027, 2, 28)
    noel = Calendrier(frozenset({date(2026, 12, 25)}))
    assert Delai(jours=1, report=True).fin(date(2026, 12, 24), noel) == date(2026, 12, 28)
    assert Delai(jours=1, report=True).fin(date(2026, 12, 24), Calendrier(repos=frozenset())) == date(2026, 12, 25)


def test_numbers_follow_by_type_and_year():
    r = registre(acte(), acte(type="arrete"), acte())
    r.enregistrer(acte(decide_le=date(2028, 1, 3)), date(2028, 1, 3))
    assert list(r.actes()) == ["DEL-2027-001", "ARR-2027-001", "DEL-2027-002", "DEL-2028-001"]


def test_an_act_binds_once_every_formality_is_done():
    r = registre(acte())
    n = "DEL-2027-001"
    r.accomplir(n, "publication", date(2027, 1, 13))
    assert r.en_vigueur(date(2027, 2, 1)) == [] and r.recours_jusquau(n) is None
    r.accomplir(n, "transmission", date(2027, 1, 15))
    assert r.en_vigueur(date(2027, 1, 14)) == [] and r.en_vigueur(date(2027, 1, 15)) == [n]
    assert r.recours_jusquau(n) == date(2027, 3, 16)
    with pytest.raises(Irregularite, match="déjà faite"):
        r.accomplir(n, "publication", date(2027, 1, 16))


def publier(r, numero, jour):
    for f in COMMUNE.formalites:
        r.accomplir(numero, f, jour)


def test_repeal_deferred_start_and_cancellation():
    r = registre(acte("Tarifs 2027"))
    publier(r, "DEL-2027-001", date(2027, 1, 12))
    r.enregistrer(acte("Tarifs 2028", abroge=("DEL-2027-001",), effet_differe=date(2028, 1, 1)), date(2027, 1, 12))
    publier(r, "DEL-2027-002", date(2027, 1, 13))
    assert r.en_vigueur(date(2027, 12, 31)) == ["DEL-2027-001"]
    assert r.en_vigueur(date(2028, 1, 1)) == ["DEL-2027-002"]
    r.annuler("DEL-2027-002", date(2027, 6, 1), "Tribunal administratif, 1er juin 2027")
    assert r.en_vigueur(date(2028, 1, 1)) == ["DEL-2027-001"]  # the act it ended is back


def test_any_change_shows(tmp_path):
    r = registre(acte("A"), acte("B"), acte("C"))
    chemin = tmp_path / "registre.jsonl"
    r.ecrire(chemin)
    assert lire_registre(chemin, COMMUNE, VILLE).tete == r.tete
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    for i in range(3):
        faux = [json.loads(x) for x in lignes]
        faux[i]["contenu"]["signataire"] = "Quelqu'un d'autre"
        assert Registre(COMMUNE, VILLE, entrees=faux).verifier()
        assert Registre(COMMUNE, VILLE, entrees=[json.loads(x) for j, x in enumerate(lignes) if j != i]).verifier(r.tete)
    coupe = Registre(COMMUNE, VILLE, entrees=r.entrees[:2])
    assert coupe.verifier() == [] and coupe.verifier(r.tete)  # only the published fingerprint gives it away
    assert r.verifier(coupe.tete) == []  # an older fingerprint still vouches for the past
    chemin.write_text("\n".join(lignes[1:]), encoding="utf-8")
    with pytest.raises(Irregularite, match="altéré"):
        lire_registre(chemin, COMMUNE, VILLE)


def test_powers_are_checked_on_the_day_of_the_decision():
    def competent(code, competence, jour):
        assert code == "commune_exemple"  # without the country
        return competence == "ecoles" and jour >= date(2027, 1, 1)

    r = registre(acte(competence="ecoles"), competent=competent)
    with pytest.raises(Irregularite, match="n'a pas la compétence"):
        r.enregistrer(acte(competence="ecoles", decide_le=date(2026, 12, 31)), J)
    with pytest.raises(Irregularite, match="defense"):
        r.enregistrer(acte(competence="defense"), J)


@pytest.mark.parametrize(
    ("faute", "raison"),
    [
        ({"institution": "fr/autre"}, "Ce registre"),
        ({"type": "loi"}, "Type d'acte"),
        ({"decide_le": date(2027, 1, 12)}, "avant d'être décidé"),
        ({"signataire": " "}, "signataire"),
        ({"abroge": ("DEL-2020-001",)}, "introuvables"),
    ],
)
def test_an_irregular_act_is_refused(faute, raison):
    r = registre()
    with pytest.raises(Irregularite, match=raison):
        r.enregistrer(acte(**faute), J)
    assert r.entrees == []


def test_entries_cannot_be_backdated():
    r = registre(acte())
    with pytest.raises(Irregularite, match="avant la précédente"):
        r.enregistrer(acte(decide_le=date(2027, 1, 4)), date(2027, 1, 4))


def test_rules_without_publication_are_refused():
    with pytest.raises(ValueError, match="publication"):
        ReglesActes("x", "y", {"a": "A"}, ("transmission",))
