"""`python lancer.py achats`: which procedure a purchase calls for, and purchases and grants followed to the last payment.

python lancer.py achats                                          # an invented town: a contract, small purchases, a grant
python lancer.py achats travaux 120000                           # the procedure for an amount, before tax, in France today
python lancer.py achats travaux 120000 au=2027-01-15             # on another day
python lancer.py achats fournitures 150000 acheteur=etat         # another buyer
python lancer.py achats achat 20000 regles=us-marches-federaux   # other rules, from regles/achats/ or a path
"""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from modules.achats.controles import avances, decoupage, habitudes, paiements_en_retard, subventions
from modules.achats.exemple import ACHATS, JOUR, derouler
from modules.achats.regles import ReglesAchats, ecrire, lire_regles_achats
from modules.reglement import Delai


def _duree(d: Delai) -> str:
    return f"{d.jours} jours" if d.jours else f"{d.mois} mois"


def afficher_exemple() -> None:
    e = derouler()
    print("Une commune inventée, en 2026, sous les règles françaises\n")
    for m in e.marches[:1]:
        print(f"{m.objet}, {ecrire(m.estimation)} estimés\n  {m.procedure.nom}, {len(m.offres(JOUR))} offres")
        for entreprise, note in m.classement(JOUR):
            print(
                f"  {entreprise:18}{ecrire(m.offres(JOUR)[entreprise].montant):>12}{f'{float(note):.1f}'.replace('.', ','):>8} sur 100"
            )
        for x in m.evenements:
            if x["genre"] == "signature":
                print(f"  Signé le {x['jour']:%d/%m/%Y} avec {x['entreprise']}, {ecrire(x['montant'])} hors taxe")
            elif x["genre"] == "modification":
                print(f"  Modifié le {x['jour']:%d/%m/%Y} : {ecrire(x['ecart'])} de plus. {x['motif']}")
            elif x["genre"] == "paiement":
                retard = f", {ecrire(x['retard'])} de pénalité de retard" if x["retard"] else ""
                print(f"  Payé le {x['jour']:%d/%m/%Y}, {ecrire(m.depense.montant(m.depense.verse))} taxe comprise{retard}")
    for s in e.subventions:
        print(f"\n{s.objet}, {s.beneficiaire}\n  {ecrire(s.montant)} accordés, {ecrire(s.verse)} versés")
        print(f"  Compte rendu attendu avant le {s.compte_rendu_avant():%d/%m/%Y}")
    print("\nCe que les règles ont arrêté en chemin")
    for x in e.refus:
        print(f"  {x}")
    print(f"\nÀ vérifier au {JOUR:%d/%m/%Y}. Ce sont des questions, pas des accusations")
    points = decoupage(e.marches) + habitudes(e.marches) + paiements_en_retard(e.marches, JOUR) + avances(e.marches)
    for p in points + subventions(e.subventions, JOUR):
        print(f"  {p.genre.capitalize()}, {p.qui} : {p.quoi}")


def afficher_procedure(r: ReglesAchats, acheteur: str, categorie: str, montant: Decimal, jour: date) -> None:
    p = r.procedures[r.procedure(acheteur, categorie, montant, jour)]
    qui = f", {r.acheteurs[acheteur]}" if r.acheteurs else ""
    print(f"{r.nom}{qui}\n{r.categories[categorie]}, {ecrire(montant, r.monnaie)} hors taxe, le {jour:%d/%m/%Y} : {p.nom}")
    if p.publicite:
        print(f"  Publier : {', '.join(p.publicite)}")
    if p.reception:
        print(f"  Laisser au moins {_duree(p.reception)} pour répondre")
    if p.offres > 1:
        print(f"  Demander {p.offres} offres")
    if p.attente:
        print(f"  Attendre {_duree(p.attente)} entre la réponse aux perdants et la signature")
    if r.publication is not None and montant >= r.publication:
        print("  Rendre public l'essentiel du contrat")
    print(f"  Payer en {_duree(r.paiement.delai)}\nSource : {r.source}")


def lancer_achats(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    seuls = [o for o in options if "=" not in o]
    if not options:
        afficher_exemple()
        return 0
    if len(seuls) != 2 or set(reglages) - {"regles", "acheteur", "au"}:
        print(__doc__)
        return 2
    try:
        nom = reglages.get("regles", "fr-commande-publique")
        r = lire_regles_achats(Path(nom) if nom.endswith(".toml") else ACHATS / f"{nom}.toml")
        jour = date.fromisoformat(reglages["au"]) if "au" in reglages else datetime.now(UTC).date()
        acheteur = reglages.get("acheteur", "collectivite" if "collectivite" in r.acheteurs else next(iter(r.acheteurs), ""))
        afficher_procedure(r, acheteur, seuls[0], Decimal(seuls[1]), jour)
    except InvalidOperation:
        print(f"Montant illisible : {seuls[1]}")
        return 2
    except (ValueError, FileNotFoundError) as e:
        print(e)
        return 2
    return 0
