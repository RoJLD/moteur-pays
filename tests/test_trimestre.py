"""The circuit quarter by quarter: same long run, speeds read in published equations, checked against results they never saw."""

import pytest

from modules.circuit.calage import lire_comportements, lire_variantes, rejouer
from modules.circuit.commande import lancer_circuit
from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, simuler
from modules.circuit.trimestre import (
    RYTHMES,
    Reperes,
    caler,
    comportements,
    controler_trimestres,
    ecarts_publies,
    lire_multiplicateurs,
    lire_vitesses,
    moyennes,
    multiplicateur,
    raconter,
    rappel_seul,
    reperes,
    simuler_trimestres,
)
from modules.dsge.modele import lire_choix
from modules.dsge.modele import simuler as simuler_dsge
from modules.plans.hypotheses import RACINE
from modules.reformes.reforme import activite_trimestrielle, lire_reforme

ECO = lire_economie("fr")


def test_the_speeds_are_those_the_published_equations_give():
    vitesses = lire_vitesses()
    assert caler() == {k: v.valeur for k, v in vitesses.items() if v.origine == "étude"}
    assert [k for k, v in vitesses.items() if v.origine == "choix"] == ["vitesse_tva"]


def test_the_speed_of_vat_is_the_yearly_choice_told_by_quarter():
    v = lire_vitesses()["vitesse_tva"].valeur
    assert moyennes([1 - (1 - v) ** (t + 1) for t in range(4)])[0] == pytest.approx(lire_comportements().vitesse_tva, abs=0.02)


def test_wages_forget_consumer_prices_at_the_same_pace_in_both_circuits():
    par_an = 1 - (1 - lire_vitesses()["vitesse_indexation"].valeur) ** 4
    assert lire_comportements().vitesse_indexation == pytest.approx(par_an, abs=0.01)


@pytest.mark.parametrize("mesure", MESURES)
def test_every_quarter_what_one_pays_another_receives(mesure):
    for e in simuler_trimestres(ECO, comportements(), {mesure: (1.0,)}, 5):
        assert sum(e.soldes.values()) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("mesure", MESURES)
def test_both_circuits_end_in_the_same_place(mesure):
    """Speeds decide when, not how far."""
    annuel = simuler(ECO, lire_comportements(), {mesure: (1.0,)}, 300)[-1]
    trimestriel = simuler_trimestres(ECO, comportements(), {mesure: (1.0,)}, 300)[-1]
    for champ in ("pib", "emploi", "prix_consommation"):
        assert getattr(trimestriel, champ) == pytest.approx(getattr(annuel, champ), abs=0.02)


def test_a_year_that_starts_later_gives_the_same_answer_later():
    tot = simuler_trimestres(ECO, comportements(), {"tva": (1.0,)}, 3)
    tard = simuler_trimestres(ECO, comportements(), {"tva": (0.0, 1.0)}, 4)
    assert [e.pib for e in tard[4:]] == pytest.approx([e.pib for e in tot], abs=1e-6)
    assert all(e.pib == pytest.approx(0, abs=1e-6) for e in tard[:4])


def test_landmarks():
    assert reperes([0.0, 0.0]) == Reperes(None, None, None)
    assert reperes([0.1, 0.3, 0.5, 0.4]) == Reperes(sommet=2, moitie=1, bascule=None)
    assert reperes([0.1, 0.05, -0.1, -0.4]) == Reperes(sommet=3, moitie=3, bascule=2)
    assert raconter([0.1, 0.3, 0.5, 0.4], 2027) == "la moitié de l'effet le plus fort est là en 2027 T2, le plus fort en 2027 T3"
    assert "grandit encore" in raconter([0.1, 0.2, 0.3, 0.4], 2027)


def test_faster_reactions_act_sooner():
    moities = [
        reperes([e.pib for e in simuler_trimestres(ECO, comportements(r), {"prestations": (1.0,)}, 10)]).moitie
        for r in ("rapide", "central", "lent")
    ]
    assert moities == sorted(moities) and moities[0] < moities[-1]
    assert set(RYTHMES) == {"rapide", "central", "lent"}


def test_what_the_controls_find_is_what_the_page_says():
    """The page names these gaps: change its words if they move."""
    fermeture, mesange, donnees = controler_trimestres("fr")
    assert fermeture.etat == donnees.etat == "ok" and mesange.etat == "echec"
    e = ecarts_publies("fr")
    assert (e["pib"][:2], e["solde_public"][:2]) == ((23, 21), (23, 23))
    assert (multiplicateur("fr", 1), multiplicateur("fr", 20)) == pytest.approx((1.01, 1.32), abs=0.02)


def test_yearly_consumption_follows_the_published_lag():
    """Fitted, it was 0.81 and a cut of household taxes acted twice too strongly the first year."""
    _, *publie, _ = lire_vitesses()["vitesse_consommation"].publie[0]

    def ecart(x):
        return sum((1 - (1 - x) ** an - p) ** 2 for an, p in zip((1, 2, 5), publie, strict=True))

    assert lire_comportements().vitesse_consommation == min((i / 100 for i in range(1, 101)), key=ecart)


def test_wages_follow_the_tax_on_them_at_the_pace_of_the_published_equations():
    chemins = [moyennes(rappel_seul(e)) for e in lire_vitesses()["vitesse_impot"].equations]

    def ecart(x):
        return sum((1 - (1 - x) ** (an + 1) - p) ** 2 for c in chemins for an, p in enumerate(c))

    assert lire_comportements().vitesse_impot == min((i / 100 for i in range(1, 101)), key=ecart)


@pytest.mark.parametrize("cle", ["csg_2017", "depense_publique_2026"])
def test_the_first_year_is_not_too_strong(cle):
    v = next(v for v in lire_variantes() if v.cle == cle)
    assert rejouer(ECO, lire_comportements(), v)["pib"][0] == pytest.approx(v.publie["pib"][0], abs=0.15)


def test_a_yearly_speed_is_refused():
    with pytest.raises(ValueError, match="yearly speeds"):
        comportements(changes={"vitesse_emploi": 0.5})
    assert comportements(changes={"retour_au_travail": 0.6}).retour_au_travail == 0.6
    assert comportements(vitesses={"vitesse_emploi": 0.5}).vitesse_emploi == 0.5


def test_the_study_of_spending_gives_an_interval_around_its_centre():
    k = lire_multiplicateurs()
    assert sum(k.mesures.values()) == pytest.approx(1) and set(k.mesures) <= set(MESURES)
    assert all(b < c < h for b, c, h in zip(k.bas, k.central, k.haut, strict=True))


def test_a_reform_starts_in_the_first_quarter_of_its_year():
    debut, etats = activite_trimestrielle(lire_reforme(RACINE / "reformes" / "tva-contre-prime.toml"))
    assert debut == 4 and etats[3].pib == pytest.approx(0, abs=1e-6) and abs(etats[4].pib) > 0.01


def test_the_dsge_gives_its_quarters_and_their_average_is_its_year():
    par_an = simuler_dsge("fr", lire_choix(), {"tva": (1.0,)}, 3)
    quarts = simuler_dsge("fr", lire_choix(), {"tva": (1.0,)}, 3, par_trimestre=True)
    assert moyennes([e.pib for e in quarts]) == pytest.approx([e.pib for e in par_an])


def test_the_command_answers_in_french(capsys):
    assert lancer_circuit(["trimestres", "tva=-0.5", "prestations=0.5"]) == 0
    assert "trimestre 1" in capsys.readouterr().out
    assert lancer_circuit(["trimestres", "controles"]) == 1
    assert lancer_circuit(["trimestres", "tva", "vitesse_emploi=0.5"]) == 0
    assert lancer_circuit(["trimestres", "tva", "vitesse_inconnue=0.5"]) == 2
