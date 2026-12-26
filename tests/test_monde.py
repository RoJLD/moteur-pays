from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import base, multiplicateurs
from modules.monde.boucle import Recu, Rendu, relier
from modules.monde.commerce import RESTE, Matrice
from modules.monde.controles import controler, effet, miroirs
from modules.monde.essai import DEFAUT, construire, lancer, lire_essai
from packs.monde import donnees

ESSAI = lire_essai(DEFAUT)
CENTRAL = multiplicateurs()["central"]["valeur"]
# An invented world: three countries the layer has never heard of.
MATRICE = Matrice.avec_reste(
    2000,
    {"a": {"b": 30.0, "c": 10.0}, "b": {"a": 20.0, "c": 5.0}, "c": {"a": 4.0, "b": 6.0}},
    {"a": 100.0, "b": 50.0, "c": 40.0},
    {"a": 60.0, "b": 90.0, "c": 30.0},
)


@dataclass(frozen=True)
class Jouet:
    """A country whose imports follow its own demand and what it sells abroad."""

    demande: tuple[float, ...]
    part: float

    def repondre(self, recu: Recu) -> Rendu:
        return Rendu(tuple(d + self.part * x for d, x in zip(self.demande, recu.exportations, strict=True)))


JOUETS = {"a": Jouet((0.02, 0.0), 0.5), "b": Jouet((0.0, 0.0), 0.4), "c": Jouet((0.0, -0.01), 0.3)}


def test_every_sale_has_a_buyer_once_the_rest_of_the_world_takes_what_is_left():
    assert MATRICE.ventes["a"][RESTE] == 60.0 and MATRICE.ventes[RESTE] == {"a": 36.0, "b": 54.0, "c": 15.0}
    assert MATRICE.exportations("a") == 100.0 and MATRICE.importations("b") == 90.0
    assert sum(MATRICE.debouches("b").values()) == pytest.approx(1)


def test_partners_cannot_add_up_to_more_than_the_total():
    with pytest.raises(ValueError, match="a vers RDM"):
        Matrice.avec_reste(2000, {"a": {"b": 30.0}, "b": {"a": 1.0}}, {"a": 20.0, "b": 5.0}, {"a": 5.0, "b": 40.0})


def test_linked_countries_agree_and_the_world_balances():
    monde = relier(JOUETS, MATRICE, 2)
    assert 1 < monde.tours < 50
    assert max(map(abs, monde.ecarts)) < 1e-9
    # b sells to a, whose demand rose: its exports rise, and so do its own imports.
    assert monde.recus["b"].exportations[0] > 0 and monde.rendus["b"].importations[0] > 0
    for c in JOUETS:
        attendu = sum(part * monde.rendus[p].importations[0] for p, part in MATRICE.debouches(c).items() if p != RESTE)
        assert monde.recus[c].exportations[0] == pytest.approx(attendu)


def test_links_off_each_country_runs_once_and_imports_find_no_seller():
    monde = relier(JOUETS, MATRICE, 2, liens=False)
    assert monde.tours == 1
    assert monde.rendus["a"].importations == (0.02, 0.0) and monde.recus["b"].exportations == (0.0, 0.0)
    assert monde.ecarts[0] == pytest.approx(-(0.02 * 60.0 - 0.02 * 36.0))  # a's extra imports from b and c


def test_a_country_joins_without_any_change_to_the_layer():
    quatre = Matrice.avec_reste(
        2000,
        {
            c: v | {"d": 1.0}
            for c, v in {"a": {"b": 30.0, "c": 10.0}, "b": {"a": 20.0, "c": 5.0}, "c": {"a": 4.0, "b": 6.0}}.items()
        }
        | {"d": {"a": 2.0, "b": 2.0, "c": 2.0}},
        {"a": 100.0, "b": 50.0, "c": 40.0, "d": 10.0},
        {"a": 60.0, "b": 90.0, "c": 30.0, "d": 8.0},
    )
    monde = relier(JOUETS | {"d": Jouet((0.0, 0.0), 0.2)}, quatre, 2)
    assert max(map(abs, monde.ecarts)) < 1e-9 and monde.recus["d"].exportations[0] > 0


def test_the_loop_says_so_when_countries_never_agree():
    with pytest.raises(RuntimeError, match="did not agree"):
        relier({c: replace(p, part=40.0) for c, p in JOUETS.items()}, MATRICE, 2, tours_max=30)


def test_a_country_without_trade_is_refused():
    with pytest.raises(ValueError, match="no trade known for z"):
        relier(JOUETS | {"z": Jouet((0.0, 0.0), 0.1)}, MATRICE, 2)


def test_the_layer_names_no_country():
    mots = {x for code, fiche in donnees.registre().items() for x in (f'"{code}"', fiche["iso"], fiche["monnaie"])}
    for chemin in (Path(__file__).parents[1] / "modules" / "monde").glob("*.py"):
        texte = chemin.read_text(encoding="utf-8")
        assert not [m for m in mots if m in texte], chemin.name


def test_the_frozen_trade_table_is_balanced():
    assert max(map(abs, miroirs(replace(ESSAI, pays=tuple(donnees.registre()))).values())) < 0.001
    assert ESSAI.annee_commerce in donnees.annees_du_commerce()
    m = donnees.matrice(list(ESSAI.pays), ESSAI.annee_commerce)
    assert all(0 < x < 1 for c in ESSAI.pays for x in m.debouches(c).values())
    assert 0.3 < donnees.ouverture("fr", ESSAI.annee_commerce) < 0.4


@pytest.mark.parametrize("pays", ESSAI.pays)
def test_links_off_a_country_without_a_shock_gives_its_usual_baseline(pays):
    monde, _, _ = lancer(ESSAI, liens=False)
    if pays not in ESSAI.chocs:
        assert monde.rendus[pays].detail == projeter(*base(pays))


def test_the_trial_passes_its_five_checks():
    etats = {c.nom: c.etat for c in controler(ESSAI, CENTRAL)}
    assert len(etats) == 5 and set(etats.values()) == {"ok"}, etats


def test_a_stimulus_reaches_partners_through_trade_only_when_linked():
    assert 0 < effet(ESSAI, CENTRAL) < ESSAI.reference.repere  # the hypothesis written before the run
    assert effet(replace(ESSAI, hypotheses={"elasticite_importations": 2.0}), CENTRAL) > effet(ESSAI, CENTRAL)
    relie, seul = lancer(ESSAI)[0], lancer(ESSAI, liens=False)[0]
    assert relie.rendus["fr"].detail[-1].dette < seul.rendus["fr"].detail[-1].dette
    assert relie.rendus["de"].detail[1].pib > seul.rendus["de"].detail[1].pib  # what Germany's partners buy back


def test_countries_must_share_their_years():
    with pytest.raises(ValueError, match="not projected over the same years"):
        construire(replace(ESSAI, pays=("fr", "jp")), CENTRAL)


def test_a_scenario_needs_its_hypothesis_and_known_settings(tmp_path):
    texte = DEFAUT.read_text(encoding="utf-8")
    (tmp_path / "sans.toml").write_text(texte.replace("hypothese =", "#hypothese ="), encoding="utf-8")
    (tmp_path / "trop.toml").write_text("surprise = 1\n" + texte, encoding="utf-8")
    (tmp_path / "ailleurs.toml").write_text(texte.replace("[choc.de.", "[choc.us."), encoding="utf-8")
    for nom, message in (("sans", "hypothesis"), ("trop", "unknown settings"), ("ailleurs", "a country of `pays`")):
        with pytest.raises(ValueError, match=message):
            lire_essai(tmp_path / f"{nom}.toml")
