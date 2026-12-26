from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from modules.demarches.dossier import ACCORDE, REFUSE
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.urbanisme.autorisation import formalite, lire_droit, ouvrir, taxe
from modules.urbanisme.cadastre import lire_cadastre
from modules.urbanisme.commande import etudier, lancer_urbanisme, presenter
from modules.urbanisme.exemple import PIECES, derouler, rectangle
from modules.urbanisme.geometrie import aire, aire_commune, bords, distance, lire_forme
from modules.urbanisme.plan import A_VERIFIER, ENFREINT, RESPECTE, Avis, Projet, examiner, lire_plan

REGLES = RACINE / "regles" / "urbanisme"
JOUR = date(2026, 3, 2)
DROIT = lire_droit(REGLES / "fr.toml")
PLAN = lire_plan(REGLES / "exemple-plan.toml")
CAS = RACINE / "tests" / "urbanisme" / "maison.toml"


@pytest.fixture
def cadastre():
    return lire_cadastre(REGLES / "exemple-cadastre.toml")


# --- Geometry


def test_aires():
    triangle = lire_forme([[(0, 0), (10, 0), (0, 10)]], "t")
    assert aire(triangle) == pytest.approx(50)
    assert aire_commune(triangle, rectangle(0, 0, 5, 5)) == pytest.approx(25)
    assert aire_commune(triangle, rectangle(2, 2, 6, 6)) == pytest.approx(18)  # corner (2,2)-(8,2)-(2,8)
    croix = aire_commune(rectangle(0, 4, 10, 2), rectangle(4, 0, 2, 10))
    assert croix == pytest.approx(4)
    assert aire_commune(rectangle(0, 0, 1, 1), rectangle(1, 0, 1, 1)) == pytest.approx(0)


def test_un_trou_ne_compte_pas():
    cour = (*rectangle(0, 0, 10, 10), *rectangle(4, 4, 2, 2))
    assert aire(cour) == pytest.approx(96)
    assert aire_commune(cour, rectangle(4, 4, 2, 2)) == pytest.approx(0)


@pytest.mark.parametrize("points", [[(0, 0), (1, 1)], [(0, 0), (4, 4), (4, 0), (0, 3)], [(0, 0), (1, 0), (2, 0)]])
def test_un_contour_faux_est_refuse(points):
    with pytest.raises(ValueError):
        lire_forme([points], "faux")


def test_bords_coupes_ou_le_voisin_commence():
    # The neighbour covers only half of the east side; the line between the two plots of the land is not a border.
    terrain = [rectangle(0, 0, 10, 10), rectangle(0, 10, 10, 10)]
    mitoyens, libres = bords(terrain, [rectangle(10, 0, 5, 5)])
    assert mitoyens == [((10, 0), (10, 5))]
    assert not any(a[1] == b[1] == 10 for a, b in libres)
    assert distance([((0, 0), (0, 1))], libres) == 0
    assert distance([], libres) is None


# --- Cadastre


def test_diviser_puis_vendre(cadastre):
    cadastre.diviser(date(2026, 1, 5), "A1", {"A6": rectangle(0, 0, 20, 10), "A7": rectangle(0, 10, 20, 20)}, "acte")
    assert set(cadastre.au(date(2026, 1, 4))) == {"A1", "A2", "A3", "B1"}
    assert set(cadastre.au(date(2026, 1, 5))) == {"A6", "A7", "A2", "A3", "B1"}
    moitie = Fraction(1, 2)
    assert cadastre.detenteurs("A7", date(2026, 1, 5)) == {"P-001": moitie, "P-002": moitie}
    cadastre.muter(date(2026, 2, 2), "A7", {"P-009": "1"}, "vente")
    assert cadastre.detenteurs("A7", date(2026, 2, 1)) == {"P-001": moitie, "P-002": moitie}
    assert cadastre.detenteurs("A7", date(2026, 2, 2)) == {"P-009": 1}
    with pytest.raises(Irregularite, match="mêmes propriétaires"):
        cadastre.reunir(date(2026, 3, 1), ["A6", "A7"], "A8", "acte")
    cadastre.muter(date(2026, 3, 1), "A6", {"P-009": "1"}, "vente")
    cadastre.reunir(date(2026, 3, 2), ["A6", "A7"], "A8", "acte")
    assert cadastre.lire("A8").aire == pytest.approx(600)
    assert cadastre.origine("A8") == ["A6", "A7", "A1"]
    assert cadastre.chevauchements(date(2026, 3, 2)) == []


@pytest.mark.parametrize(
    ("filles", "message"),
    [
        ({"X": rectangle(0, 0, 20, 10), "Y": rectangle(0, 10, 20, 19)}, "sans parcelle"),
        ({"X": rectangle(0, 0, 20, 10), "Y": rectangle(0, 10, 20, 21)}, "sort de celle"),
        ({"X": rectangle(0, 0, 20, 12), "Y": rectangle(0, 10, 20, 20)}, "se chevauchent"),
        ({"X": rectangle(0, 0, 20, 30)}, "au moins deux"),
        ({"A3": rectangle(0, 0, 20, 10), "Y": rectangle(0, 10, 20, 20)}, "déjà servi"),
    ],
)
def test_une_division_fausse_ne_change_rien(cadastre, filles, message):
    with pytest.raises(Irregularite, match=message):
        cadastre.diviser(JOUR, "A1", filles, "acte")
    assert cadastre.lire("A1").fin is None and set(cadastre.parcelles) == {"A1", "A2", "A3", "B1"}


def test_chevauchement_signale(cadastre):
    cadastre.inscrire("C1", rectangle(140, 0, 20, 10), JOUR, "acte")
    assert [(a, b, round(m)) for a, b, m in cadastre.chevauchements(JOUR)] == [("B1", "C1", 100)]


def test_les_parts_font_un_tout(cadastre):
    with pytest.raises(Irregularite, match="un tout"):
        cadastre.muter(JOUR, "A1", {"P-1": "1/2", "P-2": "1/3"}, "vente")


# --- Plan


def projet(*contours, parcelles=("A2",), usage="habitation", **mesures) -> Projet:
    connues = {"hauteur": 6.0, "pleine_terre": 0.5, "places": 2, "logements": 1}
    return Projet("Essai", parcelles, usage, contours, mesures=connues | mesures)


def verdicts(avis: Avis) -> dict[str, str]:
    return {c.regle.split(" (")[0]: c.verdict for c in avis.constats}


def test_projet_conforme_et_mesures_lues_sur_le_dessin(cadastre):
    avis = examiner(PLAN, cadastre, projet(rectangle(25, 7, 10, 18)), JOUR)
    assert avis.conforme is True and avis.urbaine and not avis.protege
    assert avis.mesures["emprise"] == pytest.approx(0.2)
    assert avis.mesures["recul_voie"] == pytest.approx(7) and avis.mesures["recul_limites"] == pytest.approx(5)


def test_chaque_regle_enfreinte_est_dite(cadastre):
    avis = examiner(PLAN, cadastre, projet(rectangle(24, 2, 25, 20), hauteur=9.5, places=1), JOUR)
    assert {r for r, v in verdicts(avis).items() if v == ENFREINT} == {
        "Part du terrain bâtie",
        "Hauteur",
        "Distance aux voisins",
        "Distance à la rue",
        "Places de stationnement",
    }
    assert avis.conforme is False


def test_ce_que_le_projet_ne_dit_pas_reste_a_verifier(cadastre):
    avis = examiner(PLAN, cadastre, projet(rectangle(35, 10, 10, 10)), JOUR)  # reaches the flood area
    assert verdicts(avis)["Hauteur du premier plancher au-dessus du sol"] == A_VERIFIER
    assert avis.conforme is None


def test_la_regle_suit_la_date(cadastre):
    p = projet(rectangle(24, 6, 15, 20))  # 300 of 900 square metres
    assert verdicts(examiner(PLAN, cadastre, p, date(2026, 6, 30)))["Part du terrain bâtie"] == RESPECTE
    assert verdicts(examiner(PLAN, cadastre, p, date(2026, 7, 1)))["Part du terrain bâtie"] == ENFREINT


def test_usage_interdit_et_deux_zones(cadastre):
    avis = examiner(PLAN, cadastre, projet(rectangle(45, 10, 10, 10), parcelles=("A2", "B1")), JOUR)
    assert [z.code for z in avis.zones] == ["UA", "A"]
    assert not avis.urbaine and verdicts(avis)["Usage"] == ENFREINT
    assert avis.mesures["recul_limites"] == pytest.approx(10)  # the line between A2 and B1 is inside the land


def test_batir_chez_le_voisin_est_refuse(cadastre):
    with pytest.raises(Irregularite, match="sort de son terrain, de 20 m²"):
        examiner(PLAN, cadastre, projet(rectangle(18, 5, 10, 10)), JOUR)
    with pytest.raises(Irregularite, match="Usage inconnu"):
        examiner(PLAN, cadastre, projet(usage="casino"), JOUR)
    with pytest.raises(Irregularite, match="à ne pas donner : emprise"):
        examiner(PLAN, cadastre, projet(emprise=0.1), JOUR)


# --- Permission

NEUTRE = Avis(JOUR, 1000.0, {}, (), (), ())
URBAIN = replace(NEUTRE, zones=(PLAN.zones[0],))
PROTEGE = replace(NEUTRE, servitudes=(PLAN.servitudes[0],))


def niveau(avis: Avis = NEUTRE, hauteur: float = 3.0, emprise: float = 0.0, **travaux) -> int:
    contours = (rectangle(0.1, 0.1, emprise / 4, 4),) if emprise else ()
    return formalite(DROIT, Projet("Essai", ("A1",), "habitation", contours, 0, {"hauteur": hauteur}, travaux), avis).niveau


def test_seuils_d_une_construction_nouvelle():
    assert [niveau(surface_creee=s) for s in (5, 5.1, 20, 20.1)] == [0, 1, 1, 2]
    assert [niveau(surface_creee=s, hauteur=13) for s in (5, 5.1)] == [1, 2]
    assert niveau(emprise=20) == 1  # exactly 20 square metres, though the drawing gives a hair more or less
    assert niveau(PROTEGE, surface_creee=3) == 1


def test_seuils_d_une_extension():
    assert [niveau(surface_creee=s, existant=True) for s in (5, 20, 21)] == [0, 1, 2]
    assert [niveau(URBAIN, surface_creee=s, existant=True, surface_existante=100) for s in (40, 41)] == [1, 2]
    assert niveau(URBAIN, surface_creee=30, existant=True, surface_existante=121) == 2  # over 150 square metres in all
    assert niveau(URBAIN, surface_creee=20, existant=True, surface_existante=200) == 1


def test_piscine_et_changement_de_destination():
    assert [niveau(bassin=b) for b in (10, 11, 100, 101)] == [0, 1, 1, 2]
    assert niveau(bassin=32, emprise=32) == 1  # drawn on the plan, it is not counted as a building
    assert niveau(bassin=30, hauteur_abri=2) == 2
    assert niveau(changement_destination=True) == 1
    assert niveau(changement_destination=True, structure_modifiee=True) == 2


def test_delais_et_architecte():
    def f(avis=NEUTRE, **travaux):
        return formalite(DROIT, Projet("Essai", ("A1",), "habitation", travaux=travaux), avis)

    assert f(surface_creee=10).demarche.delai.mois == 1
    assert f(surface_creee=100, maison=True).demarche.delai.mois == 2
    assert f(surface_creee=100).demarche.delai.mois == 3
    assert f(PROTEGE, surface_creee=100).demarche.delai.mois == 4
    assert not f(surface_creee=150, maison=True).architecte and f(surface_creee=151, maison=True).architecte
    assert f(surface_creee=30, personne_morale=True).architecte
    with pytest.raises(Irregularite, match="Aucune règle connue"):
        f(replace(NEUTRE, jour=date(2011, 1, 1)), surface_creee=100)


# --- Request


def test_le_silence_accepte_sauf_ou_il_refuse():
    p = Projet("Essai", ("A1",), "habitation", travaux={"surface_creee": 100, "maison": True})
    strict = replace(NEUTRE, servitudes=(replace(PLAN.servitudes[0], silence_refus=True),))
    for avis, mois, attendu in ((NEUTRE, 5, ACCORDE), (strict, 6, REFUSE)):
        i = ouvrir(DROIT, formalite(DROIT, p, avis), "exemple/village", "P-001", JOUR)
        i.dossier.deposer(JOUR, {}, PIECES)
        assert i.dossier.etat(date(2026, mois, 2)).statut == "instruction"
        assert i.dossier.etat(date(2026, mois, 3)).statut == attendu


def test_pieces_reclamees_trop_tard_ou_jamais_envoyees():
    p = Projet("Essai", ("A1",), "habitation", travaux={"surface_creee": 100, "maison": True})
    i = ouvrir(DROIT, formalite(DROIT, p, NEUTRE), "exemple/village", "P-001", JOUR)
    with pytest.raises(Irregularite, match="pas encore déposé"):
        i.reclamer(JOUR, "coupe")
    i.dossier.deposer(JOUR, {}, [x for x in PIECES if x != "coupe"])
    with pytest.raises(Irregularite, match="est passé"):
        i.reclamer(date(2026, 4, 3), "coupe")
    assert i.reclamer(date(2026, 4, 2), "coupe") == date(2026, 7, 2)
    assert not i.abandonne(date(2026, 7, 2)) and i.abandonne(date(2026, 7, 3))
    i.dossier.fournir(date(2026, 7, 2), "coupe")
    assert not i.abandonne(date(2026, 7, 3))


def test_l_accord_d_un_tiers_est_une_etape(cadastre):
    p = projet(rectangle(4, 8, 10, 10), parcelles=("A1",))
    f = formalite(DROIT, replace(p, travaux={"surface_creee": 90, "maison": True}), examiner(PLAN, cadastre, p, JOUR))
    i = ouvrir(DROIT, f, "exemple/village", "P-001", JOUR)
    i.dossier.deposer(JOUR, {}, PIECES)
    with pytest.raises(Irregularite, match="architecte des monuments"):
        i.dossier.decider(JOUR, "accord", "", "Maire")


# --- Tax


def test_exemples_de_l_administration():
    """Two worked examples of the tax administration's own handbook, for 2025."""
    immeuble = {"surface_taxable": 3200, "logements_principaux": 30, "surface_principale": 2600}
    t = taxe(DROIT, immeuble | {"taux_commune": 0.05, "taux_departement": 0}, date(2025, 6, 1))
    assert t.parts["communes"] == 88_350
    places = {"places_exterieures": 250, "valeur_place_votee": 3500, "ile_de_france": True}
    t = taxe(DROIT, places | {"taux_commune": 0.05, "taux_departement": 0.02, "taux_region": 0.01}, date(2025, 6, 1))
    assert t.parts == {"communes": 43_750, "departements": 17_500, "regions": 8_750} and t.total == 70_000


def test_seuils_de_la_taxe():
    taux = {"taux_commune": 0.05, "taux_departement": 0.02}
    assert taxe(DROIT, taux | {"surface_taxable": 5, "bassin_taxable": 10}, JOUR).versements == 0
    assert taxe(DROIT, taux | {"surface_taxable": 20}, JOUR).versements == 1
    assert taxe(DROIT, taux | {"surface_taxable": 100}, JOUR).versements == 2
    for jour in (date(2024, 12, 31), date(2027, 1, 1)):
        with pytest.raises(Irregularite, match="Aucun barème connu"):
            taxe(DROIT, taux | {"surface_taxable": 20}, jour)


# --- From one end to the other


def test_de_la_parcelle_a_la_taxe():
    r = derouler()
    assert r["refuse"].conforme is False and r["avis"].conforme is True
    assert r["complet"].limite == date(2026, 6, 10) and r["decision"].statut == ACCORDE
    # (110 - 100 / 2) x 892 = 53,520 euros, at 5 % and 2 %
    assert r["taxe"].parts["communes"] == 2676 and r["taxe"].parts["departements"] == 1070
    assert [(e.annee, e.de, e.vers, e.operation) for e in r["flux"]] == [
        (2026, "S1M", "communes", "D2"),
        (2026, "S1M", "departements", "D2"),
    ]
    assert sum(e.montant for e in r["flux"]) * 1e6 == pytest.approx(r["taxe"].total)


def test_la_commande(capsys):
    texte = presenter(*etudier(CAS), detail=True)
    assert "enfreint    Distance à la rue" in texte and "réponse en 3 mois" in texte and "R. 421-1" in texte
    assert lancer_urbanisme([str(CAS)]) == 0 and "5 619 €" in capsys.readouterr().out
