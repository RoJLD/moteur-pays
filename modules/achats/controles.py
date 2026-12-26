"""What no single purchase shows: needs cut into small pieces, the same supplier again and again, late payments, missing accounts.

Each point is a question to ask, never an accusation.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from modules.achats.marche import Interets, Marche
from modules.achats.regles import ecrire
from modules.achats.subvention import Subvention
from modules.transparence.controles import Controle
from modules.transparence.registre import GENRES, Decision


@dataclass(frozen=True)
class Point:
    genre: str
    qui: str
    quoi: str


def interets_declares(c: Controle) -> Interets:
    """Who should stay out of a choice, from the register of interests of `modules/transparence`."""

    def raisons(personne: str, entreprises: Sequence[str], jour: date) -> list[str]:
        connues = tuple(e for e in entreprises if e in c.r.organismes)
        lus = c.interets_en_cause(Decision("achat", "Choix d'une entreprise", jour, connues), personne)
        return [f"{GENRES[i.genre]}, {c.r.organismes[i.organisme].nom}" for i, _ in lus]

    return raisons


def _sans_concurrence(m: Marche) -> bool:
    return not m.procedure.concurrence and not m.lots


def decoupage(marches: Iterable[Marche]) -> list[Point]:
    """Needs of the same kind, in the same year, that together would have called for competition."""
    groupes: dict[tuple, list[Marche]] = defaultdict(list)
    for m in marches:
        if m.famille and not m.abandonne:
            groupes[m.acheteur, m.famille, m.categorie, m.besoin.year].append(m)
    points = []
    for (acheteur, famille, categorie, annee), lus in sorted(groupes.items()):
        petits = [m for m in lus if _sans_concurrence(m)]
        if len(petits) < 2:
            continue
        total, r = sum(m.estimation for m in petits), petits[0].regles
        voulue = r.procedures[r.procedure(acheteur, categorie, total, max(m.besoin for m in petits))]
        if voulue.concurrence:
            quoi = f"{len(petits)} achats en {annee}, {ecrire(total, r.monnaie)} en tout : ensemble, « {voulue.nom} »"
            points.append(Point("besoin peut-être découpé", famille, quoi))
    return points


def habitudes(marches: Iterable[Marche], fois: int = 3) -> list[Point]:
    """Suppliers chosen several times without competition."""
    vus: dict[str, list[Marche]] = defaultdict(list)
    for m in marches:
        if m.titulaire and not m.en_concurrence:
            vus[m.titulaire].append(m)
    return [
        Point(
            "même fournisseur",
            e,
            f"{len(lus)} achats sans mise en concurrence, {ecrire(sum(m.montant for m in lus), lus[0].regles.monnaie)} en tout",
        )
        for e, lus in sorted(vus.items())
        if len(lus) >= fois
    ]


def paiements_en_retard(marches: Iterable[Marche], jour: date) -> list[Point]:
    """Bills past their last day, and what the delay costs so far."""
    points = []
    for m in marches:
        if m.depense is None:
            continue
        for numero in m.depense.factures:
            f = m.depense.comptes.factures[numero]
            if f.reste and f.echeance and jour > f.echeance:
                cout = m.regles.paiement.penalite(m.depense.montant(f.reste), f.echeance, jour)
                suite = (
                    "aucun taux connu pour cette période"
                    if cout is None
                    else f"{ecrire(cout, m.regles.monnaie)} dus en plus à ce jour"
                )
                points.append(Point("paiement en retard", m.titulaire, f"{numero}, attendue le {f.echeance:%d/%m/%Y} : {suite}"))
    return points


def avances(marches: Iterable[Marche]) -> list[Point]:
    """Contracts whose holder is owed an advance."""
    return [
        Point(
            "avance due",
            m.titulaire,
            f"{m.objet} : plus de {ecrire(m.regles.avance, m.regles.monnaie)} et de {m.regles.avance_mois} mois",
        )
        for m in marches
        if m.titulaire and m.regles.avance is not None
        if m.montant > m.regles.avance and m.duree_mois > m.regles.avance_mois
    ]


def subventions(lues: Iterable[Subvention], jour: date) -> list[Point]:
    """Payments and accounts that are late, and bodies whose yearly total calls for an audit."""
    points, totaux = [], defaultdict(Decimal)
    for s in lues:
        du = sum((m for j, m in s.echeancier().items() if j < jour), Decimal(0))
        rendu = any(e["genre"] in ("compte rendu", "fin") for e in s.evenements)
        if not rendu and s.verse < du:
            points.append(
                Point("versement en retard", s.beneficiaire, f"{s.objet} : {ecrire(du - s.verse, s.regles.monnaie)} attendus")
            )
        limite = s.compte_rendu_avant()
        if limite and jour > limite and s.verse and not any(e["genre"] == "compte rendu" for e in s.evenements):
            points.append(Point("compte rendu attendu", s.beneficiaire, f"{s.objet} : depuis le {limite:%d/%m/%Y}"))
        if s.a_rendre:
            points.append(Point("somme à rendre", s.beneficiaire, f"{s.objet} : {ecrire(s.a_rendre, s.regles.monnaie)}"))
        totaux[s.beneficiaire, s.fin_exercice.year, s.regles.comptes_certifies] += s.montant
    for (qui, annee, seuil), total in totaux.items():
        if seuil is not None and total > seuil:
            points.append(
                Point("comptes à faire vérifier", qui, f"{ecrire(total)} de subventions en {annee}, plus de {ecrire(seuil)}")
            )
    return points
