"""An invented municipality in its first months: the council starts, votes its budget, hires, opens a canteen. Nobody here exists."""

from datetime import date

from modules.commune.commune import Commune
from modules.commune.regles import lire_regles_commune

PRENOMS = ("Lou", "Sacha", "Noa", "Camille", "Alix", "Charlie", "Eden", "Maxime", "Andrea", "Claude", "Dominique")
ELUS = {f"elu-{i + 1:02}": (f"{p} Exemple", date(1950 + 4 * i, 3, 1)) for i, p in enumerate(PRENOMS)}
CONSEIL = list(ELUS)
MAIRE, SECRETAIRE, COMPTABLE = "elu-04", "agent-secretariat", "agent-comptable"
BUDGET = [
    ["depense", "60612", 30000],
    ["depense", "6411", 90000],
    ["depense", "6413", 20000],
    ["depense", "645", 42000],
    ["depense", "633", 3000],
    ["depense", "65748", 5000],
    ["depense", "023", 20000],
    ["recette", "7067", 15000],
    ["recette", "73111", 135000],
    ["recette", "7411", 60000],
    ["depense", "2151", 60000],
    ["recette", "021", 20000],
    ["recette", "1321", 40000],
]


def d(mois: int, jour: int, annee: int = 2026) -> date:
    return date(annee, mois, jour)


def tenir(
    c: Commune, code: str, contre: dict[str, int] | None = None, listes: dict | None = None, enregistre: date | None = None
):
    """Hold a sitting where everyone comes and votes yes, but for `contre`: item to number of votes against."""
    r = c.etat.reunions[code]
    membres = c.conseil(r.seance)
    s = c.ouvrir_seance(code, secretaire=SECRETAIRE)
    s.arriver(*membres)
    for p in r.points:
        if p["genre"] == "election_maire":
            s.voter(p["code"], dict.fromkeys(membres, MAIRE), apport=c.departage(jour=r.seance))
            s.presider(MAIRE)
        elif p["genre"] == "election_adjoints":
            liste = next(iter(listes[p["code"]]))
            s.voter(p["code"], dict.fromkeys(membres, liste), apport=c.departage(listes[p["code"]]))
        elif p["genre"] not in ("discussion", "compte_rendu"):
            retraits = list(p.get("retraits", ()))
            if p["genre"] == "comptes":  # the mayor leaves the chair, and the vote
                s.presider(next(m for m in membres if m != s.president))
                retraits.append(MAIRE)
            votants = [m for m in membres if m not in retraits]
            non = (contre or {}).get(p["code"], 0)
            s.voter(p["code"], {m: "contre" if i < non else "pour" for i, m in enumerate(votants)}, deports=retraits)
    return c.conclure(enregistre or r.seance, code, s.lever(), SECRETAIRE, listes)


def rendre_executoires(c: Commune, jour: date, numeros) -> list[str]:
    """Publish, send, then carry out what has an effect of its own."""
    for n in numeros:
        for f in c.regles.regles_actes.formalites:
            c.accomplir(jour, n, f, SECRETAIRE)
    return [c.executer(jour, n, SECRETAIRE) for n in numeros if n in c.etat.effets]


def installer(regles: str = "exemple-fr-commune", institution: str = "fr/commune_exemple") -> Commune:
    """The council, the mayor, two deputies, and the books of the year."""
    c = Commune(
        lire_regles_commune(regles),
        institution,
        {"effectif_50": False, "taux_centre_gestion": 0.011, "taux_accidents": 0.0166},
    )
    agents = {"secretariat": [SECRETAIRE], "comptable": [COMPTABLE]}
    c.installer(d(3, 23), ELUS, SECRETAIRE, agents)
    points = [
        {"code": "maire", "genre": "election_maire", "objet": "Élection du maire"},
        {"code": "adjoints", "genre": "election_adjoints", "objet": "Élection des adjoints", "nombre": 2},
    ]
    code = c.convoquer(d(3, 23), d(3, 27), points, SECRETAIRE)
    tenir(c, code, listes={"adjoints": {"Ensemble": ["elu-02", "elu-07"]}})
    # A year of municipal elections leaves until 30 April to vote the budget.
    c.comptes.ouvrir(d(1, 1), d(12, 31), MAIRE, d(4, 30), inscrit_le=d(3, 30))
    c.comptes.reprendre(d(1, 1), {"515": 80000, "2151": 300000, "102": -380000}, "Balance 2025", COMPTABLE, d(3, 30))
    return c


def premiere_annee() -> tuple[Commune, list[str]]:
    c = installer()
    points = [
        {"code": "budget", "genre": "budget", "objet": "Budget 2026", "annee": 2026, "lignes": BUDGET},
        {
            "code": "delegations", "genre": "delegations", "objet": "Délégations du conseil au maire",
            "accordees": {"marches": 40000, "assurances": None, "concessions": None},
        },
        {
            "code": "emplois", "genre": "emplois", "objet": "Création de deux emplois",
            "emplois": [
                {"nom": "Adjoint technique", "service": "Voirie", "depuis": d(6, 1)},
                {"nom": "Adjoint d'animation", "service": "Enfance", "depuis": d(9, 1)},
            ],
        },
        {
            "code": "cantine", "genre": "tarifs", "objet": "Tarifs de la cantine", "service": "cantine", "depuis": d(9, 1),
            "tranches": [[0, "1.00"], [500, "2.50"], [1000, "4.00"]],
        },
        {
            "code": "fete", "genre": "subvention", "objet": "Subvention à la fête du village", "tiers": "Comité des fêtes d'exemple",
            "montant": 800, "retraits": ["elu-09"],
        },
    ]  # fmt: skip
    numeros = tenir(c, c.convoquer(d(4, 3), d(4, 10), points, SECRETAIRE), {"cantine": 3})
    faits = rendre_executoires(c, d(4, 14), numeros.values())

    c.decider(d(5, 4), "Contrat d'assurance de la mairie", ["Le contrat est signé pour trois ans."], MAIRE, "assurances")
    c.etat_civil.dresser(
        d(5, 20), "naissance",
        {"nom": "Exemple", "prenoms": "Ariel", "sexe": "féminin", "naissance": d(5, 15), "heure": "08:30", "lieu": "Commune d'exemple"},
        "elu-02",
    )  # fmt: skip
    c.personnel.embaucher(
        d(6, 1), "agent-voirie", "titulaire", "Adjoint technique", d(6, 1), {"indice": 380}, MAIRE, poste="emploi-1"
    )
    c.payer_agents(d(6, 26), d(6, 1), SECRETAIRE)

    c.services.declarer_quotient(d(8, 28), "famille-1", 640, SECRETAIRE)
    for enfant, famille in (("enfant-1", "famille-1"), ("enfant-2", "famille-1"), ("enfant-3", "famille-2")):
        c.services.inscrire(d(8, 28), "cantine", enfant, famille, SECRETAIRE)
    for jour in (1, 3, 4, 7, 8, 10, 11):
        c.services.pointer(d(9, jour), "cantine", ["enfant-1", "enfant-2", "enfant-3"], SECRETAIRE)
    c.facturer(d(9, 30), d(9, 30), SECRETAIRE)
    return c, faits


def lancer_commune(options: list[str]) -> int:
    if options:
        raise SystemExit("Usage : python lancer.py commune")
    c, faits = premiere_annee()
    r, jour = c.comptes.regles, d(10, 15)
    print("# Une commune inventée, au 15/10/2026\n")
    print(f"Maire : {c.nom(c.maire(jour))}. Adjoints : {', '.join(c.nom(p) for p in c.en_place('adjoint', jour))}")
    print("\nLe conseil du 10 avril, une fois ses actes publiés et transmis :")
    for f in faits:
        print(f"- {f}")
    print("\n" + c.etat_civil.delivrer(jour, "N-2026-0001", None, SECRETAIRE, extrait=True))
    print("Factures de cantine de septembre :")
    for f in c.comptes.factures.values():
        if f.sens == "recette":
            print(f"- {f.tiers} : {r.ecrire_montant(f.montant)}")
    print(f"\nPaie de juin : {r.ecrire_montant(c.comptes.solde('64', 2026))} au chapitre du personnel\n")
    for limite, tache in c.a_faire(jour):
        print(f"À faire{f', avant le {limite:%d/%m/%Y}' if limite else ''} : {tache}")
    return 0
