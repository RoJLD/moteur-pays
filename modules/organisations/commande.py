"""`python lancer.py organisations`: who belongs, who pays, who decides, in the organisations of `packs/organisations/`.

python lancer.py organisations                                  # side by side: members, budget, who can stop a decision
python lancer.py organisations onu                              # one organisation in full
python lancer.py organisations fr                               # one country in all of them
python lancer.py organisations vote fmi quotes contre=us        # a vote: those named are against, the others in favour
python lancer.py organisations vote ue majorite_qualifiee contre=fr,it,pl abstention=hu
python lancer.py organisations ue jour=2019-01-01               # on another day
"""

from datetime import UTC, date, datetime

from modules.branches.nombres import nombre
from modules.organisations.votes import blocage, parts, voter
from modules.reglement import Irregularite
from packs.organisations.lecture import Organisation, etats, organisations


def _noms(codes, au_plus: int = 8) -> str:
    noms = [etats()[c] for c in codes]
    reste = len(noms) - au_plus
    return ", ".join(noms[:au_plus]) + (f" et {reste} autres" if reste > 1 else f" et {etats()[codes[-1]]}" if reste == 1 else "")


def _qui_bloque(o: Organisation, code: str, jour: date) -> str:
    try:
        b, votants = blocage(o, code, jour), len(o.electeurs(code, jour))
    except ValueError as e:
        return f"non calculé, {e}"
    if len(b.seuls) == votants:
        return "chaque membre, seul"
    if b.seuls:
        return "seul : " + _noms(b.seuls)
    # Members of equal weight are interchangeable: only a group picked by its weight is worth naming.
    if o.poids and len(b.coalition) <= 9 and any(p.defaut is None for p in o.poids.values()):
        return f"{len(b.coalition)} membres au moins, par exemple {_noms(b.coalition, 9)}"
    return f"{len(b.coalition)} membres au moins sur {votants}"


def _total(o: Organisation) -> str:
    annee, versees = o.contributions()
    return f"{nombre(sum(versees.values()))} M{o.pack.monnaie} en {annee}" if annee else "pas de contribution"


def comparer(jour: date) -> None:
    print(f"Organisations internationales, le {jour:%d/%m/%Y}")
    for o in organisations().values():
        print(f"\n{o.nom} : {len(o.membres(jour))} membres, {_total(o)}")
        _, versees = o.contributions()
        if versees:
            total = sum(versees.values())
            print(
                "  Paient le plus : "
                + ", ".join(f"{etats()[e]} {nombre(100 * m / total)} %" for e, m in list(versees.items())[:4])
            )
        for d in o.decisions.values():
            print(f"  {d.nom}. Peut bloquer : {_qui_bloque(o, d.code, jour)}")


def detailler(o: Organisation, jour: date) -> None:
    institutions, membres = o.pack.institutions.au(jour), o.membres(jour)
    print(f"{o.nom}, le {jour:%d/%m/%Y} : {len(membres)} membres\n")
    for code, a in institutions.acteurs.items():
        if a.nature == "organe":
            siegent = o.membres(jour, code)
            print(f"  {a.nom}" + (f" : {_noms(siegent, 15)}" if siegent else ""))
    print()
    for d in o.decisions.values():
        regle = o.regle(d.code)
        print(f"  {d.nom}\n    Règle : {regle.nom}. {regle.source}\n    Peut bloquer : {_qui_bloque(o, d.code, jour)}")
    annee, versees = o.contributions()
    if annee:
        total = sum(versees.values())
        jeu = o.pack.jeux["contributions"]
        print(f"\n{jeu.nom} : {_total(o)}")
        for e, m in list(versees.items())[:15]:
            print(f"  {etats()[e]:24}{nombre(m, 1):>12}{nombre(100 * m / total, 1):>8} %")
        print(f"  Source : {jeu.source}")
    print(f"\nMembres : {o.source_membres}")


def situer(etat: str, jour: date) -> None:
    """One country in every organisation: since when, what it pays, how much it counts."""
    print(f"{etats()[etat]} dans les organisations internationales, le {jour:%d/%m/%Y}")
    for o in organisations().values():
        relation = next(
            (
                r
                for r in o.pack.institutions.relations
                if r.type == "membre_de" and (r.de, r.vers) == (etat, o.code) and r.periode.contient(jour)
            ),
            None,
        )
        if relation is None:
            print(f"\n{o.nom} : n'en est pas membre")
            continue
        print(f"\n{o.nom} : membre depuis le {relation.debut:%d/%m/%Y}")
        _, versees = o.contributions()
        if etat in versees:
            part = 100 * versees[etat] / sum(versees.values())
            print(
                f"  Paie {nombre(versees[etat], 1)} M{o.pack.monnaie}, {nombre(part, 1)} % du total, rang {list(versees).index(etat) + 1}"
            )
        for d in o.decisions.values():
            if etat not in o.electeurs(d.code, jour):
                print(f"  {d.nom} : ne vote pas en ce moment")
                continue
            poids = ", ".join(f"{nom.lower()} {nombre(100 * x, 1)} %" for nom, x in parts(o, d.code, jour, etat).items())
            seul = " ; peut bloquer seul" if etat in blocage(o, d.code, jour).seuls else ""
            print(f"  {d.nom} : {poids}{seul}")


def faire_voter(o: Organisation, code: str, jour: date, contre: list[str], abstention: list[str]) -> None:
    r = voter(o, code, jour, contre, abstention)
    print(f"{o.nom}, {o.decisions[code].nom}, le {jour:%d/%m/%Y}")
    print(f"Contre : {_noms(contre, 30) or 'personne'}. Abstention : {_noms(abstention, 30) or 'personne'}. Les autres pour\n")
    print(f"{(r.issue or 'sans issue').capitalize()} : {r.motif}")
    for e in r.etapes:
        print(f"  {e}")


def lancer_organisations(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    mots = [o for o in options if "=" not in o]
    try:
        jour = date.fromisoformat(reglages.pop("jour", datetime.now(UTC).date().isoformat()))
        contre, abstention = ([c for c in reglages.pop(k, "").split(",") if c] for k in ("contre", "abstention"))
        if len(mots) == 3 and mots[0] == "vote" and not reglages:
            o = organisations()[mots[1]]
            if mots[2] not in o.decisions:
                raise ValueError(f"Décisions décrites : {', '.join(o.decisions)}")
            faire_voter(o, mots[2], jour, contre, abstention)
        elif reglages or contre or abstention or len(mots) > 1:
            print(__doc__)
            return 2
        elif not mots:
            comparer(jour)
        elif mots[0] in organisations():
            detailler(organisations()[mots[0]], jour)
        elif mots[0] in etats():
            situer(mots[0], jour)
        else:
            raise ValueError(
                f"Inconnu : {mots[0]}. Organisations : {', '.join(organisations())} ; ou le code d'un État, comme fr"
            )
    except KeyError as e:
        print(f"Organisation inconnue : {e.args[0]}. Au choix : {', '.join(organisations())}")
        return 2
    except (Irregularite, ValueError) as e:
        print(e)
        return 2
    return 0
