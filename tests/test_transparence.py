from dataclasses import replace
from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite
from modules.transparence.commande import EXEMPLE, JOUR_EXEMPLE, lancer_transparence
from modules.transparence.controles import ABSENCE, CONFLIT, DISCORDANCE, RETARD, SANS_AVIS, Controle, empreinte, publier
from modules.transparence.registre import (
    AUTRE,
    Action,
    Cadeau,
    Decision,
    Declaration,
    Interet,
    Organisme,
    Reconversion,
    Registre,
    Rencontre,
    Representant,
    Responsable,
    lire_registre,
)
from modules.transparence.regles import ReglesTransparence, lire_regles_transparence

DOSSIER = RACINE / "regles" / "transparence"
FR = lire_regles_transparence(DOSSIER / "fr-gouvernement.toml")
ENTREE = date(2030, 1, 10)


def registre(**k):
    base = {
        "organismes": {c: Organisme(c, c.upper(), s) for c, s in (("x", "énergie"), ("y", "énergie"), ("z", "santé"))},
        "responsables": {
            "a": Responsable("a", "Personne A", "ministre", ENTREE),
            "b": Responsable("b", "Personne B", "ministre", ENTREE),
        },
        "declarations": (Declaration("a", ENTREE), Declaration("b", ENTREE)),
    }
    return Registre("Essai", "Inventé", **(base | k))


def genres(liste):
    return [(s.genre, s.qui) for s in liste]


@pytest.mark.parametrize("chemin", sorted(DOSSIER.glob("*.toml")), ids=lambda c: c.stem)
def test_every_rule_file_reads_the_example(chemin):
    assert Controle(lire_registre(EXEMPLE), lire_regles_transparence(chemin), JOUR_EXEMPLE).tout()


def test_rules_that_ask_for_nothing_find_only_conflicts():
    c = Controle(lire_registre(EXEMPLE), ReglesTransparence("x", "y"), JOUR_EXEMPLE)
    assert {s.genre for s in c.tout()} == {CONFLIT}


def test_a_declaration_is_missing_only_after_its_last_day():
    r = registre(declarations=(Declaration("a", ENTREE), Declaration("b", date(2030, 3, 11))))
    assert Controle(r, FR, date(2030, 3, 10)).declarations() == []
    assert genres(Controle(replace(r, declarations=r.declarations[:1]), FR, date(2030, 3, 11)).declarations()) == [(ABSENCE, "b")]
    retard = Controle(r, FR, date(2031, 1, 1)).declarations()
    assert genres(retard) == [(RETARD, "b")] and "1 jours" in retard[0].quoi and retard[0].jour == date(2030, 3, 10)


def test_leaving_office_asks_for_another_declaration():
    parti = {"a": Responsable("a", "Personne A", "ministre", ENTREE, date(2031, 1, 1))}
    r = registre(responsables=parti, declarations=(Declaration("a", ENTREE),))
    assert genres(Controle(r, FR, date(2031, 3, 2)).declarations()) == [(ABSENCE, "a")]
    fait = replace(r, declarations=(*r.declarations, Declaration("a", date(2031, 1, 1))))
    assert Controle(fait, FR, date(2032, 1, 1)).declarations() == []


def test_what_starts_in_office_has_its_own_time_limit_and_what_ended_long_ago_none():
    def interet(debut, fin=None, declare=None):
        return registre(interets=(Interet("a", "x", "conseil", debut, fin, declare),))

    nouveau = interet(date(2030, 6, 1))
    assert Controle(nouveau, FR, date(2030, 7, 1)).declarations() == []
    assert genres(Controle(nouveau, FR, date(2030, 7, 2)).declarations()) == [(ABSENCE, "a")]
    assert genres(Controle(interet(date(2020, 1, 1), date(2025, 1, 11)), FR, date(2031, 1, 1)).declarations()) == [(ABSENCE, "a")]
    assert Controle(interet(date(2020, 1, 1), date(2025, 1, 10)), FR, date(2031, 1, 1)).declarations() == []


def test_a_gift_counts_from_its_threshold():
    regles = ReglesTransparence("x", "y", cadeau_seuil=50, cadeau=Delai(mois=1))
    r = registre(cadeaux=tuple(Cadeau("a", "x", ENTREE, v, "Livre") for v in (49, 50)))
    assert genres(Controle(r, regles, date(2030, 3, 1)).declarations()) == [(ABSENCE, "a")]


def test_a_new_job_needs_clearing_first_for_three_years():
    parti = {"a": Responsable("a", "Personne A", "ministre", ENTREE, date(2031, 1, 1))}

    def signale(jour, avis=None):
        r = registre(responsables=parti, declarations=(), reconversions=(Reconversion("a", "x", jour, avis),))
        return genres(Controle(r, FR, date(2040, 1, 1)).reconversions())

    assert signale(date(2033, 12, 31)) == [(SANS_AVIS, "a")] and signale(date(2034, 1, 1)) == []
    assert signale(date(2032, 1, 1), date(2031, 12, 1)) == [] and signale(date(2032, 1, 1), date(2032, 1, 2)) == [
        (SANS_AVIS, "a")
    ]


def test_a_conflict_comes_from_the_body_or_its_sector_and_fades():
    jour = date(2030, 9, 1)
    d = {"loi": Decision("loi", "Loi", jour, ("x",), ("énergie",), ("a", "b"))}

    def lies(*interets):
        return Controle(registre(decisions=d, interets=interets), FR, date(2031, 1, 1)).a_deporter("loi")

    debut = date(2020, 1, 1)
    assert lies(Interet("a", "x", "emploi", debut), Interet("b", "z", "emploi", debut)) == ["a"]
    assert lies(Interet("a", "y", "emploi", debut)) == ["a"]  # same sector
    assert lies(Interet("a", "x", "emploi", debut, date(2025, 9, 1))) == []  # over five years ago
    assert lies(Interet("a", "x", "emploi", debut, date(2025, 9, 2))) == ["a"]
    assert lies(Interet("a", "x", "emploi", date(2030, 9, 2))) == []  # not yet
    c = Controle(registre(decisions=d, interets=(Interet("a", "x", "emploi", debut),)), FR, jour)
    assert "non déclaré ce jour-là" in c.conflits()[0].quoi


def visites(*jours, **k):
    return tuple(Action("x", "a", j, "Objet", **k) for j in jours)


def test_registration_starts_at_the_tenth_contact_within_a_year():
    neuf = [date(2030, m, 1) for m in range(2, 11)]
    assert Controle(registre(actions=visites(*neuf)), FR, date(2032, 1, 1)).doit_s_inscrire_le("x") is None
    dix = visites(*neuf, date(2031, 1, 31))
    c = Controle(registre(actions=dix), FR, date(2031, 3, 31))
    assert c.doit_s_inscrire_le("x") == date(2031, 1, 31) and c.representants() == []
    assert genres(Controle(registre(actions=dix), FR, date(2031, 4, 1)).representants()) == [(ABSENCE, "x")]
    etale = visites(*neuf, date(2031, 2, 1))  # the first is a full year old
    assert Controle(registre(actions=etale), FR, date(2032, 1, 1)).doit_s_inscrire_le("x") is None
    invite = visites(*neuf, date(2031, 1, 31), initiative=AUTRE)  # asked to come
    assert Controle(registre(actions=invite), FR, date(2032, 1, 1)).doit_s_inscrire_le("x") is None


def test_reports_follow_the_country_s_own_periods():
    us = lire_regles_transparence(DOSSIER / "us-lobbying-federal.toml")
    r = registre(actions=visites(date(2030, 2, 1), date(2030, 5, 1)), representants=(Representant("x", date(2030, 2, 1)),))
    limites = [s.jour for s in Controle(r, us, date(2031, 1, 1)).representants()]
    assert limites == [date(2030, 4, 22), date(2030, 7, 22)]  # the 20th falls on a Saturday both times


def test_both_sides_are_paired_once_and_differences_wait_for_the_time_limit():
    ue = replace(FR, seuil_actions=1, publication_rencontre=Delai(jours=14))
    vues = (Rencontre("a", "x", date(2030, 3, 1), "Objet", publiee_le=date(2030, 3, 2)),
            Rencontre("a", "x", date(2030, 6, 1), "Objet", publiee_le=date(2030, 6, 2)))  # fmt: skip
    dites = visites(date(2030, 3, 2), date(2030, 3, 3), declaree_le=date(2030, 3, 5))
    c = Controle(registre(rencontres=vues, actions=dites), ue, date(2030, 7, 1))
    paires, agenda, visiteurs = c.apparier()
    assert [(x.jour.day, a.jour.day) for x, a in paires] == [(1, 2)] and len(agenda) == len(visiteurs) == 1
    assert genres(c.discordances()) == [(DISCORDANCE, "a")]  # the visitor's report is not due yet
    assert (DISCORDANCE, "x") in genres(Controle(c.r, ue, date(2031, 4, 1)).discordances())


def test_the_footprint_of_a_text_counts_each_meeting_once():
    c = Controle(lire_registre(EXEMPLE), FR, JOUR_EXEMPLE)
    e = empreinte(c, "eclairage")
    assert e.par_organisme == {"bougies": 11, "lampes": 11} and e.concernes_absents == ("veilleurs",)
    assert e.caches == 10  # the diary shows one of the eleven


def test_what_is_private_stays_private():
    r = registre(interets=(Interet("a", "x", "proche", ENTREE, declare_le=ENTREE, tiers="Personne D", adresse="1 rue Inventée"),
                           Interet("a", "y", "conseil", ENTREE)))  # fmt: skip
    (ligne,) = publier(r, FR, date(2030, 2, 1))
    assert ligne["tiers"] == ligne["adresse"] == "non publié" and "Personne D" not in str(ligne)
    with pytest.raises(ValueError, match="unknown fields"):
        publier(r, replace(FR, masquer=("adress",)), date(2030, 2, 1))


def test_a_register_with_an_unknown_name_is_refused():
    with pytest.raises(Irregularite, match="inconnu"):
        registre(interets=(Interet("a", "w", "emploi", ENTREE),))
    with pytest.raises(ValueError, match="kind of interest"):
        Interet("a", "x", "emplois", ENTREE)


@pytest.mark.parametrize(
    "options, code",
    [([], 0), (["texte=eclairage"], 0), (["publier"], 0), (["texte=absent"], 2), (["registre=absent.toml"], 2), (["x"], 2)],
)
def test_the_command_answers(options, code, capsys):
    assert lancer_transparence(options) == code and capsys.readouterr().out
