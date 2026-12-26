"""School grants, an exam, places given out, and what may be read about minors."""

from datetime import date

import pytest

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import Dossier, lire_demarche
from modules.demarches.droit import examiner
from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import Mandat, Mandats, lire_droits
from modules.echanges.echanges import Echanges, Institution, JournalAcces
from modules.echanges.regles import lire_echanges
from modules.ecole.affectation import Voeu, affecter, lire_affectation
from modules.ecole.examen import lire_examen, noter
from modules.ecole.exemple import EPREUVES, REGLES, obtenir
from modules.registres.registres import Registres
from modules.registres.regles import lire_regles_registres
from modules.reglement import Irregularite

JOUR = date(2026, 10, 1)


@pytest.mark.parametrize(
    "niveau, enfants, plafond, au_plus, au_dessus",
    [
        ("college", 1, 18488, 120, 0),
        ("college", 5, 6781, 525, 336),
        ("college", 8, 26138, 336, 120),
        ("college", 11, 48352, 120, 0),  # the table stops at 8
        ("lycee", 1, 2902, 1071, 957),
        ("lycee", 6, 29632, 732, 621),
        ("lycee", 8, 50855, 504, 0),
    ],
)
def test_the_official_table_comes_back_to_the_euro(niveau, enfants, plafond, au_plus, au_dessus):
    droit = lire_demarche(DEMARCHES / f"fr-bourse-{niveau}.toml").droit
    assert examiner(droit, {"revenu": plafond, "enfants": enfants}, JOUR).montant == au_plus
    assert examiner(droit, {"revenu": plafond + 1, "enfants": enfants}, JOUR).montant == au_dessus


def test_three_equal_parts_then_a_deduction():
    b = obtenir("lycee")
    assert b.accorde == 843 and [d.year for d in b.jours] == [2026, 2027, 2027]
    b.payer(date(2027, 1, 5))
    assert b.payer(date(2027, 1, 6)) == []
    with pytest.raises(Irregularite, match="15 jours"):
        b.retenir(date(2027, 2, 1), 15, "Absences", "Proviseur")
    assert b.retenir(date(2027, 2, 1), 27, "Absences", "Proviseur") == 84.3
    b.payer(date(2027, 7, 1))
    assert [m for *_, m in b.verses] == [281, 281, 196.7]
    assert {(m.programme, m.operation) for m in b.mouvements()} == {("230", "D62")}


def test_what_is_paid_is_never_asked_back():
    b = obtenir()
    b.payer(date(2027, 4, 1))
    assert b.retenir(date(2027, 5, 1), 270, "Absences", "Principal") == 112
    assert b.payer(date(2027, 7, 1)) == [(date(2027, 7, 1), 3, 0.0)]


# --- Exam

BREVET = lire_examen(REGLES / "fr-brevet.toml")


def test_year_and_papers():
    assert noter(BREVET, dict.fromkeys(EPREUVES, 10)).admis
    r = noter(BREVET, dict.fromkeys(EPREUVES, 8), {"a": 13, "b": 13})
    assert r.moyenne == 10 and r.admis and r.mention == ""
    assert not noter(BREVET, dict.fromkeys(EPREUVES, 8), {"a": 13, "b": 12.99}).admis
    assert noter(BREVET, dict.fromkeys(EPREUVES, 18)).mention.endswith("jury")
    assert float(noter(BREVET, EPREUVES).moyenne) == pytest.approx((2 * (12 + 9.5 + 11 + 16) + 1.5 * 13 + 0.5 * 15) / 10)


@pytest.mark.parametrize("epreuves", [{"francais": 12}, EPREUVES | {"oral": 21}, EPREUVES | {"latin": 12}])
def test_a_missing_or_impossible_mark_stops(epreuves):
    with pytest.raises(Irregularite):
        noter(BREVET, epreuves)


# --- Places

AFFECTATION = lire_affectation(REGLES / "exemple-affectation.toml")


def _points(v):
    return sum({c.code: c.points for c in AFFECTATION.criteres}[x] for x in v.criteres)


def test_nobody_loses_a_place_to_someone_with_fewer_points():
    codes = [c.code for c in AFFECTATION.criteres]
    voeux = {
        f"e{n}": [
            Voeu(f"L{(n * (k + 1) + k) % 4}", tuple(c for i, c in enumerate(codes) if (n + k) >> i & 1))
            for k in range(3)
            if (n * (k + 1) + k) % 4 not in {(n * (q + 1) + q) % 4 for q in range(k)}
        ]
        for n in range(30)
    }
    places = {f"L{x}": 5 for x in range(4)}
    a = affecter(AFFECTATION, voeux, places, "1789")
    pris = {s: [e for e, x in a.obtenu.items() if x == s] for s in places}
    assert all(len(x) <= 5 for x in pris.values())
    for eleve, liste in voeux.items():
        for v in liste:
            if v.ecole == a.obtenu[eleve]:
                break
            assert len(pris[v.ecole]) == 5
            autres = [_points(w) for e in pris[v.ecole] for w in voeux[e] if w.ecole == v.ecole]
            assert min(autres) >= _points(v)
    assert affecter(AFFECTATION, dict(reversed(voeux.items())), places, "1789").obtenu == a.obtenu  # order says nothing


def test_a_risky_first_wish_costs_nothing():
    voeux = {"a": [Voeu("X"), Voeu("Y", ("secteur",))], "b": [Voeu("Y")], "c": [Voeu("X", ("secteur",))]}
    a = affecter(AFFECTATION, voeux, {"X": 1, "Y": 1}, "7")
    assert a.obtenu == {"a": "Y", "b": None, "c": "X"}
    assert a.explications["b"] == ("Y : 0 points, le dernier admis en a 100",)
    egaux = affecter(AFFECTATION, {"a": [Voeu("X")], "b": [Voeu("X")]}, {"X": 1}, "7")
    assert "tirage au sort" in "".join(sum(egaux.explications.values(), ()))


# --- Minors


def test_the_town_hall_gets_a_yes_and_parents_see_it():
    regles = lire_echanges(RACINE / "regles" / "echanges" / "exemple-college.toml")
    droits = lire_droits(RACINE / "regles" / "droits" / "exemple-groupe.toml")
    fiches = lire_regles_registres(RACINE / "regles" / "registres" / "exemple-ecole.toml")

    def institution(code):
        mandats = Mandats(droits, [Mandat("m", "agent", "secretariat", date(2026, 1, 1))])
        return Institution(code, Registres(fiches), mandats, JournalAcces(regles))

    college, mairie = institution("college"), institution("mairie")
    lou = {"nom": "Exemple", "prenom": "Lou", "naissance": date(2014, 5, 4)}
    eleve = college.registres.inscrire(date(2026, 9, 1), "personnes", lou | {"classe": "6e B", "appeler": "06 00"}, "accueil")
    e = Echanges(regles, [college, mairie])
    dossier = Dossier(lire_demarche(DEMARCHES / "exemple-carte-de-transport.toml"), "exemple/mairie", "v1")
    dossier.deposer(JOUR, lou | {"voie": "3 rue X", "localite": "Exempleville"})
    r = e.lire(JOUR, "scolarise", "agent", dossier, annonce={"classe": "6e B"})
    assert r.oui is True and not r.valeurs
    assert len(college.journal.lectures_de(eleve, JOUR)) == 1
    with pytest.raises(Irregularite):
        e.lire(JOUR, "accident", "agent", identite=lou)
