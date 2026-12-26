"""Housing aid, unemployment benefit and basic pension, against figures their publishers give."""

from dataclasses import replace
from datetime import date

import pytest

from modules.demarches.dossier import Dossier, lire_demarche
from modules.demarches.droit import HorsRegles, examiner
from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import erreurs
from modules.reglement import Irregularite
from modules.regles.legislation import lire_legislation

JOUR = date(2026, 12, 1)
PACK = RACINE / "packs" / "fr" / "regles"


def demarche(nom):
    return lire_demarche(RACINE / "regles" / "demarches" / f"{nom}.toml")


def droit(d, reponses, jour=JOUR, rang=1):
    assert not erreurs(d.champs, reponses)
    return examiner(d.droit, reponses, jour, rang)


# --- Housing

LOGEMENT = demarche("fr-aide-au-logement")


def locataire(loyer, zone, revenus, enfants=0, couple=False, **autres):
    adultes = [{"naissance": date(1985, 1, 1), "enfant": False}] * (1 + couple)
    return {
        "residence": True,
        "couple": couple,
        "loyer": loyer,
        "zone": zone,
        "conventionne": False,
        "meuble": False,
        "colocation": False,
        "revenus": revenus,
        "personnes": adultes + [{"naissance": date(2015, 1, 1), "enfant": True}] * enfants,
    } | autres


def en_2024(**reponses):
    """January 2024, when the brochure was written. The conditions, dated 2026, are left out."""
    d = replace(LOGEMENT.droit, conditions=(), coherence=())
    return examiner(d, locataire(**reponses), date(2024, 1, 1)).montant


def test_the_worked_example_of_the_ministry():
    assert en_2024(loyer=500, zone=2, revenus=11500 / 0.9, enfants=2, couple=True) == 406


# Income from which the ministry says nothing is left, January 2024: one person, a couple, then one to six children.
EXCLUSION = {
    1: (15401, 18601, 23601, 28001, 34201, 39401, 43801, 48301),
    2: (14501, 17601, 22501, 26601, 32501, 37501, 41701, 46001),
    3: (14001, 17101, 21701, 25801, 31501, 36301, 40301, 44601),
}
COLOCATION = {
    1: (12501, 16401, 20001, 23901, 29301, 33901, 37801, 41901),
    2: (11701, 15601, 18901, 22601, 27801, 32201, 35901, 39801),
    3: (11301, 15101, 18201, 21701, 26701, 31001, 34501, 38201),
}


@pytest.mark.parametrize("table", [EXCLUSION, COLOCATION], ids=["entier", "colocation"])
@pytest.mark.parametrize("zone", [1, 2, 3])
def test_the_income_from_which_the_ministry_says_nothing_is_left(table, zone):
    for rang, limite in enumerate(table[zone]):
        foyer = {"zone": zone, "couple": rang == 1, "enfants": max(0, rang - 1), "conventionne": True, "loyer": 1.0}
        foyer["colocation"] = table is COLOCATION
        plafond = next(x for x in range(200, 1400) if x > plafond_2024(**foyer))
        assert en_2024(**foyer | {"loyer": plafond, "revenus": (limite - 1) / 0.9}) > 0, (rang, limite)
        assert en_2024(**foyer | {"loyer": plafond, "revenus": (limite + 1) / 0.9}) == 0, (rang, limite)


def plafond_2024(zone, couple, enfants, colocation, **_):
    valeurs = {
        n: LOGEMENT.droit.loi.parametres[f"loyer_{n}_{zone}"].au(date(2024, 1, 1)).contenu
        for n in ("seul", "couple", "enfant", "suivant")
    }
    entier = valeurs["enfant"] + valeurs["suivant"] * (enfants - 1) if enfants else valeurs["couple" if couple else "seul"]
    return entier * (0.75 if colocation else 1)


def test_an_expensive_dwelling_loses_the_aid_little_by_little():
    """The brochure: one person in zone 2 loses from 695.70 EUR of rent, and gets nothing from 862.67."""
    assert en_2024(loyer=695, zone=2, revenus=0) == en_2024(loyer=400, zone=2, revenus=0)
    assert 0 < en_2024(loyer=780, zone=2, revenus=0) < en_2024(loyer=700, zone=2, revenus=0)
    assert en_2024(loyer=863, zone=2, revenus=0) == 0


def test_housing_of_today():
    assert droit(LOGEMENT, locataire(500, 2, 0)).montant == 308  # 293.68 + 61.29 - 40.01 - 5, less the CRDS
    assert droit(LOGEMENT, locataire(300, 2, 0, meuble=True)).montant < droit(LOGEMENT, locataire(300, 2, 0)).montant
    with pytest.raises(Irregularite, match="1, 2 ou 3"):
        droit(LOGEMENT, locataire(500, 4, 0))
    with pytest.raises(HorsRegles):  # amounts never read
        examiner(replace(LOGEMENT.droit, conditions=(), coherence=()), locataire(500, 2, 0), date(2025, 3, 1))


# --- Unemployment

CHOMAGE = demarche("fr-chomage")


def chomeur(mensuel, fin=date(2026, 6, 30), naissance=date(1985, 3, 1), **autres):
    return {
        "inscription": date(2026, 9, 1),
        "naissance": naissance,
        "fin_contrat": fin,
        "motif": True,
        "rupture_conventionnelle": False,
        "premier_droit": False,
        "heures": 3000,
        "jours_periode": 730,
        "jours_contrat": 730,
        "salaires": mensuel * 24,
    } | autres


def valeur(regle, reponses, jour=date(2026, 9, 1), rang=1):
    d = replace(CHOMAGE.droit, resultat=regle, conditions=(), coherence=())
    return examiner(d, reponses, jour, rang).montant


@pytest.mark.parametrize(
    ("mensuel", "part"),
    [(1303.05, 0.75), (1426.72, None), (2415.01, 0.57), (16020, 0.57)],
)
def test_the_wages_at_which_unedic_changes_formula(mensuel, part):
    sjr = mensuel * 12 / 365
    attendu = 32.13 if part is None else part * sjr
    assert valeur("are_brute", chomeur(mensuel)) == pytest.approx(attendu, abs=0.01)


def test_the_highest_allowance_unedic_gives():
    assert valeur("are_brute", chomeur(30000)) == 300.21
    assert valeur("are_du_mois", chomeur(6000), rang=6) == pytest.approx(0.57 * 6000 * 12 / 365, abs=0.01)
    assert valeur("are_du_mois", chomeur(6000), rang=7) == 92.57  # 30 % less would be under the floor
    assert valeur("are_du_mois", chomeur(6000, naissance=date(1970, 1, 1)), rang=7) > 92.57


@pytest.mark.parametrize(
    ("naissance", "fin", "rupture", "jours"),
    [
        (date(1985, 1, 1), date(2026, 6, 30), False, 548),
        (date(1971, 1, 1), date(2026, 6, 30), False, 685),
        (date(1969, 1, 1), date(2026, 6, 30), False, 822),
        (date(1985, 1, 1), date(2026, 8, 31), True, 548),
        (date(1985, 1, 1), date(2026, 9, 1), True, 457),
        (date(1969, 1, 1), date(2026, 9, 1), True, 624),
    ],
)
def test_how_long_the_allowance_lasts(naissance, fin, rupture, jours):
    r = chomeur(2000, fin, naissance, rupture_conventionnelle=rupture, jours_periode=1096, jours_contrat=1096)
    assert valeur("are_duree", r) == jours
    assert valeur("are_duree", r | {"jours_periode": 200, "jours_contrat": 200}) == 182


def test_low_allowances_escape_the_levies_and_no_levy_takes_them_below():
    assert valeur("are_nette", chomeur(1400)) == 32.13
    juste_au_dessus = 61.5 / 0.57 * 365 / 12
    assert valeur("are_brute", chomeur(juste_au_dessus)) > 61 > valeur("are_nette", chomeur(juste_au_dessus))
    haut = valeur("are_brute", chomeur(8000))
    assert valeur("are_nette", chomeur(8000)) == pytest.approx(haut - 0.03 * 8000 * 12 / 365 - haut * 0.9825 * 0.067, abs=0.01)


def test_a_wage_is_added_in_part():
    sans, avec = (droit(CHOMAGE, chomeur(2500, salaire_repris=x)).montant for x in (0, 800))
    assert 0 < avec < sans < avec + 800
    assert droit(CHOMAGE, chomeur(2500, salaire_repris=2600)).montant == 0


@pytest.mark.parametrize(
    ("reponses", "manque"),
    [
        ({"motif": False}, "sans l'avoir voulu"),
        ({"heures": 800}, "910 heures"),
        ({"fin_contrat": date(2025, 3, 31)}, "avril 2025"),
        ({"heures": 800, "premier_droit": True}, None),
    ],
)
def test_the_conditions_of_unemployment(reponses, manque):
    e = droit(CHOMAGE, chomeur(2000) | reponses)
    assert e.ouvert == (manque is None) and (manque or "") in " ".join(e.manque)


# --- Pension

RETRAITE = demarche("fr-retraite")


def retraite(naissance, depart, regime, tous, **autres):
    r = {
        "depart": depart,
        "naissance": naissance,
        "salaire_moyen": 38400,
        "trimestres_regime": regime,
        "trimestres_tous": tous,
        "autres_pensions": 500,
    }
    return droit(RETRAITE, r | autres)


NE_EN_1964 = date(1964, 1, 15)


@pytest.mark.parametrize(
    ("depart", "regime", "tous", "attendu"),
    [
        (date(2026, 11, 1), 170, 170, 1600.00),
        (date(2026, 11, 1), 120, 170, 1129.41),
        (date(2031, 2, 1), 158, 158, 1487.06),  # at 67, no reduction
        (date(2029, 2, 1), 158, 158, 1338.35),  # at 65, eight quarters short of 67
    ],
)
def test_the_four_examples_of_service_public(depart, regime, tous, attendu):
    assert retraite(NE_EN_1964, depart, regime, tous).montant == pytest.approx(attendu, abs=0.01)


def test_the_highest_and_the_lowest_pension():
    assert retraite(NE_EN_1964, date(2026, 11, 1), 170, 170, salaire_moyen=60000).montant == 2002.5
    bas = {"salaire_moyen": 12000, "autres_pensions": 0}
    assert retraite(NE_EN_1964, date(2026, 11, 1), 170, 170, trimestres_cotises=170, **bas).montant == 903.94
    assert retraite(NE_EN_1964, date(2026, 11, 1), 170, 170, **bas).montant == 756.29
    assert retraite(NE_EN_1964, date(2031, 2, 1), 140, 140, **bas).montant == pytest.approx(622.83, abs=0.01)
    riche = bas | {"autres_pensions": 1400}
    assert retraite(NE_EN_1964, date(2026, 11, 1), 170, 170, **riche).montant == 500  # the minimum would pass the ceiling


@pytest.mark.parametrize(
    ("naissance", "mois_legal"),
    [
        (date(1964, 12, 31), 753),
        (date(1965, 3, 31), 753),
        (date(1965, 4, 1), 756),
        (date(1966, 1, 1), 759),
        (date(1969, 1, 1), 768),
    ],
)
def test_the_legal_age_of_each_generation(naissance, mois_legal):
    def au(mois):
        rang = naissance.year * 12 + naissance.month - 1 + mois + 1
        return retraite(naissance, date(rang // 12, rang % 12 + 1, 1), 172, 172)

    assert au(mois_legal).ouvert and "âge légal" in au(mois_legal - 2).manque[0]


def test_working_longer_pays():
    base = retraite(NE_EN_1964, date(2026, 11, 1), 170, 170).montant
    assert retraite(NE_EN_1964, date(2027, 11, 1), 174, 174).montant == pytest.approx(base * 1.05, abs=0.01)


def test_a_pension_does_not_start_before_it_is_asked_for():
    d = Dossier(RETRAITE, "fr/cnav", "d")
    r = {"depart": date(2026, 11, 1), "naissance": NE_EN_1964, "salaire_moyen": 1, "trimestres_regime": 1}
    with pytest.raises(Irregularite, match="avant la demande"):
        d.deposer(date(2026, 11, 2), r | {"trimestres_tous": 1, "autres_pensions": 0})


# --- What may be held back


@pytest.mark.parametrize(("revenu", "retenue"), [(0, 57), (458, 95), (684, 173.75), (914, 276.8)])
def test_the_scale_of_deductions(revenu, retenue):
    loi = lire_legislation(*(PACK / f"{f}.toml" for f in ("commun", "cotisations", "impot", "prestations", "recouvrement")))
    from modules.regles.calcul import appliquer

    bareme, forfait = loi.baremes["retenue"].au(JOUR).contenu, loi.parametres["retenue_forfait"].au(JOUR).contenu
    assert forfait + appliquer(bareme, revenu) == pytest.approx(retenue, abs=1.3)
