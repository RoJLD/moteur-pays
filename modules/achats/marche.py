"""One purchase, from the need to the last payment, with every date and every reason kept.

The estimated amount gives the procedure; the procedure says what must be published, for how long, and when to sign. Offers
stay closed until the last day to answer. Marks are given by people, the arithmetic is done here, and a tie is reported as one.
Amounts are before tax, except in the books, which hold what is really paid.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from modules.achats.depense import Depense
from modules.achats.regles import Procedure, ReglesAchats, ecrire, exact, pourcent
from modules.comptabilite.livre import Comptes
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite, lire_part

PRIX = "prix"
# (person, bidders, day) to why that person should stay out, in French; empty when nothing is known
Interets = Callable[[str, Sequence[str], date], list[str]]


@dataclass(frozen=True)
class Critere:
    """`prix` is computed from the amounts; any other one is marked from 0 to 100 by whoever compares the offers."""

    nom: str
    poids: Fraction

    def __post_init__(self):
        object.__setattr__(self, "poids", lire_part(self.poids))


@dataclass(frozen=True)
class Lot:
    estimation: Decimal
    a_part: bool = False  # treated on its own amount, as the rules on small lots allow

    def __post_init__(self):
        object.__setattr__(self, "estimation", exact(self.estimation))


@dataclass
class Offre:
    entreprise: str
    montant: Decimal
    jour: date
    notes: dict[str, dict[str, int]] = field(default_factory=dict)  # criterion to evaluator to mark
    ecartee: str | None = None


@dataclass
class Marche:
    regles: ReglesAchats
    acheteur: str
    objet: str
    categorie: str
    besoin: date  # the day the need was written down
    estimation: Decimal
    criteres: tuple[Critere, ...] = (Critere(PRIX, "1"),)
    famille: str = ""  # purchases of the same kind are added up, see `controles.py`
    duree_mois: int = 0
    lots: tuple[Lot, ...] = ()  # the whole operation, this one included
    lot: int | None = None  # rank of this one, from 0
    interets: Interets | None = None
    calendrier: Calendrier = CALENDRIER_ORDINAIRE
    evenements: list[dict] = field(default_factory=list)
    depense: Depense | None = None

    def __post_init__(self):
        self.estimation = exact(self.estimation)
        self.criteres = tuple(self.criteres)
        if self.estimation <= 0:
            raise Irregularite("Un besoin s'estime avant de choisir la procédure")
        if sum(c.poids for c in self.criteres) != 1:
            raise Irregularite("Les poids des critères doivent faire 1")
        if len({c.nom for c in self.criteres}) != len(self.criteres):
            raise Irregularite("Un critère est cité deux fois")
        if self.lots and (self.lot is None or self.lots[self.lot].estimation != self.estimation):
            raise Irregularite("L'estimation doit être celle du lot")
        self._offres: dict[str, Offre] = {}
        self.code_procedure = self._procedure()

    # --- The procedure

    def _procedure(self) -> str:
        total = sum((x.estimation for x in self.lots), Decimal(0)) or self.estimation
        if self.lots and self.lots[self.lot].a_part:
            r = self.regles.petits_lots
            if r is None or self.categorie not in r.plafonds:
                raise Irregularite("Les règles ne permettent pas de traiter un lot à part")
            a_part = [x.estimation for x in self.lots if x.a_part]
            if max(a_part) >= r.plafonds[self.categorie] or sum(a_part) > r.part * Fraction(total):
                raise Irregularite(
                    f"Un lot traité à part vaut moins de {ecrire(r.plafonds[self.categorie], self.regles.monnaie)}, "
                    f"et tous ensemble au plus {pourcent(r.part)} de l'opération"
                )
            total = self.estimation
        return self.regles.procedure(self.acheteur, self.categorie, total, self.besoin)

    @property
    def procedure(self) -> Procedure:
        return self.regles.procedures[self.code_procedure]

    def _noter(self, jour: date, genre: str, inscrit_le: date | None = None, **contenu) -> None:
        tard = {"inscrit_le": inscrit_le} if inscrit_le else {}
        self.evenements.append({"jour": jour, "genre": genre} | tard | contenu)

    def _apres(self, jour: date, inscrit_le: date | None = None) -> None:
        """Called before anything changes, so that a refused step leaves no trace. What counts is the day it is written down."""
        dernier = self.evenements[-1] if self.evenements else {"jour": self.besoin}
        if (inscrit_le or jour) < (dernier.get("inscrit_le") or dernier["jour"]):
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")

    def _tous(self, genre: str) -> list[dict]:
        return [e for e in self.evenements if e["genre"] == genre]

    def _dernier(self, genre: str) -> dict | None:
        return next(iter(self._tous(genre)[::-1]), None)

    def _ouvert(self, jour: date) -> None:
        self._apres(jour)
        if self._dernier("abandon"):
            raise Irregularite("Cet achat a été abandonné")
        if self._dernier("signature"):
            raise Irregularite("Le marché est déjà signé")

    def _signe(self, jour: date, inscrit_le: date | None = None) -> dict:
        self._apres(jour, inscrit_le)
        if (s := self._dernier("signature")) is None or jour < s["jour"]:
            raise Irregularite("Le marché n'est pas encore signé")
        return s

    def _libre(self, personne: str, jour: date) -> None:
        """Nobody marks, chooses or signs when they have an interest in one of the bidders."""
        if self.interets and (raisons := self.interets(personne, tuple(self._offres), jour)):
            raise Irregularite(f"{personne} doit se retirer : {', '.join(raisons)}")

    # --- Before the choice

    def dispenser(self, jour: date, cas: str, motif: str, auteur: str) -> None:
        """Do without competition for one of the reasons the rules list, to be explained each time."""
        self._ouvert(jour)
        if cas not in self.regles.dispenses:
            raise Irregularite(f"Cas de dispense inconnu : {cas}. Au choix : {', '.join(self.regles.dispenses) or 'aucun'}")
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Une dispense de mise en concurrence dit pourquoi, et qui l'a décidée")
        self._noter(jour, "dispense", cas=cas, motif=motif, auteur=auteur)

    @property
    def en_concurrence(self) -> bool:
        return self.procedure.concurrence and not self._dernier("dispense")

    def publier(self, jour: date, supports: Sequence[str], limite: date) -> None:
        """Send the notice. `limite` is the last day to answer."""
        self._ouvert(jour)
        if self._offres:
            raise Irregularite("Des offres sont déjà arrivées")
        vus = {s.casefold() for s in supports}
        if manquants := [p for p in self.procedure.publicite if not vus & {x.casefold() for x in p.split(" ou ")}]:
            raise Irregularite(f"Publicité obligatoire : {', '.join(manquants)}")
        if self.procedure.reception and limite < (tot := self.procedure.reception.fin(jour, self.calendrier)):
            raise Irregularite(f"Les entreprises ont jusqu'au {tot:%d/%m/%Y} au moins pour répondre")
        if limite < jour:
            raise Irregularite("La date limite précède la publication")
        self._noter(jour, "avis", supports=tuple(supports), limite=limite)

    def recevoir(self, jour: date, entreprise: str, montant) -> None:
        self._ouvert(jour)
        avis = self._dernier("avis")
        if self.en_concurrence and self.procedure.publicite and avis is None:
            raise Irregularite("Publier l'avis avant de recevoir des offres")
        if avis and jour > avis["limite"]:
            raise Irregularite(f"Offre arrivée après la date limite du {avis['limite']:%d/%m/%Y}")
        if entreprise in self._offres:
            raise Irregularite(f"{entreprise} a déjà déposé une offre")
        if (m := exact(montant)) <= 0:
            raise Irregularite("Une offre porte un prix")
        self._offres[entreprise] = Offre(entreprise, m, jour)
        self._noter(jour, "offre", entreprise=entreprise)  # the amount stays closed until the last day

    def offres(self, jour: date) -> dict[str, Offre]:
        """The offers, once nobody can answer any more."""
        if (avis := self._dernier("avis")) and jour <= avis["limite"]:
            raise Irregularite(f"Les offres restent fermées jusqu'au {avis['limite']:%d/%m/%Y} inclus")
        return self._offres

    def _comparer(self, jour: date, entreprise: str, auteur: str) -> Offre:
        self._ouvert(jour)
        offres = self.offres(jour)
        if self._dernier("choix"):
            raise Irregularite("Le choix est déjà fait")
        if entreprise not in offres:
            raise Irregularite(f"Aucune offre de {entreprise}")
        self._libre(auteur, jour)
        return offres[entreprise]

    def ecarter(self, jour: date, entreprise: str, motif: str, auteur: str) -> None:
        offre = self._comparer(jour, entreprise, auteur)
        if not motif.strip():
            raise Irregularite("Écarter une offre demande un motif")
        offre.ecartee = motif
        self._noter(jour, "offre écartée", entreprise=entreprise, motif=motif, auteur=auteur)

    def noter(self, jour: date, entreprise: str, critere: str, note: int, auteur: str) -> None:
        offre = self._comparer(jour, entreprise, auteur)
        if critere not in {c.nom for c in self.criteres} - {PRIX}:
            raise Irregularite(f"Critère non annoncé, ou calculé : {critere}")
        if type(note) is not int or not 0 <= note <= 100:
            raise Irregularite("Une note va de 0 à 100")
        offre.notes.setdefault(critere, {})[auteur] = note
        self._noter(jour, "note", entreprise=entreprise, critere=critere, note=note, auteur=auteur)

    def classement(self, jour: date) -> list[tuple[str, Fraction]]:
        """Offers from best to worst, out of 100. The lowest price gets 100, the others in proportion."""
        en_lice = [o for o in self.offres(jour).values() if o.ecartee is None]
        if not en_lice:
            return []
        moins_cher, totaux = Fraction(min(o.montant for o in en_lice)), []
        for o in en_lice:
            total = Fraction(0)
            for c in self.criteres:
                if c.nom == PRIX:
                    note = 100 * moins_cher / Fraction(o.montant)
                elif notes := o.notes.get(c.nom):
                    note = Fraction(sum(notes.values()), len(notes))
                else:
                    raise Irregularite(f"{o.entreprise} n'a pas de note pour le critère {c.nom}")
                total += c.poids * note
            totaux.append((o.entreprise, total))
        return sorted(totaux, key=lambda x: -x[1])

    # --- The choice

    def attribuer(self, jour: date, entreprise: str, auteur: str, motif: str = "") -> None:
        """Choose the best offer. A tie, or too few offers, is settled by a person who says why."""
        self._comparer(jour, entreprise, auteur)
        classement = self.classement(jour)
        premiers = [e for e, total in classement if total == classement[0][1]]
        if entreprise not in premiers:
            raise Irregularite(f"L'offre la mieux classée est celle de {', '.join(premiers) or 'personne'}")
        if len(premiers) > 1 and not motif.strip():
            raise Irregularite(f"Égalité entre {', '.join(premiers)} : dire ce qui les départage")
        if self.en_concurrence and len(self._offres) < self.procedure.offres and not motif.strip():
            raise Irregularite(f"{len(self._offres)} offres pour {self.procedure.offres} attendues : dire pourquoi")
        self._noter(jour, "choix", entreprise=entreprise, auteur=auteur, motif=motif)

    def informer(self, jour: date) -> dict[str, str]:
        """Tell the others that they lost, and why. Returns what to write to each."""
        self._ouvert(jour)
        if (choix := self._dernier("choix")) is None:
            raise Irregularite("Aucune offre n'est encore choisie")
        notes, lettres = dict(self.classement(jour)), {}
        gagnante = choix["entreprise"]
        for e, o in self._offres.items():
            if e != gagnante:
                raison = f"offre écartée : {o.ecartee}" if o.ecartee else f"note de {_note(notes[e])} sur 100"
                lettres[e] = f"{raison} ; offre retenue : {gagnante}, {_note(notes[gagnante])} sur 100"
        self._noter(jour, "information", lettres=lettres)
        return lettres

    def signable_apres(self) -> date | None:
        """The last day of the wait that leaves the others time to go to court. None when there is no wait."""
        if not (self.en_concurrence and self.procedure.attente and len(self._offres) > 1):
            return None
        if (info := self._dernier("information")) is None:
            raise Irregularite("Informer d'abord les entreprises qui n'ont pas été retenues")
        return self.procedure.attente.fin(info["jour"], self.calendrier)

    def abandonner(self, jour: date, motif: str, auteur: str) -> None:
        self._ouvert(jour)
        if not motif.strip():
            raise Irregularite("Un abandon dit pourquoi")
        self._noter(jour, "abandon", motif=motif, auteur=auteur)

    def signer(self, jour: date, auteur: str, comptes: Comptes, compte: str, tva: str | Fraction = "0") -> None:
        """Sign, once the money is set aside in the books. `tva` is the share of tax added to the price."""
        self._ouvert(jour)
        if (choix := self._dernier("choix")) is None:
            raise Irregularite("Aucune offre n'est encore choisie")
        self._libre(auteur, jour)
        if (attente := self.signable_apres()) and jour <= attente:
            raise Irregularite(
                f"Signature possible après le {attente:%d/%m/%Y} : les autres entreprises peuvent contester d'ici là"
            )
        montant = self._offres[choix["entreprise"]].montant
        if not self.lots and not self.procedure.concurrence and not self._dernier("dispense"):
            code = self.regles.procedure(self.acheteur, self.categorie, montant, self.besoin)
            if (voulue := self.regles.procedures[code]).concurrence:
                prix = ecrire(montant, self.regles.monnaie)
                raise Irregularite(f"L'offre, {prix}, dépasse ce qui s'achète sans mise en concurrence : « {voulue.nom} »")
        depense = Depense(comptes, compte, choix["entreprise"], self.objet)
        self.tva = lire_part(tva)
        depense.engager(jour, self._ttc(montant, comptes), auteur)
        self.depense = depense
        self._noter(jour, "signature", entreprise=choix["entreprise"], montant=montant, auteur=auteur)

    def _ttc(self, montant: Decimal, comptes: Comptes | None = None) -> Decimal:
        exact_ = Fraction(montant) * (1 + self.tva)
        pas = Decimal(1).scaleb(-(comptes or self.depense.comptes).regles.decimales)
        return (Decimal(exact_.numerator) / Decimal(exact_.denominator)).quantize(pas, ROUND_HALF_UP)

    # --- Carrying it out

    @property
    def abandonne(self) -> bool:
        return self._dernier("abandon") is not None

    @property
    def titulaire(self) -> str | None:
        return (self._dernier("signature") or {}).get("entreprise")

    @property
    def montant(self) -> Decimal:
        """Before tax, changes included."""
        signature = self._dernier("signature")
        return sum((m["ecart"] for m in self._tous("modification")), signature["montant"] if signature else Decimal(0))

    def modifier(self, jour: date, ecart, fondement: str, motif: str, auteur: str) -> None:
        """Change the amount of a signed contract, on one of the grounds of the rules and within its limit."""
        signature, ecart = self._signe(jour), exact(ecart)
        if (m := self.regles.modifications.get(fondement)) is None or self.categorie not in m.parts:
            raise Irregularite(f"Fondement inconnu : {fondement}. Au choix : {', '.join(self.regles.modifications) or 'aucun'}")
        if not motif.strip():
            raise Irregularite("Une modification dit pourquoi")
        self._libre(auteur, jour)
        passees = sum((x["ecart"] for x in self._tous("modification") if x["fondement"] == fondement), Decimal(0))
        porte = abs(ecart + passees) if m.cumul else abs(ecart)
        plafond = m.parts[self.categorie] * Fraction(signature["montant"])
        if porte > plafond or (m.strict and porte == plafond):
            raise Irregularite(
                f"{m.nom} : {pourcent(m.parts[self.categorie])} du montant de départ au plus. Au-delà, il faut un nouveau marché"
            )
        if m.sous and (seuil := self.regles.seuil(m.sous, self.acheteur, self.categorie, self.besoin)) and porte >= seuil:
            raise Irregularite(f"{m.nom} : la modification atteint le seuil de {ecrire(seuil, self.regles.monnaie)}")
        self.depense.changer(jour, self._ttc(self.montant + ecart), motif, auteur)
        self._noter(jour, "modification", ecart=ecart, fondement=fondement, motif=motif, auteur=auteur)

    def constater(self, jour: date, montant, objet: str, auteur: str) -> None:
        """Certify that work was done or goods arrived, for an amount before tax. Only then can it be billed."""
        self._signe(jour)
        m = exact(montant)
        if m <= 0 or self.constate + m > self.montant:
            raise Irregularite(f"Il reste {ecrire(self.montant - self.constate, self.regles.monnaie)} à exécuter")
        self._noter(jour, "service fait", montant=m, objet=objet, auteur=auteur)

    @property
    def constate(self) -> Decimal:
        return sum((e["montant"] for e in self._tous("service fait")), Decimal(0))

    @property
    def facture(self) -> Decimal:
        """Billed before tax, without the bills undone in the books."""
        annulees = self.depense.comptes.annulees
        return sum((e["montant"] for e in self._tous("facture") if e["numero"] not in annulees), Decimal(0))

    def facturer(self, jour: date, montant, piece: str, auteur: str, inscrit_le: date | None = None) -> str:
        """Accept a bill, before tax. `jour` is when it was received, from which the time to pay runs.

        `inscrit_le` is the day it is entered, when that is later. Returns its number.
        """
        self._signe(jour, inscrit_le)
        m, avant = exact(montant), self.facture
        if m <= 0 or avant + m > self.constate:
            raise Irregularite("Une facture ne dépasse pas ce qui a été livré ou réalisé")
        echeance = self.regles.paiement.delai.fin(jour, self.calendrier)
        # The tax is rounded on the running total, so that the bills add up to the contract.
        ttc = self._ttc(avant + m) - self.depense.montant(self.depense.du)
        numero = self.depense.ordonner(jour, ttc, self.objet, piece, auteur, echeance, inscrit_le)
        self._noter(jour, "facture", inscrit_le, numero=numero, montant=m, echeance=echeance)
        return numero

    def payer(self, jour: date, numero: str, tresorerie: str, auteur: str, inscrit_le: date | None = None) -> Decimal | None:
        """Pay a bill in full. Returns what is owed on top when it is late, or None when the rate of that period is unknown."""
        self._signe(jour, inscrit_le)
        self.depense.payer(jour, numero, tresorerie, auteur, inscrit_le=inscrit_le)
        facture = self.depense.comptes.factures[numero]
        retard = self.regles.paiement.penalite(self.depense.montant(facture.montant), facture.echeance, jour)
        self._noter(jour, "paiement", inscrit_le, numero=numero, retard=retard)
        return retard

    def terminer(self, jour: date, auteur: str) -> None:
        """Accept the whole and free the credits left."""
        self._signe(jour)
        if self._dernier("fin"):
            raise Irregularite("Ce marché est déjà terminé")
        if self.facture < self.constate:
            raise Irregularite("Une partie de ce qui a été réalisé n'est pas encore facturée")
        self.depense.terminer(jour, "marché terminé", auteur)
        self._noter(jour, "fin", auteur=auteur)

    def fiche(self) -> Mapping[str, object] | None:
        """What anyone may read of a signed contract, from the amount set by the rules. None below it."""
        if (s := self._dernier("signature")) is None:
            return None
        if self.regles.publication is None or s["montant"] < self.regles.publication:
            return None
        dispense = self._dernier("dispense")
        return {
            "objet": self.objet, "categorie": self.regles.categories[self.categorie], "procedure": self.procedure.nom,
            "dispense": dispense and self.regles.dispenses[dispense["cas"]], "offres": len(self._offres),
            "titulaire": s["entreprise"], "signature": s["jour"], "montant": s["montant"], "duree_mois": self.duree_mois,
            "modifications": [{k: m[k] for k in ("jour", "ecart", "motif")} for m in self._tous("modification")],
        }  # fmt: skip


def _note(x: Fraction) -> str:
    return f"{float(x):.1f}".replace(".", ",")
