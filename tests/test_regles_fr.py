"""France's own rules: against published amounts, and against OpenFisca's frozen answers."""

import json
from itertools import pairwise
from pathlib import Path

import pytest

from modules.reformes.reforme import RACINE, lire_reforme
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.cas_types import (
    FOYER,
    JOUR,
    calculer,
    ecarts,
    lancer_cas_types,
    lire_cas_types,
    loi_du_pays,
    selon_le_salaire,
    situer,
)
from modules.regles.formules import puissance

ICI = Path(__file__).parent / "openfisca"
CAS = json.loads((ICI / "cas.json").read_text(encoding="utf-8"))
REPONSES = json.loads((ICI / "resultats.json").read_text(encoding="utf-8"))["cas"]
LOI = loi_du_pays("fr")
# OpenFisca gives them before the CRDS, 0.5 %; the amounts published by the family branch are after it.
AVANT_CRDS = {"allocations_familiales", "complement_familial", "rentree_scolaire", "allocation_jeune_enfant"}
# Income tax: deductions are not rounded at the same step. Prime: OpenFisca counts family benefits before the CRDS.
TOLERANCES = {"impot_sur_le_revenu": 2.5, "prime_activite": 3.0}


def calcul_openfisca(cas):
    individus = {
        f"p{i}": {k: v for k, v in p.items() if k != "salaire_imposable"} | ({} if p.get("enfant") else {"taux_accidents": 0})
        for i, p in enumerate(cas["individus"])
    }
    foyer = {k: v for k, v in cas.items() if k != "individus"} | {"membres": list(individus)}
    return Calcul(LOI, lire_situation(LOI, {"individu": individus, "foyer": {FOYER: foyer}}), JOUR)


def euros(montant):
    return pytest.approx(montant, abs=0.01)


@pytest.mark.parametrize("nom", REPONSES)
def test_our_rules_agree_with_openfisca(nom):
    c = calcul_openfisca(CAS[nom])
    for regle, reponse in REPONSES[nom].items():
        attendues = reponse if isinstance(reponse, list) else [reponse]
        lues = [c.valeur(regle, f"p{i}" if isinstance(reponse, list) else FOYER) for i in range(len(attendues))]
        attendues = [x * 0.995 if regle in AVANT_CRDS else x for x in attendues]
        assert lues == pytest.approx(attendues, abs=TOLERANCES.get(regle, 1.0)), regle


def test_the_openfisca_cases_reach_every_benefit_and_every_reading():
    """A comparison between zeros proves nothing."""
    for regle in next(iter(REPONSES.values())):
        assert any(sum(r[regle]) if isinstance(r[regle], list) else r[regle] for r in REPONSES.values()), regle


def test_published_amounts_come_out_of_the_rules():
    types = lire_cas_types("fr")
    assert calculer(LOI, types["seul_smic"]).valeur("salaire_net", "adulte 1") == euros(1477.93)  # info.gouv.fr, June 2026
    assert calculer(LOI, types["seul_sans_revenu"]).valeur("rsa", FOYER) == euros(651.69)
    couple = calculer(LOI, types["couple_sans_revenu"])  # two children: 2.1 times the amount for one person
    assert couple.valeur("rsa", FOYER) + couple.valeur("allocations_familiales", FOYER) == euros(2.1 * 651.69)
    retraite = calculer(LOI, types["retraite_modeste"])
    assert retraite.valeur("revenu_disponible", FOYER) == euros(1043.59)


def test_every_french_rule_names_its_text_and_a_page_where_it_was_read():
    assert LOI.lacunes() == []
    for genre in (LOI.parametres, LOI.baremes):
        assert all(v.lien for t in genre.values() for v in t.versions)


def test_earning_more_never_leaves_a_typical_household_worse_off_by_much():
    """Known drops only: family benefits stop at a ceiling, the smallest payments are not made."""
    for cas in lire_cas_types("fr").values():
        if not any("pension" in a for a in cas.adultes):
            points = selon_le_salaire(LOI, cas)
            assert min(b[1] - a[1] for a, b in pairwise(points)) > -200, cas.code


def test_a_reform_touches_only_those_it_should():
    par_cas = {cas.code: (gain, cout) for cas, gain, cout, _ in ecarts("fr", [RACINE / "reformes/regles/prime-doublee.toml"])}
    assert par_cas["seul_smic"][0] == pytest.approx(186, abs=1)
    assert par_cas["couple_deux_smic"][0] == pytest.approx(2 * par_cas["seul_smic"][0], abs=0.01)
    assert par_cas["seul_sans_revenu"] == par_cas["retraite_moyen"] == par_cas["seul_cadre"] == (0, 0)


def test_the_household_keeps_its_wage_when_the_smic_changes():
    cas = lire_cas_types("fr")["seul_smic"]
    assert situer(LOI, cas).valeurs["adulte 1"]["salaire_brut"] == 1867.02


def test_a_reform_file_may_carry_rules_instead_of_amounts():
    r = lire_reforme(RACINE / "reformes" / "prime-doublee.toml")
    assert not r.plan.mesures
    assert r.regles and all(c.exists() for c in r.regles)


@pytest.mark.parametrize(
    ("options", "attendu"),
    [
        ([], "Parent seul au Smic, deux enfants"),
        (["couple_un_smic"], "Prime d'activité"),
        (["salaire", "parent_smic"], "Salaire brut"),
        (["sources"], "service-public"),
        ([str(RACINE / "reformes/regles/tranche-a-14.toml")], "Coût employeur"),
    ],
)
def test_the_command_reads_in_french(capsys, options, attendu):
    assert lancer_cas_types(options) == 0
    assert attendu in capsys.readouterr().out


def test_the_command_refuses_an_unknown_household(capsys):
    assert lancer_cas_types(["personne"]) == 2
    assert "Cas types" in capsys.readouterr().out


def test_powers_stay_small():
    assert puissance(4, 0.5) == 2
    for x in ((-1, 2), (2, 11)):
        with pytest.raises(ValueError, match="puissance"):
            puissance(*x)
