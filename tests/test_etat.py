"""The upkeep of a State: posts, buildings, IT projects."""

import io
import zipfile
from datetime import date

import pytest

from modules.etat.commande import lancer_etat
from modules.etat.immobilier import Lot, bilan, par_ministere, reduire
from modules.etat.lecture import fiche, lots, ministeres, pays_couverts, regles, releves
from modules.etat.numerique import Avis, Releve, avis_requis, derive, meme_nom, suivre
from modules.etat.personnel import Mouvement, ecritures, effet, mois_moyen, reste_sous_le_plafond
from packs.fr.etat import _edition, lire_classeur, projets_d_une_edition

# Staff


def test_a_hire_in_september_weighs_a_third_of_a_year():
    e = effet([Mouvement(9, entrees=300)], 60_000)
    assert (e.postes, e.emplois, e.report) == pytest.approx((300, 100, 200))
    assert (e.cout, e.cout_reporte) == pytest.approx((6, 12))


def test_replacing_everyone_the_same_month_only_changes_the_cost():
    e = effet([Mouvement(1, entrees=100, sorties=100)], 40_000, 70_000)
    assert (e.postes, e.emplois) == (0, 0) and e.cout == pytest.approx(-3) and e.cout_reporte == pytest.approx(0)


def test_leaving_early_and_coming_late_costs_less_now_and_nothing_more_later():
    e = effet([Mouvement(1, sorties=120), Mouvement(7, entrees=120)], 50_000)
    assert e.postes == 0 and e.emplois == pytest.approx(-60) and e.report == pytest.approx(60)
    assert reste_sous_le_plafond(1000, 1000, e) == pytest.approx(60)


@pytest.mark.parametrize("valeurs", [{"mois": 0}, {"mois": 13}, {"mois": 3, "entrees": -1}])
def test_an_impossible_move_is_refused(valeurs):
    with pytest.raises(ValueError):
        Mouvement(**valeurs)


def test_the_plan_enters_the_shared_ledger_for_two_years():
    lignes = ecritures(2027, "etat", "S14", effet([Mouvement(7, entrees=1000)], 60_000))
    assert [(x.annee, x.operation, round(x.montant, 6)) for x in lignes] == [(2027, "D1", 30), (2028, "D1", 60)]


def test_the_published_plan_is_found_again_with_hires_at_mid_year():
    s = fiche("fr")["emplois"]["schema"]
    assert mois_moyen(s["postes"], s["effet"]) == pytest.approx(7, abs=0.1)
    assert effet([Mouvement(7, entrees=s["postes"])], 1).emplois == pytest.approx(s["effet"], rel=0.01)


def test_french_ministries_add_up_to_the_published_totals():
    tous = ministeres("fr")
    # The 2025 total also has 540 posts of the ministry for the civil service, whose tasks moved. In 2027 the table published has
    # two posts less than the sum of its lines: its lines are rounded one by one.
    assert sum(m.emplois[2025] for m in tous) == 1_995_994 - 540 + 1
    assert sum(m.emplois[2027] for m in tous) == pytest.approx(2_021_592, abs=3)
    assert all(30_000 < m.cout < 110_000 for m in tous)


# Buildings

LOTS = [
    Lot("A", "Bureau", "Etat", "Satisfaisant", 2, 600),
    Lot("A", "Bureau", "Commune", "Pas satisfaisant", 1, 200),
    Lot("B", "Bureau", "Etat", "", 1, 1200),
]


def test_a_blank_condition_is_not_a_good_one():
    b = bilan(LOTS, "Etat", ["Pas satisfaisant"])
    assert (b.biens, b.surface) == (4, 2000)
    assert (b.possede, b.connu, b.a_reprendre) == pytest.approx((0.9, 0.4, 0.25))
    assert list(par_ministere(LOTS)) == ["B", "A"]
    assert bilan([], "Etat", []).possede == 0


def test_giving_up_space_pays_for_the_works():
    r = reduire(25_000, 1000, 16, 300, travaux_m2=500, prix_m2=1000, vendu=0.5)
    assert (r.necessaire, r.rendue) == (16_000, 9_000)
    assert (r.economie, r.travaux, r.vente) == pytest.approx((2.7, 8, 4.5)) and r.annees == pytest.approx(3.5 / 2.7)
    assert reduire(25_000, 1000, 16, 0, travaux_m2=500).annees is None


def test_nothing_to_give_up_means_no_works():
    r = reduire(10_000, 1000, 16, 300, travaux_m2=500)
    assert (r.rendue, r.travaux, r.annees) == (0, 0, 0)
    with pytest.raises(ValueError):
        reduire(10_000, 1000, 16, 300, vendu=2)


def test_the_inventory_knows_every_word_the_settings_use():
    x, tous = fiche("fr")["immobilier"], lots("fr")
    assert set(x["batiments"]) <= {lot.type for lot in tous} and {lot.etat for lot in tous} - {""} == set(x["etats"])
    assert set(x["a_reprendre"]) <= set(x["etats"])
    assert sum(lot.biens for lot in tous) == 110_906


# IT projects


def test_a_project_is_followed_through_changes_of_spelling():
    assert meme_nom("Géo-Portail ") == meme_nom("GEOPORTAIL")
    suivis = suivre([
        Releve("2021", "M", "Géo-Portail", 10, 2),
        Releve("2020", "M", "GEOPORTAIL", None, 1),
        Releve("2023", "M", "GEOPORTAIL", 15, 4),
        Releve("2020", "M", "Autre", 5, 1),
    ])  # fmt: skip
    geo = next(s for s in suivis if s.projet == "GEOPORTAIL")
    assert geo.editions == ("2020", "2021", "2023") and geo.hausse == pytest.approx(0.5) and geo.allongement == 3
    d = derive(suivis, 3)
    assert (d.suivis, d.en_hausse, d.avant, d.apres) == (1, 1, 10, 15)
    with pytest.raises(ValueError):
        derive(suivis, 4)


def test_a_rounded_cost_is_not_a_rise():
    d = derive(suivre(Releve(e, "M", "P", c, 1) for e, c in (("1", 18.07), ("2", 18.1))), 2)
    assert (d.en_hausse, d.en_baisse) == (0, 0)


def test_no_edition_lists_a_project_twice():
    vus = [(r.edition, meme_nom(r.projet)) for r in releves("fr")]
    assert len(vus) == len(set(vus)) and len({e for e, _ in vus}) >= 22


def test_a_project_still_being_defined_has_no_cost():
    assert any(r.cout is None for r in releves("fr")) and all(r.cout != 0 for r in releves("fr"))


def test_the_threshold_is_the_one_of_the_day():
    avis = regles("fr")["avis"]
    assert avis_requis(avis, "projet", 12, date(2025, 1, 1)).seuil == 9
    assert avis_requis(avis, "projet", 12, date(2026, 12, 28)) is None
    assert avis_requis(avis, "projet", 15, date(2026, 12, 28)).seuil == 15
    assert avis_requis(avis, "projet", 500, date(2010, 1, 1)) is None
    with pytest.raises(ValueError):
        avis_requis([Avis("a", "A", date(2020, 1, 1), 1, 1, "rejet")], "b", 1, date(2026, 1, 1))


# Reading what is published


def _classeur(rangs: list[str], textes: list[str]) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{''.join(f'<si><t>{t}</t></si>' for t in textes)}</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{''.join(rangs)}</sheetData></worksheet>")
    return tampon.getvalue()


def test_a_workbook_keeps_its_empty_cells_in_place():
    rangs = ['<row><c r="A1" t="s"><v>0</v></c><c r="C1"><v>2.5</v></c></row>', '<row><c r="AA2" t="s"><v>1</v></c></row>']
    lus = list(lire_classeur(_classeur(rangs, ["Un  mot", "loin"])))
    assert lus[0] == ["Un mot", "", "2.5"] and len(lus[1]) == 27 and lus[1][26] == "loin"


def test_columns_are_found_by_name_whatever_their_order():
    entetes = ["Nom du projet", "Coût estimé (M€)", "Coût estimé par tranche", "Début", "Durée prévisionnelle en année"]
    lignes = projets_d_une_edition("2025-12", [[*entetes, "Ministère porteur"], ["P", "3", "moins", "2020", "4", "M"], ["", "9"]])
    assert lignes == [("2025-12", "M", "P", "2020", "4", "3")]


def test_an_edition_is_dated_by_its_file_name():
    assert _edition("panorama-si-20241201-20e-parution.xlsx") == "2024-12" and _edition("panorama-si-201803.xlsx") == "2018-03"
    with pytest.raises(ValueError):
        _edition("panorama.xlsx")


# The command


@pytest.mark.parametrize(
    ("options", "code", "attendu"),
    [
        ("", 0, "Outils de bureau"),
        ("recruter 1000 9 ministere=Justice", 0, "Justice"),
        ("recruter 1000 13", 2, "Le mois va de 1 à 12"),
        ("recruter 1000 9 ministere=ture", 2, "Plusieurs ministères"),
        ("recruter 1000 9 ministere=Marine", 2, "Aucun ministère"),
        ("bureaux 25000 1000 cout=300 travaux=500", 0, "Remboursé en"),
        ("bureaux 25000 1000", 0, "Ajouter cout="),
        ("bureaux 1000 1000", 0, "aucune surface"),
        ("bureaux 1000 0", 2, "au moins une personne"),
        ("avis logiciel 3 jour=2026-12-28", 0, "Réponse sous 30 jours"),
        ("avis voiture 3", 2, "Achat inconnu"),
        ("avis projet 3 heure=2", 2, "Réglage inconnu"),
        ("personnel pays=xx", 2, "Pays inconnu"),
        ("autre", 2, "python lancer.py etat"),
    ],
)
def test_the_command_answers_or_says_why_not(options, code, attendu, capsys):
    assert lancer_etat(options.split()) == code and attendu in capsys.readouterr().out


def test_france_is_covered():
    assert "fr" in pays_couverts()
