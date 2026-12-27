"""Staff, pay, goods and letters: official amounts found again, months that add up, and what is refused."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from modules.agents.courrier import Courrier
from modules.agents.exemple import association, commune, lancer_agents
from modules.agents.paie import RACINE, bulletin, lire_regles_paie
from modules.agents.patrimoine import Patrimoine, lire_regles_patrimoine
from modules.agents.personnel import Personnel
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import lire_regles
from modules.reglement import Delai, Irregularite
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.legislation import lire_legislation

ASSO, TITULAIRE, CONTRACTUEL = (
    lire_regles_paie(x) for x in ("fr-association-non-cadre", "fr-commune-titulaire", "fr-commune-contractuel")
)
PETIT = {"effectif_50": False}
COMMUNE = PETIT | {"taux_centre_gestion": 0.011}


def d(mois, jour=1, annee=2026):
    return date(annee, mois, jour)


def asso(salaire, mois=9, part=1, cumuls=None, taux=None, **donnees):
    return bulletin(ASSO, d(mois), PETIT | {"salaire_base": salaire} | donnees, part, cumuls, taux)


def ligne(b, nom):
    return next(x for x in b["lignes"] if x["nom"] == nom)


# --- The payslip


@pytest.mark.parametrize("salaire", [1898, 2400, 3300, 5200, 17000])
@pytest.mark.parametrize("grand", [False, True])
def test_the_payslip_agrees_with_the_rules_of_the_engine(salaire, grand):
    """Line by line here, in one formula there: the two must say the same, within what rounding each line leaves."""
    loi = lire_legislation(*(RACINE / "packs" / "fr" / "regles" / f"{f}.toml" for f in ("commun", "cotisations")))
    cas = lire_situation(loi, {"individu": {"p": {"salaire_brut": salaire, "effectif_50": grand}}})
    attendu, b = Calcul(loi, cas, d(9)), asso(salaire, effectif_50=grand)
    formation = ligne(b, "Formation professionnelle")["employeur"]
    assert b["net_social"] / 100 == pytest.approx(attendu.valeur("salaire_net", "p"), abs=0.03)
    assert b["imposable"] / 100 == pytest.approx(attendu.valeur("salaire_imposable", "p"), abs=0.03)
    assert (b["cout"] - formation) / 100 == pytest.approx(attendu.valeur("cout_du_travail", "p"), abs=0.06)


def test_a_payslip_adds_up():
    b = asso(2500, primes=120, frais=40, complementaire_agent=20, complementaire_employeur=30, taux="3.4")
    assert b["brut"] == 262_000 and b["net"] == b["brut"] - b["retenues"] + 4_000 - b["impot"]
    assert b["impot"] == round(b["imposable"] * 0.034) and b["cout"] == b["brut"] + b["charges"] + 4_000
    # The employer's share of health cover is taxable, the refund of costs is not.
    csg = ligne(b, "CSG non déductible")["agent"] + ligne(b, "CRDS")["agent"]
    assert b["imposable"] == b["net_social"] + csg + 3_000


@pytest.mark.parametrize(
    "enfants, indice, attendu",  # service-public.gouv.fr, fiche F32513
    [(1, 400, 2.29), (2, 400, 77.71), (2, 900, 117.29), (3, 366, 194.03), (3, 722, 299.57)],
)
def test_the_published_family_supplement(enfants, indice, attendu):
    b = bulletin(TITULAIRE, d(6), COMMUNE | {"indice": indice, "enfants_a_charge": enfants})
    assert next(g["montant"] for g in b["gains"] if g["code"] == "sft") == round(attendu * 100)


def test_the_published_lowest_public_wage():
    b = bulletin(TITULAIRE, d(6), COMMUNE | {"indice": 366})
    assert {g["code"]: g["montant"] for g in b["gains"]} == {"traitement": 180_173, "differentielle": 6_529}
    assert b["brut"] == 186_702  # the Smic of June, by centre de gestion de la Gironde


def test_part_time_and_short_posts():
    def traitement(**k):
        return bulletin(TITULAIRE, d(6), COMMUNE | {"indice": 500} | k)["gains"][0]["montant"]

    plein = traitement()
    assert traitement(temps=0.8, temps_partiel=True) == int(500 * 59.0734 / 12 * 100 * 6 / 7)
    assert traitement(temps=0.8) == int(500 * 59.0734 / 12 * 100 * 0.8) < plein
    with pytest.raises(Irregularite, match="moins de 28 heures"):
        traitement(temps=0.5)
    # Children are not paid less than at the lowest index because of part time.
    b = bulletin(TITULAIRE, d(6), COMMUNE | {"indice": 400, "enfants_a_charge": 2, "temps": 0.5, "temps_partiel": True})
    assert next(g["montant"] for g in b["gains"] if g["code"] == "sft") == 7_771


def test_bonuses_count_for_the_additional_pension_up_to_a_fifth():
    b = bulletin(TITULAIRE, d(6), COMMUNE | {"indice": 500, "primes": 5000})
    assert ligne(b, "Retraite additionnelle (RAFP)")["base"] == round(b["gains"][0]["montant"] * 0.2)


def test_ceilings_and_reductions_are_counted_by_the_year():
    """A big bonus once, or the same money spread: the year ends the same."""
    pic = calme = None
    for mois in range(1, 7):
        pic = asso(2000, mois, primes=6000 if mois == 3 else 0, cumuls=pic and pic["cumuls"], taux="0")
        calme = asso(3000, mois, cumuls=calme and calme["cumuls"], taux="0")
        if mois == 3:
            assert (
                ligne(pic, "Retraite complémentaire, tranche 1")["base"] == 800_000
            )  # the ceiling of January and February helps
    for cle in ("base:sous_plafond", "montant:reduction_urssaf", "montant:reduction_retraite", "brut"):
        assert pic["cumuls"][cle] == pytest.approx(calme["cumuls"][cle], abs=1)


def test_a_ceiling_follows_the_time_worked():
    b = asso(3000, temps=0.5)
    assert ligne(b, "Retraite complémentaire, tranche 1")["base"] == 200_250
    assert ligne(b, "Retraite complémentaire, tranche 2")["base"] == 99_750


def test_the_default_tax_scale():
    assert [asso(s)["taux_impot"] for s in (1868, 2000, 3000)] == ["0", "0.5", "5.3"]
    assert asso(3000)["taux_personnel"] is False and asso(3000, taux="5.3")["impot"] == asso(3000)["impot"]
    with pytest.raises(Irregularite, match="Taux d'impôt à indiquer"):
        asso(2000, mois=4)


@pytest.mark.parametrize(
    "donnees, motif",
    [
        ({"salaire_base": 1800}, "le minimum est de 1 867,02"),
        ({"salaire_base": 5000, "cadre": True}, "cadres n'est pas couverte"),
        ({"salaire_base": 2000, "heures_sup": 3}, "Information inconnue pour cette paie : heures_sup"),
        ({"salaire_base": 2000, "salaire_brut": 9000}, "Information inconnue"),
        ({"salaire_base": "2000"}, "un nombre est attendu"),
    ],
)
def test_what_a_payslip_refuses(donnees, motif):
    with pytest.raises(Irregularite, match=motif):
        bulletin(ASSO, d(9), PETIT | donnees)


def test_rates_that_were_not_read_are_never_guessed():
    with pytest.raises(Irregularite, match="Inscrire d'abord ceux de la période demandée"):
        bulletin(ASSO, d(1, annee=2027), PETIT | {"salaire_base": 2000})


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ('prorata = "ouvres"', 'prorata = "semaine"', "prorata"),
        ('organisme = "urssaf"', 'organisme = "urssafe"', "unknown bodies: urssafe"),
        ('agent = "crds"', 'agent = "crdz"', "crdz"),
        ('base = "salaire_brut"\nemployeur = "e_famille"', 'employeur = "e_famille"', "needs a `base`"),
        ("jours = ", "jour = ", "unknown field"),
        ('[1698, "13/1000"]', '[1600, "13/1000"]', "thresholds"),
    ],
)
def test_broken_pay_rules_are_refused(tmp_path, avant, apres, attendu):
    texte = (RACINE / "regles" / "paie" / "fr-association-non-cadre.toml").read_text(encoding="utf-8")
    assert avant in texte
    (tmp_path / "paie.toml").write_text(texte.replace(avant, apres, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_regles_paie(tmp_path / "paie.toml")


# --- Staff


def equipe(**k):
    p = Personnel({"asso": ASSO}, PETIT)
    debut = k.pop("debut", d(6))
    return p, p.embaucher(debut, "personnes-1", "asso", "Animation", debut, {"salaire_base": 2600} | k, "bureau")


def test_an_incomplete_month():
    p, lou = equipe(debut=d(6, 15))  # 12 of the 22 working days of June 2026
    assert p.part_du_mois(lou, d(6)) == pytest.approx(12 / 22)
    p.absence(d(6, 20), lou, d(6, 18), d(6, 21), "bureau")  # Thursday to Sunday: two days worked
    assert p.payer(d(6, 30), d(6), "bureau")[lou]["brut"] == round(260_000 * 10 / 22)
    p.terminer(d(7, 1), lou, d(7, 31), "Démission", "bureau")
    p.payer(d(7, 31), d(7), "bureau")
    assert p.a_payer(d(8)) == []

    q, _ = commune()
    sacha = list(q.contrats)[1]
    assert q.part_du_mois(sacha, d(6)) == 16 / 30  # by thirtieths, from the 15th on
    assert q.part_du_mois(sacha, d(7)) == 1


def test_months_are_paid_once_and_in_order():
    p, lou = equipe()
    with pytest.raises(Irregularite, match="juin 2026"):
        p.preparer(lou, d(7))
    p.payer(d(6, 30), d(6), "bureau")
    with pytest.raises(Irregularite, match="Aucune paie à établir pour ce mois"):
        p.payer(d(6, 30), d(6), "bureau")
    with pytest.raises(Irregularite, match="déjà payé"):
        p.modifier(d(7, 2), lou, d(6), {"salaire_base": 2700}, "bureau")
    p.modifier(d(7, 2), lou, d(7), {"salaire_base": 2700}, "bureau")
    b = p.payer(d(7, 31), d(7), "bureau")[lou]
    assert b["brut"] == 270_000 and b["cumuls"]["brut"] == 530_000


def test_one_wrong_payslip_stops_them_all():
    p, lou = equipe()
    p.embaucher(d(6), "personnes-2", "asso", "Accueil", d(6), {"salaire_base": 1900}, "bureau")
    with pytest.raises(Irregularite, match="minimum"):
        p.payer(d(6, 30), d(6), "bureau", {"contrat-2": {"primes": -200}})
    assert p.a_payer(d(6)) == [lou, "contrat-2"]


def test_a_post_must_exist_and_be_vacant():
    p = Personnel({"t": TITULAIRE}, COMMUNE)
    noa = {"indice": 400}
    with pytest.raises(Irregularite, match="emploi créé par l'assemblée"):
        p.embaucher(d(6), "personnes-1", "t", "Agent", d(6), noa, "mairie")
    poste = p.creer_poste(d(6), "Agent", "Voirie", "DEL-1", "mairie")
    contrat = p.embaucher(d(6), "personnes-1", "t", "Agent", d(6), noa, "mairie", poste=poste)
    with pytest.raises(Irregularite, match="déjà occupé"):
        p.embaucher(d(6), "personnes-2", "t", "Agent", d(7), noa, "mairie", poste=poste)
    with pytest.raises(Irregularite, match="est occupé"):
        p.supprimer_poste(d(6), poste, "DEL-2", "mairie")
    p.terminer(d(6, 2), contrat, d(6, 30), "Mutation", "mairie")
    p.embaucher(d(6, 3), "personnes-2", "t", "Agent", d(7), noa, "mairie", poste=poste)


def test_leave_in_a_private_body():
    p, lou = equipe(debut=d(1))
    assert p.solde_conges(lou, d(5, 31)) == 13  # five months: 12.5 rounded up
    assert p.jours_de_conge(lou, d(8, 3), d(8, 9)) == 6  # every day but Sunday
    code = p.demander_conge(d(6, 2), lou, d(8, 3), d(8, 9), "personnes-1")
    with pytest.raises(Irregularite, match="propre congé"):
        p.repondre_conge(d(6, 3), code, True, "personnes-1")
    p.repondre_conge(d(6, 3), code, False, "bureau", "Service fermé")
    assert p.solde_conges(lou, d(6, 3)) == 13
    code = p.demander_conge(d(6, 4), lou, d(8, 3), d(8, 9), "personnes-1")
    p.repondre_conge(d(6, 5), code, True, "bureau")
    assert p.solde_conges(lou, d(6, 5)) == 7
    with pytest.raises(Irregularite, match="disponibles"):
        p.demander_conge(d(6, 6), lou, d(8, 10), d(8, 31), "personnes-1")
    with pytest.raises(Irregularite, match="autre congé"):
        p.demander_conge(d(6, 6), lou, d(8, 5), d(8, 5), "personnes-1")
    # What was earned by May is lost after the next May; the twelve months since give 30 days.
    assert p.solde_conges(lou, d(5, 31, 2027)) == 7 + 30 and p.solde_conges(lou, d(6, 1, 2027)) == 30


def test_leave_in_a_municipality():
    p, _ = commune()
    noa, sacha = p.contrats
    assert p.solde_conges(noa, d(6, 1)) == Decimal(15)  # 25 days a year, seven months: 14.58
    assert p.solde_conges(sacha, d(6, 15)) == Decimal("8.5")  # three days a week, 15 days a year
    p.demander_conge(d(6, 26), noa, d(7, 13), d(7, 17), "personnes-noa")
    assert p.solde_conges(noa, d(7, 20)) == 10 and p.solde_conges(noa, d(1, 1, 2027)) == 25


def livre(regles="fr-association", budget=None):
    c = Comptes(lire_regles(regles), "fr/essai")
    c.ouvrir(d(1), d(12, 31), "bureau")
    return c


def test_the_payroll_in_the_books():
    p, comptes, _, _ = association()
    faits = [b for x in p.dossiers.values() for b in x.bulletins.values()]
    frais = 2_500
    assert comptes.solde("64") + comptes.solde("63") + comptes.solde("625") == sum(b["cout"] for b in faits)
    assert comptes.solde("641") == sum(b["brut"] for b in faits) and comptes.solde("625") == frais
    assert [comptes.solde(c) for c in ("421", "431", "437", "4421")] == [0] * 4  # all paid
    assert "personnes-lou" not in str(comptes.entrees) and "Lou" not in str(comptes.entrees)
    with pytest.raises(Irregularite, match="déjà dans les comptes"):
        p.comptabiliser(comptes, d(10), d(11, 10), "tresorerie")


def test_a_payroll_beyond_the_credits_enters_nothing():
    p, _ = commune()
    comptes = livre("fr-commune-m57")
    comptes.voter(2026, d(3), [("depense", "6411", 2000), ("recette", "73111", 2000)], "DEL-1", "mairie")
    avant, notes = comptes.tete, p.tete
    with pytest.raises(Irregularite, match="012"):
        p.comptabiliser(comptes, d(6), d(6, 30), "mairie")
    assert (comptes.tete, p.tete) == (avant, notes)
    comptes.modifier(2026, d(6, 30), [("depense", "6411", 3000), ("recette", "73111", 3000)], "DEL-2", "mairie")
    numeros = p.comptabiliser(comptes, d(6), d(6, 30), "mairie")
    assert sum(comptes.factures[n].montant for n in numeros) == 273_530 + 68_379
    assert comptes.factures[numeros[0]].tiers == "personnel" and comptes.factures[numeros[1]].echeance == d(7, 15)


def test_the_tax_on_wages():
    p, lou = equipe(salaire_base=12000, debut=d(1))
    for mois in range(1, 13):
        p.payer(d(mois, 28), d(mois), "bureau", taux={lou: "10"})
    # By hand: 9,229 at 4.25 %, 9,194 at 8.5 %, the rest of 144,000 at 13.6 %, less 24,256.
    brute = 9229 * 0.0425 + 9194 * 0.085 + (144000 - 18423) * 0.136
    assert p.annuelles(2026) == [("Taxe sur les salaires", "tresor", max(0, round(brute) - 24256) * 100)]
    q, _ = equipe(salaire_base=20000, debut=d(1))
    for mois in range(1, 13):
        q.payer(d(mois, 28), d(mois), "bureau", taux={"contrat-1": "10"})
    assert q.annuelles(2026)[0][2] == (round(9229 * 0.0425 + 9194 * 0.085 + (240000 - 18423) * 0.136) - 24256) * 100 > 0


def test_a_file_keeps_everything_but_what_was_erased(tmp_path):
    p, lou = equipe()
    p.payer(d(6, 30), d(6), "bureau", taux={lou: "12.5"})
    p.demander_conge(d(7, 1), lou, d(7, 6), d(7, 7), "personnes-1")
    p.terminer(d(7, 2), lou, d(7, 31), "Départ", "bureau")

    def relire():
        p.ecrire(tmp_path / "personnel.json")
        q = Personnel({"asso": ASSO}, PETIT)
        q.relire(tmp_path / "personnel.json")
        return q

    q = relire()
    assert (q.contrats, q.conges, q.dossiers, q.tete) == (p.contrats, p.conges, p.dossiers, p.tete)
    texte = (tmp_path / "personnel.json").read_text(encoding="utf-8")
    (tmp_path / "personnel.json").write_text(texte.replace('"brut": 260000', '"brut": 270000'), encoding="utf-8")
    with pytest.raises(Irregularite, match="contenu a été modifié"):
        Personnel({"asso": ASSO}, PETIT).relire(tmp_path / "personnel.json")
    with pytest.raises(Irregularite, match="encore à conserver"):
        p.effacer(d(7, 31, 2031), lou, "bureau")
    p.effacer(d(8, 1, 2031), lou, "bureau")
    q = relire()
    assert q.verifier() == [] and not q.contrats and not q.conges and "12.5" not in (tmp_path / "personnel.json").read_text()


def test_rights():
    p = Personnel({"asso": ASSO}, PETIT, autorise=lambda qui, geste, jour: geste == "demander" or qui == "bureau")
    with pytest.raises(Irregularite, match="recruter"):
        p.embaucher(d(6), "personnes-1", "asso", "x", d(6), {"salaire_base": 2000}, "personnes-1")
    lou = p.embaucher(d(6), "personnes-1", "asso", "x", d(6), {"salaire_base": 2000}, "bureau")
    p.demander_conge(d(7, 6), lou, d(7, 6), d(7, 7), "personnes-1")
    with pytest.raises(Irregularite, match="établir la paie"):
        p.payer(d(7, 6), d(6), "personnes-1")


# --- Goods


def test_loss_of_value_adds_up_to_the_price():
    p, comptes = Patrimoine(lire_regles_patrimoine("fr-association")), livre()
    p.entrer(d(4), comptes, "Ordinateur", "informatique", "Local", "1000.01", "bureau")
    p.entrer(d(4), comptes, "Table", "mobilier", "Local", 300, "bureau")
    for annee in range(2026, 2030):
        if annee > 2026:
            comptes.ouvrir(d(1, annee=annee), d(12, 31, annee), "bureau", inscrit_le=d(12, 31, annee - 1))
        p.amortir(comptes, d(12, 31, annee), "bureau")
        assert p.amortir(comptes, d(12, 31, annee), "bureau") is None  # twice enters nothing more
    assert comptes.solde("28183", 2026) == -(100_001 * 275 // 1096)
    assert comptes.solde("28183") == -100_001 and comptes.solde("6811") == 100_001 - comptes.solde("28184")


def test_a_good_that_leaves():
    p, comptes = Patrimoine(lire_regles_patrimoine("fr-association")), livre()
    f = comptes.ordonner(d(1), "depense", "2183", 1096, "boutique", "Ordinateur", "F-1", "bureau")
    code = p.entrer(d(1), comptes, "Ordinateur", "informatique", "Local", 1096, "bureau")
    p.sortir(d(7, 1), comptes, code, "Volé", "bureau")
    assert comptes.solde("2183") == comptes.solde("28183") == 0 and comptes.solde("6811") == 18_200
    assert comptes.solde("675") == 109_600 - 18_200 and comptes.factures[f].reste == 109_600
    assert p.presents(d(7, 1)) == [] and p.amortir(comptes, d(12, 31), "bureau") is None


def test_a_municipality_keeps_its_budget_balanced():
    p, comptes = Patrimoine(lire_regles_patrimoine("fr-commune-m57")), livre("fr-commune-m57")
    code = p.entrer(d(1), comptes, "Ordinateur", "informatique", "Mairie", 1096, "mairie")
    lignes = [
        ("depense", "6811", 400, "042"),
        ("recette", "73111", 400),
        ("recette", "28183", 400, "040"),
        ("depense", "2183", 400),
    ]
    comptes.voter(2026, d(3), lignes, "DEL-1", "mairie")
    p.amortir(comptes, d(12, 31), "mairie")
    assert comptes.exercice(2026).execute[("depense", "042", "6811")] == 36_500
    with pytest.raises(Irregularite, match="n'est pas couverte"):
        p.sortir(d(12, 31), comptes, code, "Vendu", "mairie")


def test_checks_and_inventory(tmp_path):
    p, comptes = Patrimoine(lire_regles_patrimoine("fr-commune-m57")), livre("fr-commune-m57")
    ecole = p.entrer(d(1), comptes, "École", "batiment", "Rue des Lilas", 200_000, "mairie")
    banc = p.entrer(d(1), comptes, "Banc", "mobilier", "Place", 300, "mairie")
    assert p.a_faire(d(6)) == []
    assert p.a_faire(d(12))[0][1] == "Chaudière : École, Rue des Lilas" and len(p.a_faire(d(12))) == 4
    p.controler(d(12), ecole, "Chaudière", "Conforme", "mairie")
    assert len(p.a_faire(d(12))) == 3
    with pytest.raises(Irregularite, match="Contrôle inconnu"):
        p.controler(d(12), banc, "Chaudière", "Conforme", "mairie")
    assert p.inventorier(d(12, 2), [ecole], "mairie") == [banc]
    p.ecrire(tmp_path / "p.json")
    q = Patrimoine(p.regles)
    q.relire(tmp_path / "p.json")
    assert (q.biens, q.inventaires) == (p.biens, p.inventaires)


# --- Letters


def test_letters():
    c = Courrier(Delai(mois=2), Delai(mois=24))
    un = c.recevoir(d(6, 4), "personnes-1", "Trou dans la rue", "Accueil", "mairie")
    deux = c.recevoir(d(6, 4), "prefecture", "Contrôle", "Direction", "mairie", delai=Delai(jours=15))
    c.recevoir(d(6, 4), "boutique", "Catalogue", "Accueil", "mairie", sans_reponse=True)
    c.confier(d(6, 5), un, "Voirie", "mairie")
    assert c.a_faire(d(6, 5)) == [
        (d(6, 19), f"Répondre au courrier {deux} (Direction)"), (d(8, 4), f"Répondre au courrier {un} (Voirie)"),
    ]  # fmt: skip
    c.repondre(d(6, 10), un, "D-12", "mairie")
    assert len(c.a_faire(d(6, 10), "Voirie")) == 0 and "Trou" not in str(c.journal)
    c.effacer(d(6, 11, 2028), un, "mairie")
    assert c.verifier() == [] and "Trou" not in str(c.contenus)


def test_the_examples_read_well(capsys):
    assert lancer_agents([]) == 0
    page = capsys.readouterr().out
    assert "**Net à payer : 1 398,46 €**" in page and "personnes-" not in page


def test_a_hundred_people_are_paid_quickly():
    p = Personnel({"asso": ASSO}, PETIT)
    for i in range(100):
        p.embaucher(d(6), f"personnes-{i}", "asso", "Accueil", d(6), {"salaire_base": 2000 + i}, "bureau")
    assert len(p.payer(d(6, 30), d(6), "bureau")) == 100 and p.a_faire(d(6, 30) + timedelta(days=1))[0][0] == d(7, 31)
