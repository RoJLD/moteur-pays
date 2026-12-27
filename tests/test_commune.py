"""A municipality: who decides, when a decision counts, what it changes, and what the registers and services refuse."""

import copy
import shutil
from datetime import date

import pytest

from modules.commune.commune import Commune, lire_commune
from modules.commune.etat_civil import EtatCivil, lire_regles_etat_civil
from modules.commune.exemple import (
    BUDGET,
    COMPTABLE,
    CONSEIL,
    ELUS,
    MAIRE,
    SECRETAIRE,
    installer,
    lancer_commune,
    premiere_annee,
    rendre_executoires,
    tenir,
)
from modules.commune.regles import REGLES, lire_regles_commune
from modules.commune.services import Services, lire_regles_services
from modules.comptabilite.regles import lire_regles
from modules.reglement import Irregularite

DEPART = installer()
ANNEE, _ = premiere_annee()
NAISSANCE = {"nom": "Essai", "prenoms": "Ariel", "sexe": "masculin", "heure": "08:30", "lieu": "Ici"}


def d(mois, jour=1, annee=2026):
    return date(annee, mois, jour)


@pytest.fixture
def commune():
    return copy.deepcopy(DEPART)


@pytest.fixture
def annee():
    return copy.deepcopy(ANNEE)


def point(genre, code="p", **autres):
    return {"code": code, "genre": genre, "objet": f"Objet {code}", **autres}


def decider(c, seance, *points, avis=7, **k):
    return tenir(c, c.convoquer(date.fromordinal(seance.toordinal() - avis), seance, points, SECRETAIRE), **k)


# --- Rules


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ("sieges = 11", "siege = 11", "unknown field"),
        ('gestes = ["services"]', 'gestes = ["service"]', "unknown acts"),
        ('election = "fr-nomination-communale"', 'election = "fr-deliberation-communale"', "`election` an election"),
        ('decision = "decision" }', 'decision = "ukase" }', "not in the rules on acts"),
        ('reserve = "1068", ', "", "affectation: give"),
        ('maire = "maire"', 'maire = "comptable"', "elected offices"),
    ],
)
def test_a_file_that_makes_no_sense_is_refused(tmp_path, avant, apres, attendu):
    texte = (REGLES / "communes" / "exemple-fr-commune.toml").read_text(encoding="utf-8")
    assert avant in texte
    (tmp_path / "c.toml").write_text(texte.replace(avant, apres, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_regles_commune(tmp_path / "c.toml")


# --- The council


def test_the_first_sitting_elects_the_mayor_under_the_oldest(commune):
    pv = commune.etat.reunions["CM-2026-03-27"].pv
    assert "elu-04 prend la présidence" in pv["incidents"]
    assert commune.maire(d(3, 27)) == MAIRE and commune.maire(d(3, 26)) is None
    assert commune.en_place("adjoint", d(3, 27)) == ["elu-02", "elu-07"]
    assert not commune.actes.actes()  # the minutes of an election stand by themselves


def test_a_tie_goes_to_the_oldest(commune):
    code = commune.convoquer(d(5, 4), d(5, 11), [point("election_maire")], SECRETAIRE)
    s = commune.ouvrir_seance(code)
    assert s.president == "elu-01"
    s.arriver(*CONSEIL)
    ages = commune.departage(jour=d(5, 11))
    bulletins = {m: "elu-09" if i < 5 else "elu-03" if i < 10 else None for i, m in enumerate(CONSEIL)}
    for tour in (1, 2, 3):
        resultat = s.voter("p", bulletins, tour=tour, apport=ages)
    assert resultat.issue == "elu-03"
    commune.conclure(d(5, 11), code, s.lever(), SECRETAIRE)
    # A new mayor means new deputies, and new delegations.
    assert commune.maire(d(5, 11)) == "elu-03" and commune.en_place("adjoint", d(5, 11)) == []
    assert (None, "Élire les adjoints") in commune.a_faire(d(5, 12))


def test_a_tie_between_lists_goes_to_the_oldest_list(commune):
    assert commune.departage({"A": ["elu-10", "elu-02"], "B": ["elu-05", "elu-06"]}).ordre == ("B", "A")


def test_deputies_are_limited_and_named(commune):
    with pytest.raises(Irregularite, match="de 1 à 3 adjoints"):
        commune.convoquer(d(5, 4), d(5, 11), [point("election_adjoints", nombre=4)], SECRETAIRE)
    code = commune.convoquer(d(5, 4), d(5, 11), [point("election_adjoints", nombre=2)], SECRETAIRE)
    s = commune.ouvrir_seance(code)
    s.arriver(*CONSEIL)
    s.voter("p", dict.fromkeys(CONSEIL, "A"))
    pv = s.lever()
    with pytest.raises(Irregularite, match="les 2 noms"):
        commune.conclure(d(5, 11), code, pv, SECRETAIRE, {"p": {"A": ["elu-01"]}})
    with pytest.raises(Irregularite, match="Ne siègent pas"):
        commune.conclure(d(5, 11), code, pv, SECRETAIRE, {"p": {"A": ["elu-01", "personne"]}})
    assert commune.en_place("adjoint", d(5, 11)) == ["elu-02", "elu-07"]


def test_a_seat_left_goes_to_the_next(commune):
    commune.cesser(d(4, 1), "elu-02", "Démission", MAIRE, ("elu-12", "Robin Exemple", d(1, 1, 1990)))
    assert "elu-02" not in commune.conseil(d(4, 1)) and commune.conseil(d(4, 1))[-1] == "elu-12"
    assert commune.en_place("adjoint", d(4, 1)) == ["elu-07"]
    with pytest.raises(Irregularite, match="ne siège pas"):
        commune.cesser(d(4, 2), "elu-02", "Démission", MAIRE)


def test_the_outgoing_mayor_stays_until_the_next_one(commune):
    commune.installer(d(6, 1), {"x": ("Nouveau Exemple", d(1, 1, 1970)), "y": ("Autre Exemple", d(1, 1, 1960))}, SECRETAIRE)
    assert commune.maire(d(6, 1)) == MAIRE and (None, "Élire le maire") in commune.a_faire(d(6, 1))
    code = commune.convoquer(d(6, 1), d(6, 8), [point("election_maire")], MAIRE)
    assert commune.ouvrir_seance(code).president == "y"


def test_too_many_councillors(commune):
    c = Commune(commune.regles, "fr/essai")
    with pytest.raises(Irregularite, match="11 sièges"):
        c.installer(d(3, 23), {f"e{i}": ("X", d(1)) for i in range(12)}, "a", {"secretariat": ["a"]})
    with pytest.raises(Irregularite, match="pouvoir convoquer"):
        c.installer(d(3, 23), ELUS, "a", {"comptable": ["a"]})
    with pytest.raises(Irregularite, match="revient à un élu"):
        c.installer(d(3, 23), ELUS, "a", {"maire": ["a"]})
    assert c.journal == [] and c.etat.mandats == []


# --- Who may do what


def test_each_function_gives_its_own_rights(commune):
    with pytest.raises(Irregularite, match="ne permet pas de convoquer"):
        commune.convoquer(d(4, 1), d(4, 10), [point("discussion")], "elu-05")
    with pytest.raises(Irregularite, match="ne permet pas de prendre un arrêté"):
        commune.decider(d(4, 1), "Stationnement", ["Interdit."], SECRETAIRE)
    commune.habiliter(d(4, 1), "agent-3", "animation", MAIRE)
    assert commune.peut("agent-3", "services", d(4, 1)) and not commune.peut("agent-3", "facturer", d(4, 1))
    commune.habiliter(d(4, 2), "agent-3", "animation", MAIRE, retirer=True)
    assert not commune.peut("agent-3", "services", d(4, 2))
    with pytest.raises(Irregularite, match="revient à un élu"):
        commune.habiliter(d(4, 2), "agent-3", "maire", MAIRE)
    # The right used inside a block does not stay open after it.
    with pytest.raises(Irregularite, match="ne le permet pas : tenir l'état civil"):
        commune.etat_civil.dresser(d(4, 2), "naissance", NAISSANCE | {"naissance": d(4, 1)}, "agent-3")


def test_whoever_pays_the_bills_does_not_set_wages(annee):
    assert annee.peut(COMPTABLE, "payer", d(10)) and not annee.peut(COMPTABLE, "etablir_paie", d(10))
    with pytest.raises(Irregularite, match="établir la paie"):
        annee.payer_agents(d(10), d(7), COMPTABLE)
    with pytest.raises(Irregularite, match="établir la paie"):
        annee.personnel.payer(d(10), d(7), COMPTABLE)
    # Someone employed here asks for their own leave, nobody else does.
    contrat = next(iter(annee.personnel.contrats))
    annee.personnel.demander_conge(d(10), contrat, d(10, 12), d(10, 12), "agent-voirie")
    with pytest.raises(Irregularite, match="demander un congé"):
        annee.personnel.demander_conge(d(10), contrat, d(10, 14), d(10, 14), COMPTABLE)


# --- From the vote to the effect


def test_nothing_changes_before_the_act_is_binding(commune):
    numeros = decider(commune, d(4, 10), point("budget", annee=2026, lignes=BUDGET))
    n = numeros["p"]
    assert n == "DEL-2026-001" and commune.comptes.exercices[2026].vote is None
    commune.accomplir(d(4, 13), n, "publication", SECRETAIRE)
    with pytest.raises(Irregularite, match="pas encore exécutoire"):
        commune.executer(d(4, 13), n, SECRETAIRE)
    assert (None, f"{n} : transmission à faire") in commune.a_faire(d(4, 13))
    assert commune.accomplir(d(4, 15), n, "transmission", SECRETAIRE) == d(4, 15)
    assert (None, f"Exécuter {n}, Objet p") in commune.a_faire(d(4, 15))
    assert commune.executer(d(4, 15), n, SECRETAIRE) == "Budget 2026 inscrit"
    assert commune.comptes.exercices[2026].vote == d(4, 10)
    with pytest.raises(Irregularite, match="déjà fait"):
        commune.executer(d(4, 15), n, SECRETAIRE)


def test_a_cancelled_act_has_no_effect(commune):
    n = decider(commune, d(4, 10), point("budget", annee=2026, lignes=BUDGET))["p"]
    for f in ("publication", "transmission"):
        commune.accomplir(d(4, 15), n, f, SECRETAIRE)
    commune.annuler(d(4, 16), n, "Annulée par le tribunal", SECRETAIRE)
    with pytest.raises(Irregularite, match="rien à exécuter"):
        commune.executer(d(4, 17), n, SECRETAIRE)


def test_a_decision_that_cannot_work_is_refused_at_the_notice(commune):
    bancal = [x for x in BUDGET if x[1] != "7411"]
    for p, attendu in (
        (point("budget", annee=2026, lignes=bancal), "il manque 60 000,00 € de recettes"),
        (point("subvention", tiers="Club", montant=100), "budget|crédit"),
        (point("tarifs", service="piscine", tranches=[[0, 1]], depuis=d(9)), "Service inconnu"),
        (point("delegations", accordees={"marches": None}), "indiquer un plafond"),
        (point("delegations", accordees={"tout": None}), "ne prévoient pas"),
        (point("budget", annee=2026), "il manque lignes"),
        (point("fantaisie"), "Genre de point inconnu"),
    ):
        with pytest.raises(Irregularite, match=attendu):
            commune.convoquer(d(4, 1), d(4, 10), [p], SECRETAIRE)
    with pytest.raises(Irregularite, match="trop tard"):
        commune.convoquer(d(4, 8), d(4, 10), [point("discussion")], SECRETAIRE)
    # A grant in the same sitting as the budget that pays for it is fine.
    commune.convoquer(
        d(4, 1), d(4, 10),
        [point("budget", annee=2026, lignes=BUDGET), point("subvention", "q", tiers="Club", montant=100)], SECRETAIRE,
    )  # fmt: skip


def test_a_rejected_item_makes_no_act(commune):
    assert decider(commune, d(4, 10), point("deliberation", texte=["Oui."]), contre={"p": 8}) == {}
    assert not commune.actes.actes()


def test_an_interested_councillor_stays_out(commune):
    code = commune.convoquer(d(4, 1), d(4, 10), [point("deliberation", texte=["Oui."], retraits=["elu-09"])], SECRETAIRE)
    s = commune.ouvrir_seance(code)
    s.arriver(*CONSEIL)
    s.voter("p", dict.fromkeys(CONSEIL, "pour"))
    with pytest.raises(Irregularite, match="doivent se retirer du vote, Andrea Exemple"):
        commune.conclure(d(4, 10), code, s.lever(), SECRETAIRE)


def test_altered_minutes_are_refused(commune):
    code = commune.convoquer(d(4, 1), d(4, 10), [point("deliberation", texte=["Oui."])], SECRETAIRE)
    s = commune.ouvrir_seance(code)
    s.arriver(*CONSEIL)
    s.voter("p", dict.fromkeys(CONSEIL, "contre"))
    pv = s.lever()
    pv["points"][0]["issue"] = "adopté"
    with pytest.raises(Irregularite, match="modifié depuis la fin"):
        commune.conclure(d(4, 10), code, pv, SECRETAIRE)


def test_accounts_are_approved_without_the_mayor_and_close_the_year(annee):
    c = annee
    points = [point("comptes", annee=2026)]
    with pytest.raises(Irregularite, match="une fois terminé"):
        c.convoquer(d(10, 1), d(10, 9), points, SECRETAIRE)
    for f in [f for f in c.comptes.factures.values() if f.sens == "recette"]:
        c.comptes.regler(d(10, 20), f.numero, "515", COMPTABLE)
    resultat = c.comptes.resultat(2026)
    code = c.convoquer(d(3, 1, 2027), d(3, 12, 2027), points, SECRETAIRE)
    s = c.ouvrir_seance(code)
    s.arriver(*CONSEIL)
    s.voter("p", dict.fromkeys(CONSEIL, "pour"))
    with pytest.raises(Irregularite, match="se retirer du vote, Camille Exemple"):
        c.conclure(d(3, 12, 2027), code, s.lever(), SECRETAIRE)
    n = tenir(c, code)["p"]
    assert "Rien à affecter" not in str(c.actes.actes()[n]["texte"])
    assert rendre_executoires(c, d(3, 15, 2027), [n]) == ["Exercice 2026 clos, résultat affecté"]
    assert c.comptes.exercices[2026].clos and 2027 in c.comptes.exercices
    assert resultat < 0 and c.comptes.solde("119", 2027) + c.comptes.solde("119", 2026) == -resultat


def test_accounts_that_moved_since_the_vote_go_back_to_the_council(annee):
    c = annee
    n = decider(c, d(3, 12, 2027), point("comptes", annee=2026), avis=11)["p"]
    for f in ("publication", "transmission"):
        c.accomplir(d(3, 15, 2027), n, f, SECRETAIRE)
    c.comptes.ordonner(d(12, 31), "depense", "60612", 50, "x", "Oubli", "F", MAIRE, inscrit_le=d(3, 16, 2027))
    with pytest.raises(Irregularite, match="a changé depuis"):
        c.executer(d(3, 16, 2027), n, SECRETAIRE)


# --- What the mayor decides alone


def test_delegations_bound_what_the_mayor_decides(annee):
    c = annee
    n = c.decider(d(10, 1), "Marché de voirie", ["Le marché est signé."], MAIRE, "marches", 30000)
    assert n == "DEC-2026-002" and c.actes.actes()[n]["signataire"] == "Camille Exemple"
    for args, attendu in (
        (("marches", 40001), "le conseil décide"),
        (("marches", None), "Indiquer le montant"),
        (("dons", None), "pas délégué ce pouvoir"),
    ):
        with pytest.raises(Irregularite, match=attendu):
            c.decider(d(10, 1), "Essai", ["x"], MAIRE, *args)
    assert c.decider(d(10, 2), "Stationnement", ["Interdit rue Haute."], MAIRE) == "ARR-2026-001"
    assert any("2 décision(s)" in t for _, t in c.a_faire(d(10, 2)))
    decider(c, d(10, 15), point("compte_rendu"))
    assert not any("décision(s)" in t for _, t in c.a_faire(d(10, 16)))


# --- Keeping


def test_it_comes_back_whole_and_shows_what_was_altered(annee, tmp_path):
    c = annee
    c.ecrire(tmp_path / "a")
    relu = lire_commune(tmp_path / "a", c.regles, c.institution, c.personnel.employeur)
    assert relu.etat == c.etat and relu.verifier(c.tete) == []
    assert relu.comptes.mouvements == c.comptes.mouvements and relu.services.familles == c.services.familles
    assert relu.services.presences == c.services.presences and relu.etat_civil.actes == c.etat_civil.actes
    assert relu.personnel.dossiers == c.personnel.dossiers and relu.a_faire(d(10, 15)) == c.a_faire(d(10, 15))
    relu.decider(d(10, 16), "Essai", ["x"], MAIRE)  # rights are back too

    DEPART.ecrire(tmp_path / "vieux")
    shutil.copy(tmp_path / "vieux" / "comptes.jsonl", tmp_path / "a" / "comptes.jsonl")
    with pytest.raises(Irregularite, match="comptes : L'empreinte publiée ne figure plus"):
        lire_commune(tmp_path / "a", c.regles, c.institution)


def test_it_comes_back_before_its_first_act(tmp_path):
    c = Commune(lire_regles_commune("exemple-fr-commune"), "fr/essai")
    c.installer(d(3, 23), ELUS, SECRETAIRE, {"secretariat": [SECRETAIRE]})
    c.ecrire(tmp_path / "a")
    assert lire_commune(tmp_path / "a", c.regles, c.institution).etat == c.etat


def test_an_error_leaves_nothing_behind(annee):
    avant = (annee.tete, annee.comptes.tete, annee.personnel.tete)
    with pytest.raises(Irregularite):
        annee.payer_agents(d(10, 1), d(6), SECRETAIRE)
    assert (annee.tete, annee.comptes.tete, annee.personnel.tete) == avant


# --- Civil registers


def registres():
    return EtatCivil(lire_regles_etat_civil("fr-commune"))


def test_a_birth_is_declared_within_five_days():
    e = registres()
    # Born on a Thursday: the fifth day is a Tuesday. Born on a Monday, it is a Saturday, moved to the next open day.
    assert e.dresser(d(6, 9), "naissance", NAISSANCE | {"naissance": d(6, 4)}, "o") == "N-2026-0001"
    assert e.dresser(d(6, 15), "naissance", NAISSANCE | {"naissance": d(6, 8)}, "o") == "N-2026-0002"
    tard = NAISSANCE | {"naissance": d(6, 5)}
    with pytest.raises(Irregularite, match="Il faut un jugement"):
        e.dresser(d(6, 16), "naissance", tard, "o")
    n = e.dresser(d(9, 16), "naissance", tard, "o", jugement="TJ, 10/09/2026")
    assert "Jugement" in e.delivrer(d(9, 17), n, "interesse", "o") and "Jugement" not in e.delivrer(d(9, 17), n, None, "o", True)
    with pytest.raises(Irregularite, match="avant l'événement"):
        e.dresser(d(9, 17), "naissance", NAISSANCE | {"naissance": d(9, 18)}, "o")
    with pytest.raises(Irregularite, match="une heure comme"):
        e.dresser(d(9, 17), "naissance", NAISSANCE | {"naissance": d(9, 16), "heure": "25:00"}, "o")


def test_who_may_get_a_copy():
    e = registres()
    n = e.dresser(d(6, 9), "naissance", NAISSANCE | {"naissance": d(6, 4), "parents": "Lou et Noa Essai"}, "o")
    e.mentionner(d(7, 1), n, "Reconnaissance par Noa Essai", "Acte R-1", "o")
    assert "Lou et Noa" in e.delivrer(d(7, 2), n, "ascendant", "o")
    extrait = e.delivrer(d(7, 2), n, None, "o", extrait=True)
    assert "Lou et Noa" not in extrait and "Reconnaissance" not in extrait and "Des mentions existent" in extrait
    with pytest.raises(Irregularite, match="réservée aux proches jusqu'en 2101"):
        e.delivrer(d(7, 2), n, None, "o")
    with pytest.raises(Irregularite, match="Qualité inconnue"):
        e.delivrer(d(7, 2), n, "voisin", "o")
    mort = {"nom": "Essai", "prenoms": "Max", "deces": d(7, 1), "lieu": "Ici"}
    assert "Max" in e.delivrer(d(7, 3), e.dresser(d(7, 3), "deces", mort, "o"), None, "o")
    assert e.delivrances[n] == 2
    assert "Lou et Noa" in e.delivrer(d(1, 1, 2102), n, None, "o")


def test_a_closed_register_takes_no_more():
    e = registres()
    e.dresser(d(6, 9), "naissance", NAISSANCE | {"naissance": d(6, 4)}, "o")
    with pytest.raises(Irregularite, match="à la fin de l'année"):
        e.clore(d(7, 1), 2026, "o")
    assert e.a_faire(d(1, 4, 2027)) == [(d(12, 31), "Clore les registres de 2026")]
    assert e.clore(d(12, 31), 2026, "o") == {"naissance": 1, "mariage": 0, "deces": 0}
    with pytest.raises(Irregularite, match="sont clos"):
        e.dresser(d(12, 31), "naissance", NAISSANCE | {"naissance": d(12, 30)}, "o")
    assert e.dresser(d(1, 4, 2027), "naissance", NAISSANCE | {"naissance": d(12, 30)}, "o") == "N-2027-0001"


# --- Everyday services


@pytest.fixture
def services():
    s = Services(lire_regles_services("exemple-commune"), lire_regles("fr-commune-m57"))
    s.declarer_quotient(d(8, 1), "f1", 600, "a")
    s.inscrire(d(8, 1), "cantine", "e1", "f1", "a")
    s.inscrire(d(8, 1), "cantine", "e2", "f2", "a")
    return s


def test_a_price_follows_income_and_its_date(services):
    s = services
    assert (s.prix("cantine", "f1", d(9, 1)), s.prix("cantine", "f2", d(9, 1))) == (260, 420)  # unknown income: full price
    assert s.prix("cantine", "f1", d(9, 1, 2027)) == 420  # not told again after the review
    s.fixer(d(9, 1), "cantine", [[0, 3]], d(10, 1), "DEL-1", "a")
    assert (s.prix("cantine", "f1", d(9, 30)), s.prix("cantine", "f1", d(10, 1))) == (260, 300)
    for faux in ([[5, 1]], [[0, 1], [0, 2]], []):
        with pytest.raises(ValueError, match="index of 0"):
            s.fixer(d(9, 1), "cantine", faux, d(10, 1), "DEL-1", "a")


def test_attendance_is_taken_once_for_those_enrolled(services):
    s = services
    assert s.pointer(d(9, 1), "cantine", ["e1", "e1", "e2"], "a") == 2
    for jour, qui, attendu in (
        (d(9, 1), ["e1"], "déjà faite"),
        (d(9, 2), ["e1"], "fermé"),
        (d(9, 3), ["e3"], "Non inscrits : e3"),
        (d(9, 3), [f"x{i}" for i in range(61)], "60 places"),
    ):
        with pytest.raises(Irregularite, match=attendu):
            s.pointer(jour, "cantine", qui, "a")
    assert s.pointer(d(9, 3), "cantine", [], "a") == 0
    with pytest.raises(Irregularite, match="déjà faite"):
        s.pointer(d(9, 3), "cantine", ["e1"], "a")


def test_small_amounts_wait_for_the_next_bill(services):
    s = services
    for jour in (1, 3, 4):
        s.pointer(d(9, jour), "cantine", ["e1", "e2"], "a")
    assert s.a_facturer(d(9, 30)) == {}  # 7,80 € and 12,60 €
    for jour in (7, 8, 10):
        s.pointer(d(9, jour), "cantine", ["e1", "e2"], "a")
    s.corriger(d(9, 30), "f1", "cantine", "-2.60", "Absence justifiée", "a")
    assert s.a_facturer(d(9, 30)) == {"f2": {"7067": 2520}}


def test_a_hall_is_booked_once_and_freed_in_time(services):
    s = services
    assert s.reserver(d(9, 1), "salle", d(9, 12), "f1", "a") == 12000
    with pytest.raises(Irregularite, match="déjà réservé"):
        s.reserver(d(9, 1), "salle", d(9, 12), "f2", "a")
    s.liberer(d(9, 2), "salle", d(9, 12), "a")
    assert s.reserver(d(9, 2), "salle", d(9, 12), "f2", "a") == 12000
    assert s.a_facturer(d(9, 11)) == {}
    assert s.a_facturer(d(9, 12)) == {"f2": {"752": 12000}}
    with pytest.raises(Irregularite, match="trop tard"):
        s.liberer(d(9, 12), "salle", d(9, 12), "a")


def test_a_family_that_left_is_forgotten(services, tmp_path):
    s = services
    with pytest.raises(Irregularite, match="encore à conserver"):
        s.effacer(d(9, 1), "f1", "a")
    s.desinscrire(d(9, 1), "cantine", "e1", "a")
    assert s.a_effacer(d(9, 1, 2027)) == [] and s.a_effacer(d(9, 2, 2027)) == ["f1"]
    s.effacer(d(9, 2, 2027), "f1", "a")
    assert "f1" not in s.familles and s.verifier() == []
    s.ecrire(tmp_path / "s.json")
    assert '"quotient": 600' not in (tmp_path / "s.json").read_text(encoding="utf-8")
    relu = Services(s.regles, s.comptables)
    relu.relire(tmp_path / "s.json")
    assert relu.familles == s.familles


def test_the_example_runs(capsys):
    assert lancer_commune([]) == 0
    dit = capsys.readouterr().out
    assert "famille-1 : 35,00 €" in dit and "Budget 2026 inscrit" in dit
    with pytest.raises(SystemExit):
        lancer_commune(["x"])
