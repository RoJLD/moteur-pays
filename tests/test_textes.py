import random

import pytest

from modules.deliberation.textes import (
    INSERER,
    INSERER_ARTICLE,
    MOTS,
    REMPLACER,
    REMPLACER_ARTICLE,
    SUPPRIMER,
    SUPPRIMER_ARTICLE,
    Amendement,
    Argument,
    Operation,
    SousAmendement,
    Texte,
    amendement_depuis,
    appliquer,
    comparer,
    incompatibles,
    lire_texte,
    ordre_de_discussion,
    situer,
    souligner,
    sous_amender,
)
from modules.reglement import Irregularite

MARKDOWN = """# Réforme des transports

## Article 1

Les transports sont gratuits pour les moins de 18 ans.

La mesure est financée par le stationnement.

Elle est évaluée chaque année.

## Article 2

Le présent texte entre en vigueur le 1er janvier.
"""
TEXTE = lire_texte(MARKDOWN)


def amendement(numero, *operations, texte=TEXTE):
    return Amendement(numero, f"auteur {numero}", texte.empreinte, operations)


def test_a_text_reads_back_as_written():
    assert TEXTE.en_markdown() == MARKDOWN
    assert lire_texte(TEXTE.en_markdown()).empreinte == TEXTE.empreinte


def test_the_order_of_articles_is_part_of_the_text():
    assert Texte("x", {"1": ("a",), "2": ("b",)}).empreinte != Texte("x", {"2": ("b",), "1": ("a",)}).empreinte


@pytest.mark.parametrize(
    "mauvais", ["", "# x", "texte seul", "# x\n\n## Article 1", "# x\n\n## Article 1\n\na\n\n## Article 1\n\nb"]
)
def test_a_malformed_text_is_refused(mauvais):
    with pytest.raises(ValueError):
        lire_texte(mauvais)


def test_paragraph_numbers_keep_their_meaning_while_others_are_adopted():
    r = appliquer(
        TEXTE,
        [
            amendement("1", Operation(SUPPRIMER, "1", 1)),
            amendement("2", Operation(INSERER, "1", 2, ("Son coût est publié.",))),
            amendement("3", Operation(MOTS, "1", 3, ("tous les deux ans",), "chaque année")),
            amendement("4", Operation(INSERER, "1", 2, ("Son coût est plafonné.",))),
        ],
    )
    assert r.tombes == {}
    assert r.texte.articles["1"] == (
        "La mesure est financée par le stationnement.",
        "Son coût est publié.",
        "Son coût est plafonné.",
        "Elle est évaluée tous les deux ans.",
    )


@pytest.mark.parametrize(
    ("premier", "second", "raison"),
    [
        (Operation(SUPPRIMER, "1", 1), Operation(MOTS, "1", 1, ("25",), "18"), "n'existe plus"),
        (Operation(MOTS, "1", 1, ("25",), "18"), Operation(MOTS, "1", 1, ("12",), "18"), "0 fois"),
        (Operation(MOTS, "1", 1, ("25",), "18"), Operation(REMPLACER, "1", 1, ("Rien.",)), "déjà été modifié"),
        (Operation(MOTS, "1", 1, ("25",), "18"), Operation(SUPPRIMER_ARTICLE, "1"), "déjà été modifié"),
        (Operation(SUPPRIMER_ARTICLE, "1"), Operation(INSERER, "1", 0, ("a",)), "n'existe plus"),
        (Operation(REMPLACER_ARTICLE, "1", None, ("a",)), Operation(SUPPRIMER, "1", 2), "n'existe plus"),
        (
            Operation(INSERER_ARTICLE, "1", None, ("a",), nouveau="1 bis"),
            Operation(INSERER_ARTICLE, "1", None, ("b",), nouveau="1 bis"),
            "déjà pris",
        ),
    ],
)
def test_an_amendment_whose_target_changed_falls_and_says_why(premier, second, raison):
    a, b = amendement("1", premier), amendement("2", second)
    r = appliquer(TEXTE, [a, b])
    assert r.appliques == ("1",) and raison in r.tombes["2"]
    assert incompatibles(TEXTE, [a, b]) == [("1", "2")]


def test_two_changes_to_different_words_of_one_paragraph_both_apply():
    a = amendement("1", Operation(MOTS, "1", 1, ("25",), "18"))
    b = amendement("2", Operation(MOTS, "1", 1, ("à moitié prix",), "gratuits"))
    assert incompatibles(TEXTE, [a, b]) == []
    assert appliquer(TEXTE, [a, b]).texte.articles["1"][0] == "Les transports sont à moitié prix pour les moins de 25 ans."


def test_an_amendment_applies_whole_or_not_at_all():
    a = amendement("1", Operation(MOTS, "1", 1, ("25",), "18"), Operation(SUPPRIMER, "1", 9))
    r = appliquer(TEXTE, [a])
    assert r.texte == TEXTE and "n'existe pas" in r.tombes["1"]


def test_an_amendment_to_another_version_is_refused():
    suite = appliquer(TEXTE, [amendement("1", Operation(SUPPRIMER, "1", 3))]).texte
    with pytest.raises(Irregularite, match="autre version"):
        appliquer(suite, [amendement("2", Operation(SUPPRIMER, "1", 1))])


def test_the_text_cannot_be_emptied():
    tout = [Operation(SUPPRIMER_ARTICLE, "1"), Operation(SUPPRIMER_ARTICLE, "2")]
    assert "resterait rien" in appliquer(TEXTE, [amendement("1", *tout)]).tombes["1"]


def test_discussion_goes_from_the_general_to_the_particular_then_by_distance():
    a = {
        "article 2": Operation(SUPPRIMER_ARTICLE, "2"),
        "mots": Operation(MOTS, "1", 1, ("25",), "18"),
        "proche": Operation(REMPLACER, "1", 1, ("Les transports sont gratuits pour les moins de 20 ans.",)),
        "loin": Operation(REMPLACER, "1", 1, ("Chacun paie selon son revenu.",)),
        "alinéa": Operation(SUPPRIMER, "1", 1),
        "nouvel article": Operation(INSERER_ARTICLE, "1", None, ("b",), nouveau="1 bis"),
        "article 1": Operation(SUPPRIMER_ARTICLE, "1"),
    }
    deposes = [amendement(n, o) for n, o in a.items()]
    ordre = [x.numero for x in ordre_de_discussion(TEXTE, deposes)]
    assert ordre == ["article 1", "alinéa", "loin", "proche", "mots", "nouvel article", "article 2"]
    assert ordre_de_discussion(TEXTE, deposes, ["depot"]) == deposes


def test_a_sub_amendment_changes_the_amendment_only():
    a = amendement("1", Operation(REMPLACER, "1", 1, ("Les transports coûtent 1 euro.",)))
    b = sous_amender(a, SousAmendement("1-1", "x", "1", "1 euro", "2 euros"))
    assert appliquer(TEXTE, [b]).texte.articles["1"][0] == "Les transports coûtent 2 euros."
    with pytest.raises(Irregularite, match="0 fois"):
        sous_amender(a, SousAmendement("1-2", "x", "1", "gratuits", "payants"))


def test_an_edited_text_becomes_the_amendment_that_makes_it():
    """Any edit of any text: the amendment found by comparing gives back exactly the edited text."""
    hasard = random.Random(4)
    for _ in range(3000):

        def alineas():
            return tuple(hasard.choice("abcd") for _ in range(hasard.randint(1, 5)))

        ordre = [n for n in ("0", "1", "1 bis", "1 ter", "2", "3") if hasard.random() < 0.7] or ["1"]
        apres = Texte("t", {n: alineas() for n in ordre})
        avant = Texte(
            "t", {n: apres.articles.get(n) if hasard.random() < 0.3 and n in ordre else alineas() for n in ("1", "2", "3")}
        )
        if avant == apres:
            continue
        r = appliquer(avant, [amendement_depuis("1", "x", avant, apres)])
        assert not r.tombes and r.texte.empreinte == apres.empreinte, (avant, apres)


def test_comparing_shows_what_changed_and_nothing_else():
    apres = appliquer(TEXTE, [amendement("1", Operation(MOTS, "1", 1, ("25",), "18"))]).texte
    (c,) = comparer(TEXTE, apres)
    assert (c.article, c.alinea, c.type) == ("1", 1, REMPLACER)
    assert souligner(c.avant[0], c.apres[0]) == "Les transports sont gratuits pour les moins de ~~18~~ **25** ans."
    assert comparer(TEXTE, TEXTE) == []


def test_arguments_follow_their_passage():
    apres = appliquer(
        TEXTE,
        [
            amendement("1", Operation(INSERER, "1", 0, ("Préambule.",))),
            amendement("2", Operation(MOTS, "1", 1, ("25",), "18")),
            amendement("3", Operation(SUPPRIMER, "1", 2)),
        ],
    ).texte
    ou = [situer(Argument("x", "pour", "p", TEXTE.empreinte, "1", n), TEXTE, apres) for n in (1, 2, 3)]
    assert ou == [("modifié", 2), ("disparu", None), ("intact", 3)]
    with pytest.raises(Irregularite):
        situer(Argument("x", "pour", "p", TEXTE.empreinte, "1", 9), TEXTE, apres)
