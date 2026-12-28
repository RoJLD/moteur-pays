"""Three invented communes form a grouping and hand it a swimming pool; the prefecture reads everybody's acts. Nobody here exists."""

from datetime import date

from modules.collectivites.groupement import CHARGES, TRANSFERT, Groupement, Membre, lire_regles_groupement
from modules.collectivites.legalite import Prefecture, alertes_budget, lire_regles_legalite
from modules.commune.commune import Commune
from modules.commune.exemple import BUDGET, CONSEIL, SECRETAIRE, d, installer, rendre_executoires, tenir

PRESIDENCE, BUREAU = "secretariat-groupement", "agent-prefecture"
MEMBRES = {
    "aubepine": Membre("Aubépine", "fr/aubepine", 480, 11, 60000),
    "bruyere": Membre("Bruyère", "fr/bruyere", 300, 11, 9000),
    "clairiere": Membre("Clairière", "fr/clairiere", 150, 11, 2000),
}
CHARGES_PISCINE = {"aubepine": 22000, "bruyere": 12000, "clairiere": 1000}


def deliberer(c: Commune, convoque: date, seance: date, points: list[dict]) -> list[str]:
    """One sitting where all vote yes; its acts are published and sent the same day."""
    numeros = list(tenir(c, c.convoquer(convoque, seance, points, SECRETAIRE)).values())
    rendre_executoires(c, seance, numeros)
    return numeros


def avis(objet: str, dit: str) -> dict:
    return {"code": "avis", "genre": "deliberation", "objet": objet, "texte": [dit]}


def voter(g: Groupement, convoque: date, seance: date, genre: str, competence: str, montants: dict | None = None) -> str:
    """The grouping's council adopts a proposal; it is published, sent, and told to the communes the same day."""
    s = g.ouvrir_seance(seance, convoque, {"proposition": g.texte(genre, competence, montants)}, g.conseil()[0])
    s.arriver(*g.conseil())
    s.voter("proposition", dict.fromkeys(g.conseil(), "pour"))
    numero = g.consulter(seance, genre, competence, s.lever(), "proposition", "Camille Exemple", PRESIDENCE, montants)
    for f in g.actes.regles.formalites:
        g.actes.accomplir(numero, f, seance)
    g.notifier(seance, numero, PRESIDENCE)
    return numero


def former() -> tuple[dict[str, Commune], Groupement]:
    communes = {k: installer(institution=m.institution) for k, m in MEMBRES.items()}
    g = Groupement(lire_regles_groupement("fr-communaute-de-communes"), "fr/trois_vallons")
    g.creer(d(4, 20), MEMBRES, PRESIDENCE)
    for k, n in g.etat.sieges.items():
        g.designer(d(4, 24), k, [f"{k}/{elu}" for elu in CONSEIL[:n]], PRESIDENCE)
    return communes, g


def annee() -> tuple[dict[str, Commune], Groupement, Prefecture, dict[str, str]]:
    communes, g = former()
    a, b, c = communes.values()
    p, dits = Prefecture(lire_regles_legalite("fr-prefecture")), {}
    budget = {"code": "budget", "genre": "budget", "objet": "Budget 2026", "annee": 2026, "lignes": BUDGET}
    for x in (a, b):  # Clairière forgets
        deliberer(x, d(4, 20), d(4, 24), [budget])

    transfert = voter(g, d(5, 4), d(5, 12), TRANSFERT, "piscine")
    oui, non = "La commune accepte le transfert de la piscine.", "La commune refuse le transfert de la piscine."
    (n,) = deliberer(a, d(6, 5), d(6, 12), [avis("Transfert de la piscine", oui)])
    g.repondre(d(6, 15), transfert, "aubepine", a.actes, n, True, PRESIDENCE)
    (n,) = deliberer(b, d(6, 12), d(6, 19), [avis("Transfert de la piscine", non)])
    g.repondre(d(6, 22), transfert, "bruyere", b.actes, n, False, PRESIDENCE)
    dits["au 22/06"] = g.issue(transfert, d(6, 22))
    dits["au 13/08"] = g.issue(transfert, d(8, 13))
    g.appliquer(d(9, 1), transfert, PRESIDENCE, arrete="Arrêté 2026-101 (inventé)")

    charges = voter(g, d(9, 7), d(9, 15), CHARGES, "piscine", CHARGES_PISCINE)
    for k, x, jour in (("aubepine", a, 25), ("clairiere", c, 28)):
        (n,) = deliberer(
            x, d(9, 16), d(9, jour), [avis("Charges de la piscine", "La commune approuve l'évaluation des charges.")]
        )
        g.repondre(d(9, 29), charges, k, x.actes, n, True, PRESIDENCE)
    g.appliquer(d(9, 30), charges, PRESIDENCE)

    # Two grants adopted by councils where, it turns out, someone with an interest voted.
    don = {"genre": "subvention", "montant": 500, "tiers": "Club d'exemple"}
    for x in (a, b):
        deliberer(x, d(9, 25), d(10, 2), [{**don, "code": "club", "objet": "Subvention au club"}])
    for x in (*(x.actes for x in communes.values()), g.actes):
        p.relever(d(10, 5), x, BUREAU)
    return communes, g, p, dits


def controle(communes: dict[str, Commune], p: Prefecture) -> None:
    """The prefecture asks both to withdraw the grant: one does, the other says nothing and goes to court."""
    a, b, _ = communes.values()
    dossiers = {
        x.institution: next(k for k in p.dossiers if k.startswith(x.institution) and "club" in p.dossiers[k].objet)
        for x in (a, b)
    }
    for k in dossiers.values():
        p.observer(d(10, 12), k, "Une personne intéressée a pris part au vote.", BUREAU)
    a.annuler(d(10, 30), p.dossiers[dossiers[a.institution]].numero, "Retirée par le conseil municipal.", SECRETAIRE)
    p.noter_reponse(d(11, 2), dossiers[a.institution], a.actes, BUREAU)
    p.deferer(d(12, 21), dossiers[b.institution], "Une personne intéressée a pris part au vote.", BUREAU)


def lancer_collectivites(options: list[str]) -> int:
    if options:
        raise SystemExit("Usage : python lancer.py collectivites")
    communes, g, p, dits = annee()
    print("# Trois communes inventées et leur communauté, au 31/12/2026\n")
    print("Sièges au conseil communautaire : " + ", ".join(f"{MEMBRES[k].nom} {n}" for k, n in g.etat.sieges.items()))
    print("\nTransfert de la piscine, proposé le 12 mai. Aubépine accepte, Bruyère refuse, Clairière ne répond pas.")
    for jour, issue in dits.items():
        print(f"- {jour} : {issue}")
    print("- Clairière s'est tue trois mois : son silence vaut accord, et deux communes sur trois suffisent.")
    print("\nCe que la communauté verse chaque année à chaque commune, une fois la piscine transférée :")
    for k, m in g.compensations().items():
        sens = "verse" if m >= 0 else "reçoit"
        print(
            f"- {MEMBRES[k].nom} : la communauté {sens} {abs(m)} € ({MEMBRES[k].apport} d'impôts apportés, {CHARGES_PISCINE[k]} de charges)"
        )
    jour = d(10, 6)
    print(f"\nLa préfecture a reçu {len(p.dossiers)} actes. À lire en premier, au {jour:%d/%m/%Y} :")
    for limite, tache in p.a_faire(jour)[:3]:
        print(f"- avant le {limite:%d/%m/%Y} : {tache}")
    for k, c in communes.items():
        for alerte in alertes_budget(p.regles, c.comptes, c.actes, 2026, MEMBRES[k].habitants, jour):
            print(f"- {MEMBRES[k].nom} : {alerte}")
    controle(communes, p)
    print(
        "\nDeux subventions au club : la préfecture demande leur retrait. Aubépine retire, Bruyère se tait et l'acte va au juge."
    )
    print("Bilan au 31/12/2026 : " + ", ".join(f"{n} {k}" for k, n in sorted(p.bilan(d(12, 31)).items())))
    return 0
