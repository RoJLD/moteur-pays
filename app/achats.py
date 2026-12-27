"""Purchases in the app, from the need to the last payment. The rules and the arithmetic are in `modules/achats`.

A purchase is kept whole after each step, in a table of its own, since offers must stay closed for a time. The chain only holds a
fingerprint of each step. What is promised, owed and paid goes in the books of the group, in the same go.
"""

import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from app.comptes import code, montant_exact, postes, tresorerie, un_choix
from app.demandes import coder, decoder
from app.gestes import Geste, verifier_saisie
from modules.achats.depense import Depense
from modules.achats.marche import PRIX, Critere, Marche, Offre
from modules.achats.regles import ReglesAchats, ReglesSubventions, ecrire
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import DEPENSE
from modules.deliberation.textes import empreinte
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite

SIMPLES = ("acheteur", "objet", "categorie", "besoin", "estimation", "famille", "duree_mois", "evenements")
CODE = re.compile(r"A\d+")


def geler_depense(d: Depense | None) -> dict | None:
    return d and {k: v for k, v in vars(d).items() if k != "comptes"}


def geler(m: Marche) -> dict:
    """All there is to know of a purchase, but the rules and the books."""
    return {k: getattr(m, k) for k in SIMPLES} | {
        "criteres": [[c.nom, str(c.poids)] for c in m.criteres],
        "offres": [vars(o) for o in m._offres.values()],
        "tva": str(m.tva) if hasattr(m, "tva") else None,
        "depense": geler_depense(m.depense),
        "retraits": m.retraits,
    }


class Achat(Marche):
    """A purchase that also knows who said they have a link with one of the bidders."""

    retraits: dict[str, str]

    def __post_init__(self):
        self.retraits = {}
        self.interets = lambda personne, entreprises, jour: [self.retraits[personne]] if personne in self.retraits else []
        super().__post_init__()

    def se_retirer(self, jour: date, personne: str, motif: str) -> None:
        self._ouvert(jour)
        if personne in self.retraits:
            raise Irregularite("Vous vous êtes déjà retiré de ce choix")
        self.retraits[personne] = motif
        self._noter(jour, "retrait", auteur=personne, motif=motif)


def degeler(regles: ReglesAchats, x: dict, comptes: Comptes) -> Achat:
    m = Achat(regles, **{k: x[k] for k in SIMPLES}, criteres=tuple(Critere(*c) for c in x["criteres"]))
    m._offres = {o["entreprise"]: Offre(**o) for o in x["offres"]}
    m.retraits = x["retraits"]
    if x["tva"] is not None:
        m.tva = Fraction(x["tva"])
    if x["depense"]:
        m.depense = Depense(comptes, **x["depense"])
    return m


class EtatAchats:
    def __init__(self):
        super().__init__()
        self.regles_achats: ReglesAchats | None = None  # none for a group that has no such rules
        self.regles_subventions: ReglesSubventions | None = None
        self.scelles_achats: dict[str, list[str]] = {}

    def _achat_ecrit(self, c, auteur, jour) -> None:
        self.scelles_achats.setdefault(c["achat"], []).append(c["scelle"])


# --- What each form asks and does


@dataclass
class Etabli:
    """What a form works on. `m` is None before the purchase exists."""

    regles: ReglesAchats
    comptes: Comptes
    jour: date
    m: Achat | None = None

    def dit(self, montant: Decimal) -> str:
        return ecrire(montant, self.regles.monnaie)

    # Where the purchase stands

    @property
    def ouvert(self) -> bool:
        return not (self.m.abandonne or self.m.titulaire)

    @property
    def a_choisir(self) -> bool:
        return self.ouvert and not self.m._dernier("choix")

    @property
    def fermees(self) -> bool:
        """Whether someone can still answer, so that nobody may read the offers."""
        avis = self.m._dernier("avis")
        return avis is not None and self.jour <= avis["limite"]

    @property
    def en_cours(self) -> bool:
        return bool(self.m.titulaire) and not self.m._dernier("fin")

    def entreprises(self, toutes: bool = False) -> tuple[str, ...]:
        """Those whose offer can be compared."""
        if not self.a_choisir or self.fermees:
            return ()
        return tuple(o.entreprise for o in self.m._offres.values() if toutes or o.ecartee is None)

    def impayees(self) -> dict[str, str]:
        factures = [] if self.m.depense is None else [self.comptes.factures[n] for n in self.m.depense.factures]
        return {f"{f.numero} {self.comptes.regles.ecrire_montant(f.reste)}": f.numero for f in factures if f.reste}


def _inverse(choix: dict[str, str]) -> dict[str, str]:
    return {nom: k for k, nom in choix.items()}


def _besoin(x: Etabli) -> tuple[Champ, ...]:
    critere = (Champ("critere", "Critère"), Champ("poids", "Poids, en %", NOMBRE, minimum=0))
    return (
        Champ("objet", "Ce qu'il faut acheter"),
        *un_choix("categorie", "Genre d'achat", tuple(x.regles.categories.values())),
        *un_choix("acheteur", "Qui achète", tuple(x.regles.acheteurs.values())),
        Champ("estimation", "Montant estimé, hors taxe", NOMBRE, minimum=0, raison="Pour tout le besoin : c'est lui qui donne la procédure"),
        Champ("famille", "Famille d'achat", obligatoire=False, raison="Un mot, toujours le même, pour voir si un besoin a été découpé"),
        Champ("duree", "Durée, en mois", NOMBRE, minimum=0, obligatoire=False),
        Champ("criteres", "Critères de choix", LISTE, champs=critere, raison="Le total fait 100 %. « prix » se calcule seul, les autres se notent"),
    )  # fmt: skip


def _part(valeur: float) -> Fraction:
    return Fraction(Decimal(str(valeur))) / 100


def _entier(valeur: float, quoi: str) -> int:
    if valeur != int(valeur):
        raise Irregularite(f"{quoi} : un nombre entier")
    return int(valeur)


def _creer(x: Etabli, v: dict, par: str) -> None:
    criteres = tuple(Critere(PRIX if y["critere"].casefold() == PRIX else y["critere"], _part(y["poids"])) for y in v["criteres"])
    acheteur = _inverse(x.regles.acheteurs)[v["acheteur"]] if "acheteur" in v else ""
    x.m = Achat(
        x.regles, acheteur, v["objet"], _inverse(x.regles.categories)[v["categorie"]], x.jour, montant_exact(x.comptes, v["estimation"]),
        criteres, v.get("famille", ""), _entier(v.get("duree", 0), "Durée"),
    )  # fmt: skip


def _avis(x: Etabli) -> tuple[Champ, ...]:
    if not x.a_choisir or not x.m.en_concurrence or x.m._offres:
        return ()
    ligne = (Champ("support", "Où"),)
    return (
        Champ("supports", "Publié dans", LISTE, champs=ligne, raison=f"À faire : {', '.join(x.m.procedure.publicite)}" if x.m.procedure.publicite else "Au choix"),
        Champ("limite", "Dernier jour pour répondre", DATE),
    )  # fmt: skip


def _avis_au_depart(x: Etabli) -> dict:
    p = x.m.procedure
    supports = [{"support": y.split(" ou ")[0]} for y in p.publicite]
    return {"supports": supports} | ({"limite": p.reception.fin(x.jour, x.m.calendrier)} if p.reception else {})


def _offre(x: Etabli) -> tuple[Champ, ...]:
    avis = x.m._dernier("avis")
    if not x.a_choisir or (avis and x.jour > avis["limite"]) or (x.m.en_concurrence and x.m.procedure.publicite and not avis):
        return ()
    return Champ("entreprise", "Entreprise"), Champ("montant", "Montant, hors taxe", NOMBRE, minimum=0)


def _a_noter(x: Etabli) -> list[str]:
    return [c.nom for c in x.m.criteres if c.nom != PRIX]


def _notes(x: Etabli) -> tuple[Champ, ...]:
    entreprises, criteres = x.entreprises(), tuple(_a_noter(x))
    if not entreprises or not criteres:
        return ()
    ligne = (
        *un_choix("entreprise", "Entreprise", entreprises),
        *un_choix("critere", "Critère", criteres),
        Champ("note", "Note, de 0 à 100", NOMBRE, minimum=0),
    )
    return (Champ("notes", "Note", LISTE, champs=ligne, raison="Plusieurs personnes peuvent noter : la moyenne compte"),)


def _notes_au_depart(x: Etabli) -> dict:
    return {"notes": [{"entreprise": o, "critere": c} for o in x.entreprises() for c in _a_noter(x)]}


def _noter(x: Etabli, v: dict, par: str) -> None:
    for y in v["notes"]:
        x.m.noter(x.jour, y["entreprise"], y["critere"], _entier(y["note"], "Note"), par)


def classement(x: Etabli) -> list[tuple[str, Fraction]] | None:
    """None while offers are closed, or a mark is missing."""
    try:
        return x.m.classement(x.jour)
    except Irregularite:
        return None


MOTIF = Champ("motif", "Pourquoi")


def _choisir(x: Etabli) -> tuple[Champ, ...]:
    lus = classement(x) if x.entreprises() else None
    if not lus:
        return ()
    motif = Champ("motif", "Pourquoi", obligatoire=False, raison="À dire en cas d'égalité, ou s'il y a trop peu d'offres")
    return *un_choix("entreprise", "Entreprise", tuple(e for e, _ in lus)), motif


def _confirmer(titre: str, quand: Callable[[Etabli], bool]) -> Callable:
    return lambda x: (Champ("certain", titre, OUI_NON),) if quand(x) else ()


def _confirme(action: Callable) -> Callable:
    def faire(x: Etabli, v: dict, par: str):
        if not v["certain"]:
            raise Irregularite("Rien n'est fait tant que vous répondez non")
        return action(x, par)

    return faire


def _a_informer(x: Etabli) -> bool:
    return x.ouvert and bool(x.m._dernier("choix")) and len(x.m._offres) > 1 and not x.m._dernier("information")


def _informer(x: Etabli, par: str) -> str:
    x.m.informer(x.jour)
    return "Écrivez aujourd'hui aux entreprises non retenues : ce qu'il faut leur dire est sur cette page"


def _signature(x: Etabli) -> tuple[Champ, ...]:
    if not x.ouvert or not x.m._dernier("choix"):
        return ()
    tva = Champ("tva", "TVA, en %", NOMBRE, minimum=0, raison="0 si l'entreprise n'en facture pas")
    return *un_choix("compte", "Compte de dépense", postes(x.comptes, DEPENSE, True)), tva


def _modification(x: Etabli) -> tuple[Champ, ...]:
    raisons = tuple(r.nom for r in x.regles.modifications.values() if x.m.categorie in r.parts)
    if not x.en_cours or not raisons:
        return ()
    ecart = Champ("ecart", "Écart, hors taxe", NOMBRE, raison="200 ajoute, −200 retire")
    return ecart, *un_choix("fondement", "À quel titre", raisons), MOTIF


def _modifier(x: Etabli, v: dict, par: str) -> None:
    fondement = next(k for k, r in x.regles.modifications.items() if r.nom == v["fondement"])
    x.m.modifier(x.jour, montant_exact(x.comptes, v["ecart"]), fondement, v["motif"], par)


def _livraison(x: Etabli) -> tuple[Champ, ...]:
    if not x.en_cours or x.m.constate >= x.m.montant:
        return ()
    return Champ("montant", "Montant, hors taxe", NOMBRE, minimum=0), Champ("objet", "Ce qui est livré ou réalisé")


def aujourdhui(x) -> dict:
    return {"jour": x.jour}


def plus_tard(x, v: dict) -> date | None:
    """The day of entry, when what is entered happened before."""
    return None if v["jour"] == x.jour else x.jour


def _facture(x: Etabli) -> tuple[Champ, ...]:
    if not x.en_cours or x.m.facture >= x.m.constate:
        return ()
    piece = Champ("piece", "Justificatif", raison="Le numéro de la facture, ou D3 si elle est dans Documents")
    return Champ("jour", "Reçue le", DATE), Champ("montant", "Montant, hors taxe", NOMBRE, minimum=0), piece


def _paiement(x: Etabli) -> tuple[Champ, ...]:
    dues = tuple(x.impayees()) if x.en_cours else ()
    payee = Champ("jour", "Payée le", DATE)
    return (payee, *un_choix("numero", "Facture, taxe comprise", dues), *tresorerie(x.comptes)) if dues else ()


def _payer(x: Etabli, v: dict, par: str) -> str | None:
    retard = x.m.payer(v["jour"], code(v["numero"]), code(v["par"]), par, plus_tard(x, v))
    if retard is None:
        return "La facture est payée en retard. Une pénalité est due, mais le taux de cette période n'est pas connu"
    return f"La facture est payée en retard : {x.dit(retard)} de pénalité sont dus en plus" if retard else None


def _dispense(x: Etabli) -> tuple[Champ, ...]:
    cas = tuple(x.regles.dispenses.values()) if x.a_choisir and x.m.en_concurrence else ()
    return (*un_choix("cas", "Raison prévue par les règles", cas), MOTIF) if cas else ()


NOUVEAU = "nouveau"
OUVRIR = Geste(
    "Préparer un achat", "engager", _besoin, _creer, "Écrivez le besoin avant de choisir une entreprise. Son montant dit ce qu'il faut faire.",
    depart=lambda x: {"criteres": [{"critere": PRIX, "poids": 100}]},
)  # fmt: skip
GESTES_ACHATS = {
    "avis": Geste("Publier l'avis", "engager", _avis, lambda x, v, par: x.m.publier(x.jour, [y["support"] for y in v["supports"]], v["limite"]), "L'app garde les dates. Elle ne publie rien.", True, _avis_au_depart),
    "offre": Geste("Enregistrer une offre", "engager", _offre, lambda x, v, par: x.m.recevoir(x.jour, v["entreprise"], montant_exact(x.comptes, v["montant"])), courante=True),
    "notes": Geste("Noter les offres", "engager", _notes, _noter, "Une nouvelle note remplace la vôtre.", True, _notes_au_depart),
    "choix": Geste("Choisir l'entreprise", "engager", _choisir, lambda x, v, par: x.m.attribuer(x.jour, v["entreprise"], par, v.get("motif", "")), courante=True),
    "information": Geste("Prévenir les autres entreprises", "engager", _confirmer("Les lettres partent aujourd'hui", _a_informer), _confirme(_informer), courante=True),
    "signature": Geste("Signer", "engager", _signature, lambda x, v, par: x.m.signer(x.jour, par, x.comptes, code(v["compte"]), _part(v["tva"])), "L'argent est réservé dans les comptes. Selon vos règles, il faut assez de crédits au budget.", True),
    "livraison": Geste("Constater une livraison", "engager", _livraison, lambda x, v, par: x.m.constater(x.jour, montant_exact(x.comptes, v["montant"]), v["objet"], par), courante=True),
    "facture": Geste("Enregistrer une facture", "ordonner", _facture, lambda x, v, par: x.m.facturer(v["jour"], montant_exact(x.comptes, v["montant"]), v["piece"], par, plus_tard(x, v)) and None, "Elle ne dépasse pas ce qui est livré. Le délai de paiement part du jour où elle est reçue.", True, aujourdhui),
    "paiement": Geste("Payer une facture", "payer", _paiement, _payer, courante=True, depart=aujourdhui),
    "retrait": Geste("Me retirer de ce choix", "engager", lambda x: (Champ("motif", "Votre lien avec une des entreprises"),) if x.ouvert else (), lambda x, v, par: x.m.se_retirer(x.jour, par, v["motif"]), "Vous ne pourrez plus noter, choisir, ni signer pour cet achat."),
    "ecart": Geste("Écarter une offre", "engager", lambda x: (*un_choix("entreprise", "Entreprise", y), MOTIF) if (y := x.entreprises()) else (), lambda x, v, par: x.m.ecarter(x.jour, v["entreprise"], v["motif"], par)),
    "dispense": Geste("Se passer de mise en concurrence", "engager", _dispense, lambda x, v, par: x.m.dispenser(x.jour, _inverse(x.regles.dispenses)[v["cas"]], v["motif"], par)),
    "modification": Geste("Modifier le contrat", "engager", _modification, _modifier),
    "fin": Geste("Terminer", "engager", _confirmer("Tout est livré et facturé", lambda x: x.en_cours), _confirme(lambda x, par: x.m.terminer(x.jour, par)), "Les crédits qui restent sont rendus au budget."),
    "abandon": Geste("Abandonner", "engager", lambda x: (MOTIF,) if x.ouvert else (), lambda x, v, par: x.m.abandonner(x.jour, v["motif"], par)),
}  # fmt: skip


def statut(x: Etabli) -> str:
    m = x.m
    if m.abandonne:
        return "abandonné"
    if m.titulaire:
        return "terminé" if m._dernier("fin") else "en cours"
    if m._dernier("choix"):
        return "à signer"
    if x.fermees:
        return "offres attendues"
    return "à choisir" if m._offres else "en préparation"


class ActionsAchats:
    def achats_prevus(self) -> bool:
        """Whether this group buys or grants by its rules. Both need its books."""
        return bool(self.etat.regles_comptables and (self.etat.regles_achats or self.etat.regles_subventions))

    def _etabli(self, numero: str | None = None) -> Etabli:
        if self.etat.regles_achats is None:
            raise Irregularite("Les règles de ce groupe ne prévoient pas les achats")
        x = Etabli(self.etat.regles_achats, self._charger_comptes(), self.m.aujourdhui())
        if numero is not None:
            if numero not in self.etat.scelles_achats:
                raise Irregularite("Achat introuvable")
            x.m = degeler(x.regles, decoder(self.m.etapes_achat(numero)[-1])["achat"], x.comptes)
        return x

    def achat(self, qui: str, numero: str) -> Etabli:
        """To read. Every member may see what was bought and from whom; the offers are for those who keep the books."""
        self._exiger(qui, "lire")
        return self._etabli(numero)

    def achats(self, qui: str) -> dict[str, Etabli]:
        self._exiger(qui, "lire")
        return {n: self._etabli(n) for n in reversed(self.etat.scelles_achats)}

    def gestes_achat(self, qui: str, x: Etabli) -> dict[str, Geste]:
        return {k: f for k, f in GESTES_ACHATS.items() if self.peut(qui, f.droit) and f.champs(x)}

    def preparer_achat(self, qui: str) -> Etabli:
        self._exiger(qui, OUVRIR.droit)
        return self._etabli()

    def agir_achat(self, qui: str, numero: str | None, acte: str, valeurs: dict) -> tuple[str, str | None]:
        """Do one thing, in the books too when it takes money. Returns the number of the purchase and what to say."""
        f = OUVRIR if numero is None else GESTES_ACHATS[acte]
        self._exiger(qui, f.droit)
        with self._livre_ouvert(qui):
            x = self._etabli(numero)
            suite = f.faire(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)
            numero = numero or f"A{len(self.etat.scelles_achats) + 1}"
            contenu = coder({"achat": geler(x.m), "sel": secrets.token_hex(16)})
            self.m.garder_achat(numero, contenu)
            signe = {"signe": True} if acte == "signature" else {}
            self._noter(qui, "achat.ecrit", achat=numero, scelle=empreinte(contenu), **signe)
        return numero, suite

    def controler_achats(self) -> list[str]:
        return [
            f"L'achat {n} a été modifié hors de l'app"
            for n, scelles in self.etat.scelles_achats.items()
            if [empreinte(json.loads(t)) for t in self.m.etapes_achat(n)] != scelles
        ]
