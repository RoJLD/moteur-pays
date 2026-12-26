"""The whole path on an invented reform: two amendments, a vote, the minutes, and the official journal.

python -m modules.deliberation.exemple
"""

from datetime import date

from modules.deliberation.actes import Acte, Registre, lire_regles_actes
from modules.deliberation.assemblees import Convocation, Point, Seance, lire_assemblee, rediger
from modules.deliberation.textes import (
    INSERER,
    MOTS,
    REMPLACER,
    Amendement,
    Operation,
    appliquer,
    comparer,
    lire_texte,
    ordre_de_discussion,
    souligner,
)
from modules.deliberation.votes import lire_regle
from modules.dette_publique.scenarios import RACINE

VILLE, CONSEIL = "fr/commune_exemple", "Conseil municipal"
PROJET = """# Tarifs de la cantine

## Article 1

Le repas est gratuit pour les familles dont le quotient familial est inférieur à 500 euros.

Les autres familles paient 4 euros par repas.

## Article 2

Ces tarifs s'appliquent à la rentrée de septembre 2027.
"""


def derouler() -> tuple[str, dict, Registre]:
    regles = RACINE / "regles"
    majorite = lire_regle(regles / "votes" / "fr-deliberation-communale.toml")
    projet = lire_texte(PROJET)
    deposes = [
        Amendement("1", "élue 4", projet.empreinte, [Operation(MOTS, "1", 1, ["600 euros"], "500 euros")]),
        Amendement("2", "élu 5", projet.empreinte, [Operation(REMPLACER, "1", 1, ["Le repas est payant pour tous."])]),
        Amendement("3", "élue 2", projet.empreinte, [Operation(INSERER, "1", 2, ["Le coût est publié chaque année."])]),
    ]
    ordre = ordre_de_discussion(projet, deposes)

    elus = [f"élu{'e' if i % 2 == 0 else ''} {i}" for i in range(1, 12)]
    points = [Point(f"amendement {a.numero}", f"Amendement {a.numero}, {a.auteur}", majorite) for a in ordre]
    jour = date(2027, 6, 7)
    seance = Seance(
        lire_assemblee(regles / "assemblees" / "fr-conseil-municipal-moins-de-3500.toml"),
        Convocation(VILLE, CONSEIL, jour, date(2027, 5, 28), [*points, Point("tarifs", projet.titre, majorite)]),
        elus,
        president=elus[0],
        secretaire=elus[1],
    )
    seance.arriver(*elus[:8])
    seance.donner_pouvoir(elus[8], elus[2])

    def bulletins(pour):
        return {e: "pour" if i < pour else "contre" for i, e in enumerate(elus[:9])}

    # Amendment 2 is called first, since it is the furthest from the text, and it is rejected.
    voix = {"1": 7, "2": 2, "3": 6}
    adoptes = [a for a in ordre if seance.voter(f"amendement {a.numero}", bulletins(voix[a.numero])).adopte]
    final = appliquer(projet, adoptes).texte
    seance.fixer_texte("tarifs", final.empreinte)
    seance.voter("tarifs", bulletins(6))
    pv = seance.lever()

    registre = Registre(lire_regles_actes(regles / "actes" / "fr-commune.toml"), VILLE)
    acte = Acte(VILLE, CONSEIL, "deliberation", projet.titre, jour, elus[0], "maire", final)
    numero = registre.enregistrer(acte, date(2027, 6, 8), pv, "tarifs")
    registre.accomplir(numero, "publication", date(2027, 6, 9))
    registre.accomplir(numero, "transmission", date(2027, 6, 10))

    changements = [
        f"- Article {c.article}, {'après l' if c.type == INSERER else 'l'}'alinéa {c.alinea} : {souligner(' '.join(c.avant), ' '.join(c.apres))}"
        for c in comparer(projet, final)
    ]
    page = "\n".join(
        [
            "# Ce que les amendements ont changé\n",
            *changements,
            "",
            rediger(pv),
            registre.journal(date(2027, 6, 1), date(2027, 6, 30)),
            f"En vigueur depuis le {registre.en_vigueur_le(numero):%d/%m/%Y}, contestable jusqu'au {registre.recours_jusquau(numero):%d/%m/%Y}.",
        ]
    )
    return page, pv, registre


if __name__ == "__main__":
    print(derouler()[0])
