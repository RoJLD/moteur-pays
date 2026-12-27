"""Goods that enter: what they are worth, what they owe, and to whom.

`regles/douane/` holds the law of a country and a few positions of its tariff. Nothing here checks what a parcel holds: the
position, the origin and the value are those the declarant gives, and `a_verifier` lists what a person should look at.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part
from modules.regles.formules import arrondi
from socle.grand_livre import Ecriture

DOUANE = RACINE / "regles" / "douane"
COMMERCE, DISTANCE, CADEAU = "commerce", "vente à distance", "cadeau"


@dataclass(frozen=True)
class Position:
    nom: str
    taux: float
    minimum: float | None = None  # per piece
    maximum: float | None = None
    tva: float | None = None  # when it is not the ordinary rate


@dataclass(frozen=True)
class Forfait:
    """An amount per category of goods sold at a distance."""

    nom: str
    montant: float
    debut: date
    fin: date | None = None  # excluded
    seuil: float | None = None  # only for consignments up to that value
    droit: bool = False  # it is a customs duty: it takes the place of the tariff, unless a preference applies

    def vaut(self, jour: date, valeur: float) -> bool:
        return self.debut <= jour and (self.fin is None or jour < self.fin) and (self.seuil is None or valeur <= self.seuil)


@dataclass(frozen=True)
class ReglesDouane:
    nom: str
    source: str
    tva: float
    part_union: Fraction  # share of customs duties handed over to the union
    cadeau: float
    franchise: float
    paiement: Delai  # to pay once the debt is notified
    notification: Delai  # to notify a debt, from the day the goods entered
    remboursement: Delai  # to ask back what was not owed, from the notice
    positions: dict[str, Position]
    forfaits: tuple[Forfait, ...] = ()

    def __post_init__(self):
        for x in ("paiement", "notification", "remboursement"):
            if isinstance(v := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(v, x))
        object.__setattr__(self, "part_union", lire_part(self.part_union))
        object.__setattr__(self, "positions", {c: construire(Position, p, c) for c, p in self.positions.items()})
        object.__setattr__(self, "forfaits", tuple(construire(Forfait, f, "forfaits") for f in self.forfaits))


def lire_douane(chemin: Path) -> ReglesDouane:
    return construire(ReglesDouane, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Marchandise:
    position: str
    origine: str
    valeur: float  # price of the goods alone
    quantite: int = 1
    taux_preference: float | None = None  # the lower rate of a trade agreement, with a proof of origin


@dataclass(frozen=True)
class Importation:
    jour: date
    genre: str
    marchandises: tuple[Marchandise, ...]
    transport_avant: float = 0.0  # carriage and insurance up to the border of the union
    transport_apres: float = 0.0  # from there to the first place of delivery
    assujetti: bool = False  # the importer declares VAT, and writes this one on the VAT return


@dataclass(frozen=True)
class Liquidation:
    valeur: float  # customs value
    droits: float
    forfaits: dict[str, float]  # flat charges other than duties
    base_tva: float
    tva: float
    tva_a_la_douane: float  # 0 when it goes on the importer's VAT return
    detail: tuple[str, ...]
    a_verifier: tuple[str, ...] = field(default=())

    @property
    def a_payer(self) -> float:
        """What customs collect."""
        return round(self.droits + sum(self.forfaits.values()) + self.tva_a_la_douane, 2)


def liquider(regles: ReglesDouane, i: Importation) -> Liquidation:
    if i.genre not in (COMMERCE, DISTANCE, CADEAU):
        raise ValueError(f"unknown kind {i.genre}, choose among {COMMERCE}, {DISTANCE}, {CADEAU}")
    if not i.marchandises or any(m.valeur <= 0 or m.quantite < 1 for m in i.marchandises):
        raise Irregularite("Une déclaration en douane porte au moins une marchandise, avec sa valeur et sa quantité")
    if min(i.transport_avant, i.transport_apres) < 0:
        raise Irregularite("Un transport ne coûte pas moins que rien")
    if inconnues := {m.position for m in i.marchandises} - set(regles.positions):
        raise Irregularite(f"Position absente de l'extrait du tarif : {', '.join(sorted(inconnues))}")
    prix = sum(m.valeur for m in i.marchandises)
    if i.genre == CADEAU and prix <= regles.cadeau:
        return Liquidation(prix, 0.0, {}, 0.0, 0.0, 0.0, (f"Cadeau d'au plus {regles.cadeau} € : rien à payer",))
    distance = i.genre == DISTANCE
    vifs = [f for f in regles.forfaits if distance and f.vaut(i.jour, prix)]
    droit_forfaitaire = next((f for f in vifs if f.droit), None)
    droits, bases, detail = 0.0, {}, []
    categories: set[str] = set()
    for m in i.marchandises:
        p = regles.positions[m.position]
        valeur = m.valeur + i.transport_avant * m.valeur / prix
        if m.taux_preference is None and droit_forfaitaire:
            du = 0.0 if m.position in categories else droit_forfaitaire.montant
            categories.add(m.position)
            comment = f"forfait de {droit_forfaitaire.montant} € par catégorie"
        elif m.taux_preference is None and prix <= regles.franchise:
            du, comment = 0.0, f"franchise jusqu'à {regles.franchise} €"
        else:
            taux = p.taux if m.taux_preference is None else m.taux_preference
            du = taux * valeur
            if m.taux_preference is None:
                du = max(du, (p.minimum or 0.0) * m.quantite)
                du = du if p.maximum is None else min(du, p.maximum * m.quantite)
            comment = f"{100 * taux:g} %".replace(".", ",") + (f", origine {m.origine}" if m.taux_preference is not None else "")
        du = arrondi(du, 0.01)
        droits += du
        taux_tva = regles.tva if p.tva is None else p.tva
        bases[taux_tva] = bases.get(taux_tva, 0.0) + valeur + du + i.transport_apres * m.valeur / prix
        detail.append(f"{p.nom} : valeur en douane {valeur:.2f}, droits {du:.2f} ({comment})".replace(".", ","))
    nombre = len({m.position for m in i.marchandises})
    forfaits = {f.nom: round(f.montant * nombre, 2) for f in vifs if not f.droit}
    premiere = regles.positions[i.marchandises[0].position]
    bases[regles.tva if premiere.tva is None else premiere.tva] += sum(forfaits.values())
    tva = sum(arrondi(t * b, 0.01) for t, b in bases.items())
    verifier = ["La position, l'origine et la valeur déclarées", "Le taux de TVA de chaque marchandise"]
    if any(m.taux_preference is not None for m in i.marchandises):
        verifier.append("La preuve d'origine et le taux de l'accord commercial")
    return Liquidation(
        round(prix + i.transport_avant, 2), round(droits, 2), forfaits, round(sum(bases.values()), 2), round(tva, 2),
        0.0 if i.assujetti else round(tva, 2), tuple(detail), tuple(verifier),
    )  # fmt: skip


def pour_la_tva(liquidations: Sequence[Liquidation]) -> dict[str, float]:
    """What a firm writes on its VAT return for its imports: the tax is both due and deductible, so that nothing is advanced."""
    return {
        "importations": round(sum(x.base_tva for x in liquidations), 2),
        "tva_payee": round(sum(x.tva for x in liquidations), 2),
    }


def echeances(regles: ReglesDouane, entree: date, notification: date) -> tuple[date, date]:
    """The last day to pay a debt, and the last day to ask it back. A debt notified too late is not owed."""
    if notification > regles.notification.fin(entree):
        raise Irregularite(f"Cette dette ne peut plus être notifiée depuis le {regles.notification.fin(entree):%d/%m/%Y}")
    return regles.paiement.fin(notification), regles.remboursement.fin(notification)


def flux(
    regles: ReglesDouane, annee: int, liquidations: Sequence[Liquidation], payeur: str, etat: str, union: str
) -> list[Ecriture]:
    """Who receives the money that customs collect, in millions: part of the duties belongs to the union."""
    droits = sum(x.droits for x in liquidations)
    parts = [
        (union, "D2", "Droits de douane", droits * float(regles.part_union)),
        (etat, "D2", "Droits de douane, frais de perception", droits * (1 - float(regles.part_union))),
        (etat, "D2", "Autres taxes à l'importation", sum(sum(x.forfaits.values()) for x in liquidations)),
        (etat, "D211", "TVA à l'importation", sum(x.tva_a_la_douane for x in liquidations)),
    ]
    return [Ecriture(annee, payeur, vers, op, m / 1e6, detail=nom) for vers, op, nom, m in parts if m]
