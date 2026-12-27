"""Tax accounts in the app: declaring, correcting, paying, contesting, waiving. The rules and the arithmetic are in `modules/fiscalite`.

Who has an account, and what it holds, is private: both are kept apart, and the chain only holds the number of the account and a
sealed fingerprint of each step.
"""

import copy
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date

from app.chiffrage import Fiche
from app.comptes import un_choix
from app.demandes import coder, decoder
from app.gestes import Geste, verifier_saisie
from modules.deliberation.textes import empreinte
from modules.demarches.droit import Examen
from modules.fiscalite.compte import CENTIME, Cle, Compte, Creance
from modules.fiscalite.douane import (
    CADEAU,
    COMMERCE,
    DISTANCE,
    DOUANE,
    Importation,
    Liquidation,
    Marchandise,
    ReglesDouane,
    liquider,
    lire_douane,
)
from modules.fiscalite.impots import ANNEE, AVIS, IMPOTS, MOIS, Impot, lire_impot, lire_procedure
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite, construire, lire_fiche

REDEVABLE = "redevable"  # in place of a right: what only the person or the organisation taxed may do
ETABLIR, RECOUVRER, ENCAISSER = "instruire", "ordonner", "payer"
MOTIF = Champ("texte", "Pourquoi")
MOIS_NOMS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


@dataclass
class Ouvert:
    """A tax the group collects, as copied the day it was opened."""

    code: str
    impot: Impot
    ouvert: bool = True


def _lire(code: str, texte: str, procedure: str) -> Impot:
    """The dated rates are read in the repository and may have moved since: the tax is then the one of today, so that accounts still
    open."""
    try:
        fiche = lire_fiche(Fiche(f"{code}.toml", texte))
        fiche["procedure"] = lire_procedure(Fiche("procedure.toml", procedure))
        return construire(Impot, fiche, code)
    except ValueError:
        return lire_impot(IMPOTS / f"{code}.toml")


class EtatImpots:
    def __init__(self):
        super().__init__()
        self.impots: dict[str, Ouvert] = {}
        self.scelles_impots: dict[str, list[str]] = {}

    def _impot_ouvert(self, c, auteur, jour) -> None:
        if c["code"] in self.impots:
            self.impots[c["code"]].ouvert = True  # the accounts keep the rules they were opened with
        else:
            self.impots[c["code"]] = Ouvert(c["code"], _lire(c["code"], c["texte"], c["procedure"]))

    def _impot_ferme(self, c, auteur, jour) -> None:
        self.impots[c["code"]].ouvert = False

    def _impot_ecrit(self, c, auteur, jour) -> None:
        self.scelles_impots.setdefault(c["compte"], []).append(c["scelle"])


def nommer_periode(periode: str) -> str:
    annee, _, reste = periode.partition("-")
    if not reste:
        return annee
    return (
        f"{'1er' if reste[1] == '1' else reste[1] + 'e'} trimestre {annee}"
        if reste[0] == "T"
        else f"{MOIS_NOMS[int(reste) - 1]} {annee}"
    )


def periodes(impot: Impot, jour: date) -> list[str]:
    """The last ones that are over, the latest first."""
    if impot.periode == ANNEE:
        return [str(jour.year - n) for n in range(1, 4)]
    if impot.periode == MOIS:
        rangs = [12 * jour.year + jour.month - 1 - n for n in range(1, 13)]
        return [f"{r // 12}-{r % 12 + 1:02}" for r in rangs]
    rangs = [4 * jour.year + (jour.month - 1) // 3 - n for n in range(1, 7)]
    return [f"{r // 4}-T{r % 4 + 1}" for r in rangs]


# --- What each form asks and does


@dataclass
class Dossier:
    """What a form works on: a tax and a period, or one claim, correction or dispute of the account."""

    compte: Compte
    jour: date
    objet: str = ""
    cle: Cle | None = None
    ouverts: frozenset[str] = frozenset()

    def __post_init__(self):
        c, o = self.compte, self.objet
        if not o:
            return
        if re.fullmatch(r"C-\d+", o):
            self.cle = c.creance(o).cle
        elif re.fullmatch(r"R-\d+", o):
            self.cle = c._un("proposition", o)["cle"]
        elif re.fullmatch(r"L-\d+", o):
            self.cle = c.creance(c._un("réclamation", o)["creance"]).cle
        else:
            code, _, periode = o.partition(".")
            try:
                c._impot((code, periode))
            except ValueError:
                raise Irregularite("Impôt ou période introuvable") from None
            self.cle = (code, periode)

    @property
    def impot(self) -> Impot:
        return self.compte.impots[self.cle[0]]

    @property
    def genre(self) -> str:
        return self.objet[0] if self.objet[1:2] == "-" and self.objet[0] in "CRL" else "P"

    def dernier(self, genre: str) -> dict | None:
        return next(iter(reversed(self.compte._tous(genre, code=self.objet))), None)

    def permet(self, action: Callable[[Compte], object]) -> bool:
        """Whether the rules would accept this now: tried on a copy."""
        essai = Compte(self.compte.redevable, self.compte.impots, self.compte.calendrier, copy.deepcopy(self.compte.evenements))
        try:
            action(essai)
        except Irregularite:
            return False
        return True


def _bouton(
    question: str, action: Callable[[Compte, Dossier, str], object], dire: Callable[[object], str | None] = lambda _: None
):
    """A form with a single yes, shown only when the rules accept it."""

    def champs(x: Dossier) -> tuple[Champ, ...]:
        return (Champ("certain", question, OUI_NON),) if x.permet(lambda c: action(c, x, "essai")) else ()

    def faire(x: Dossier, v: dict, par: str) -> str | None:
        if not v["certain"]:
            raise Irregularite("Rien n'est fait tant que vous répondez non")
        return dire(action(x.compte, x, par))

    return champs, faire


def _avant(jour: date) -> str:
    return f"avant la fin du {jour:%d/%m/%Y}"


def _montant(nom: str = "Montant") -> Champ:
    return Champ("montant", nom, NOMBRE, minimum=0)


def _centimes(v: dict) -> float:
    return round(v["montant"], 2)


def _declaration(x: Dossier) -> tuple[Champ, ...]:
    ouverte = x.cle[0] in x.ouverts or x.compte._declaration(x.cle)
    if not ouverte or x.jour <= x.impot.fin(x.cle[1]) or x.compte._en_cours(x.cle):
        return ()
    return x.impot.champs


def dernieres_reponses(x: Dossier) -> dict:
    d = x.compte._declaration(x.cle)
    return copy.deepcopy(d["reponses"]) if d else {}


def _declarer(x: Dossier, v: dict, par: str) -> str:
    impot = x.compte.declarer(x.jour, *x.cle, v)
    suite = (
        "L'avis à payer viendra ensuite"
        if x.impot.etabli == AVIS
        else f"À payer {_avant(x.impot.a_payer(x.cle[1], calendrier=x.compte.calendrier))}"
    )
    return f"Votre déclaration est enregistrée. L'impôt est de {dit(impot)}" + (f". {suite}" if impot else "")


def _rectification(x: Dossier) -> tuple[Champ, ...]:
    c, p = x.compte, x.impot.procedure
    if x.jour <= x.impot.fin(x.cle[1]) or c._en_cours(x.cle) or x.jour > c.reprise(*x.cle):
        return ()
    if not c._declaration(x.cle):
        demande = next(iter(c._tous("mise en demeure", cle=x.cle)), None)
        if not c.manquantes(x.jour, [x.cle]):
            return ()
        if x.impot.mise_en_demeure and not (demande and x.jour > p.mise_en_demeure.fin(demande["jour"])):
            return ()
    garantie = Champ(
        "garantie",
        "Sans réponse à ses observations dans le délai, la rectification tombe",
        OUI_NON,
        raison="La loi protège ainsi les petites entreprises",
    )
    return *x.impot.champs, MOTIF, *un_choix("manquement", "Comment l'erreur est qualifiée", tuple(p.majorations)), garantie  # fmt: skip


def _rectifier(x: Dossier, v: dict, par: str) -> str:
    propres = {k: v.pop(k) for k in ("texte", "manquement", "garantie") if k in v}
    code = x.compte.proposer(x.jour, *x.cle, v, propres["texte"], par, propres.get("manquement"), propres["garantie"])
    return f"La rectification {code} est proposée. Rien n'est dû pour l'instant : la réponse est attendue {_avant(x.compte.limite_observations(code))}"


def _paiement(x: Dossier) -> tuple[Champ, ...]:
    principal = Champ("principal", "Payer l'impôt avant ses pénalités", OUI_NON, raison="Qui paie peut le demander")
    return Champ("jour", "Reçu le", DATE), _montant(), principal


def _payer(x: Dossier, v: dict, par: str) -> None:
    if v["jour"] > x.jour:
        raise Irregularite("Ce jour n'est pas encore arrivé")
    x.compte.payer(v["jour"], *x.cle, _centimes(v), principal=v["principal"])


def a_rendre(x: Dossier) -> tuple[float, float]:
    """What was overpaid, and what the credit of the period allows to give back."""
    return x.compte.trop_verse(*x.cle, x.jour), x.compte.demander_remboursement(*x.cle)


TROP, CREDIT = "Ce qui a été trop payé", "Le crédit de la période"


def _remboursement(x: Dossier) -> tuple[Champ, ...]:
    quoi = tuple(nom for nom, m in zip((TROP, CREDIT), a_rendre(x), strict=True) if m >= CENTIME)
    return (*un_choix("quoi", "Ce qui est rendu", quoi), _montant()) if quoi else ()


def _rembourser(x: Dossier, v: dict, par: str) -> None:
    quoi = v.get("quoi") or (TROP if a_rendre(x)[0] >= CENTIME else CREDIT)
    x.compte.rembourser(x.jour, *x.cle, _centimes(v), par, quoi == CREDIT)


def _reponse(x: Dossier) -> tuple[Champ, ...]:
    observations, reponse = x.dernier("observations"), x.dernier("réponse")
    if x.compte._en_cours(x.cle) is not x.compte._un("proposition", x.objet) or not observations:
        return ()
    if reponse and x.compte.evenements.index(reponse) > x.compte.evenements.index(observations):
        return ()
    return *x.impot.champs, MOTIF


def _repondre(x: Dossier, v: dict, par: str) -> None:
    motif = v.pop("texte")
    x.compte.repondre_observations(x.jour, x.objet, motif, par, v)


def _observations(x: Dossier) -> tuple[Champ, ...]:
    return (Champ("texte", "Ce que vous contestez"),) if x.permet(lambda c: c.observer(x.jour, x.objet, "essai")) else ()


def _reste(x: Dossier) -> float:
    return x.compte.situation(x.objet, x.jour).reste


def _echeancier(x: Dossier) -> tuple[Champ, ...]:
    if _reste(x) < CENTIME:
        return ()
    ligne = (Champ("jour", "Date", DATE), _montant())
    return (Champ("dates", "Paiement", LISTE, champs=ligne, raison=f"Le total fait {dit(_reste(x))}"),)


def _degrevement(x: Dossier) -> tuple[Champ, ...]:
    return (_montant("Impôt annulé"), MOTIF) if x.compte.situation(x.objet, x.jour).droits >= CENTIME else ()


IMPOT, PENALITES = "L'impôt lui-même", "Les majorations et les intérêts"


def _remise(x: Dossier) -> tuple[Champ, ...]:
    s = x.compte.situation(x.objet, x.jour)
    quoi = tuple(q for q, ok in ((PENALITES, s.accessoires >= CENTIME), (IMPOT, x.impot.remise and s.principal >= CENTIME)) if ok)
    if not quoi or x.compte._attente(x.objet):
        return ()
    # Always asked, even with one choice: waiving the tax and waiving its penalties are not the same decision.
    return Champ("quoi", "Ce qui est remis", "choix", choix=quoi), _montant(), MOTIF


def _reclamation(x: Dossier) -> tuple[Champ, ...]:
    droits = x.compte.situation(x.objet, x.jour).droits
    if not x.permet(lambda c: c.reclamer(x.jour, x.objet, droits, "essai")):
        return ()
    sursis = Champ(
        "sursis",
        "Ne pas payer cette part avant la réponse",
        OUI_NON,
        raison="Si la réclamation est refusée, les intérêts auront continué",
    )
    return _montant("Impôt contesté"), Champ("texte", "Ce que vous contestez, et pourquoi"), sursis  # fmt: skip


def _decision(x: Dossier) -> tuple[Champ, ...]:
    return () if x.compte._tous("décision", code=x.objet) else (_montant("Impôt annulé, 0 pour refuser"), MOTIF)


def _decider(x: Dossier, v: dict, par: str) -> str | None:
    recours = x.compte.decider(x.jour, x.objet, _centimes(v), v["texte"], par)
    return recours and f"La réponse est enregistrée. Le tribunal peut être saisi {_avant(recours)}"


def dit(montant: float) -> str:
    return f"{montant:,.2f} €".replace(",", "\u202f").replace(".", ",")


def _geste(titre: str, droit: str, question: str, action, dire=lambda _: None, aide: str = "", courante: bool = True) -> Geste:
    champs, faire = _bouton(question, action, dire)
    return Geste(titre, droit, champs, faire, aide, courante)


def _emettre(c: Compte, x: Dossier) -> str:
    code = c.emettre(x.jour, *x.cle)
    if code is None:
        raise Irregularite("Rien de plus n'est à demander pour cette période")
    return code


GESTES_PERIODE = {
    "declaration": Geste("Déclarer", REDEVABLE, _declaration, _declarer, "Pour déclarer moins qu'avant, faites plutôt une réclamation.", True, dernieres_reponses),
    "avis": _geste("Envoyer l'avis", ETABLIR, "L'impôt déclaré est demandé aujourd'hui", lambda c, x, par: _emettre(c, x)),
    "demeure": _geste("Demander la déclaration", ETABLIR, "La lettre part aujourd'hui", lambda c, x, par: c.mettre_en_demeure(x.jour, *x.cle), lambda j: f"La déclaration est attendue {_avant(j)}"),
    "rectification": Geste("Proposer une rectification", ETABLIR, _rectification, _rectifier, "Écrivez les chiffres tels qu'ils devraient être. La personne pourra répondre avant que rien ne soit dû.", False, lambda x: dernieres_reponses(x) | {"manquement": x.impot.procedure.bonne_foi}),
    "paiement": Geste("Enregistrer un paiement", ENCAISSER, _paiement, _payer, "L'app ne déplace pas d'argent : elle garde ce qui a été reçu.", True, lambda x: {"jour": x.jour, "principal": False}),
    "remboursement": Geste("Rendre de l'argent", ENCAISSER, _remboursement, _rembourser, courante=True),
}  # fmt: skip
GESTES_RECTIFICATION = {
    "observations": Geste("Répondre à la rectification", REDEVABLE, _observations, lambda x, v, par: x.compte.observer(x.jour, x.objet, v["texte"]), courante=True),
    "prorogation": _geste("Demander plus de temps", REDEVABLE, "Je demande plus de temps pour répondre", lambda c, x, par: c.proroger(x.jour, x.objet), lambda j: f"Vous pouvez répondre {_avant(j)}"),
    "reponse": Geste("Répondre aux observations", ETABLIR, _reponse, _repondre, "Gardez les chiffres proposés, ou baissez-les.", True, lambda x: copy.deepcopy((x.dernier("réponse") or x.compte._un("proposition", x.objet))["reponses"])),
    "recouvrement": _geste("Demander l'impôt rectifié", RECOUVRER, "L'impôt rectifié est demandé aujourd'hui", lambda c, x, par: c.recouvrer(x.jour, x.objet, par), lambda c: "L'impôt rectifié est demandé" if c else "Rien n'est à demander : la rectification est close"),
}  # fmt: skip
GESTES_CREANCE = {
    "reclamation": Geste("Contester", REDEVABLE, _reclamation, lambda x, v, par: x.compte.reclamer(x.jour, x.objet, _centimes(v), v["texte"], v["sursis"]) and None),
    "relance": _geste("Relancer", RECOUVRER, "La lettre part aujourd'hui", lambda c, x, par: c.relancer(x.jour, x.objet), lambda j: f"Le paiement est attendu {_avant(j)}"),
    "commandement": _geste("Mettre en demeure de payer", RECOUVRER, "La lettre part aujourd'hui", lambda c, x, par: c.commander(x.jour, x.objet), lambda j: f"Le paiement est attendu {_avant(j)}. La suite ne se fait pas dans l'app", courante=False),
    "echeancier": Geste("Accorder un échéancier", RECOUVRER, _echeancier, lambda x, v, par: x.compte.etaler(x.jour, x.objet, [(y["jour"], round(y["montant"], 2)) for y in v["dates"]], par)),
    "remise": Geste("Remettre une dette", RECOUVRER, _remise, lambda x, v, par: x.compte.remettre(x.jour, x.objet, _centimes(v), v["texte"], par, v["quoi"] == IMPOT), "Pour quelqu'un qui doit cette somme mais ne peut pas la payer."),
    "degrevement": Geste("Annuler un impôt qui n'était pas dû", ETABLIR, _degrevement, lambda x, v, par: x.compte.degrever(x.jour, x.objet, _centimes(v), v["texte"], par), "Ses majorations et ses intérêts partent avec lui."),
}  # fmt: skip
GESTES_RECLAMATION = {"decision": Geste("Répondre à la réclamation", ETABLIR, _decision, _decider, courante=True)}
GESTES_IMPOTS = {"P": GESTES_PERIODE, "R": GESTES_RECTIFICATION, "C": GESTES_CREANCE, "L": GESTES_RECLAMATION}


# --- Asking a return from someone


@dataclass
class Appel:
    """What the form that asks for a missing return works on."""

    redevables: dict[str, str]  # name to account
    declarations: dict[str, Cle]


def _appeler(x: Appel) -> tuple[Champ, ...]:
    if not x.redevables or not x.declarations:
        return ()
    return *_toujours("redevable", "À qui", x.redevables), *_toujours("declaration", "Quelle déclaration", x.declarations)


def _toujours(code: str, nom: str, choix) -> tuple[Champ, ...]:
    return (Champ(code, nom, "choix", choix=tuple(choix)),)


APPEL = Geste("Demander une déclaration manquante", ETABLIR, _appeler, lambda x, v, par: None, "Assurez-vous d'abord que cette personne doit déclarer : l'app ne le sait pas.")  # fmt: skip


# --- Goods that enter


def champs_douane(r: ReglesDouane) -> tuple[Champ, ...]:
    ligne = (
        Champ("position", "Marchandise", "choix", choix=tuple(p.nom for p in r.positions.values())),
        Champ("origine", "Pays d'origine"),
        Champ("valeur", "Prix sans le transport", NOMBRE, minimum=0),
        Champ("quantite", "Nombre de pièces", NOMBRE, minimum=1),
        Champ("preference", "Taux réduit d'un accord commercial, en %", NOMBRE, obligatoire=False, minimum=0),
    )
    return (
        Champ("jour", "Jour d'entrée", DATE),
        Champ("genre", "Genre d'envoi", "choix", choix=(DISTANCE, CADEAU, COMMERCE), raison="Un cadeau va d'une personne à une autre"),
        Champ("marchandises", "Marchandise", LISTE, champs=ligne, raison="Seules quelques marchandises du tarif sont connues ici"),
        Champ("transport_avant", "Transport et assurance jusqu'à la frontière", NOMBRE, obligatoire=False, minimum=0),
        Champ("transport_apres", "Transport après la frontière", NOMBRE, obligatoire=False, minimum=0),
        Champ("assujetti", "L'importateur déclare la TVA", OUI_NON),
    )  # fmt: skip


def taxer(r: ReglesDouane, saisie: dict) -> Liquidation:
    v = verifier_saisie(champs_douane(r), saisie)
    positions = {p.nom: k for k, p in r.positions.items()}
    if any(m["quantite"] != int(m["quantite"]) for m in v["marchandises"]):
        raise Irregularite("Le nombre de pièces est un nombre entier")
    marchandises = tuple(
        Marchandise(positions[m["position"]], m["origine"], m["valeur"], int(m["quantite"]), m["preference"] / 100 if "preference" in m else None)
        for m in v.pop("marchandises")
    )  # fmt: skip
    return liquider(r, Importation(marchandises=marchandises, **v))


@dataclass
class Vue:
    """An account this person may open, and what they may do there."""

    numero: str | None
    compte: Compte
    jour: date
    sienne: bool
    droits: frozenset[str] = field(default_factory=frozenset)


class ActionsImpots:
    def impots_possibles(self) -> dict[str, str]:
        ouverts = {c for c, x in self.etat.impots.items() if x.ouvert}
        return {f.stem: lire_impot(f).nom for f in sorted(IMPOTS.glob("*.toml")) if f.stem not in ouverts}

    def ouvrir_impot(self, qui: str, code: str) -> None:
        self._exiger(qui, "organiser")
        if code not in self.impots_possibles():
            raise Irregularite("Choisissez un impôt dans la liste")
        if not any(ETABLIR in r["droits"] for r in self.etat.droits.roles.values()):
            raise Irregularite("Les règles de ce groupe ne prévoient personne pour s'occuper des impôts")
        texte = (IMPOTS / f"{code}.toml").read_text(encoding="utf-8")
        procedure = lire_fiche(IMPOTS / f"{code}.toml")["procedure"]
        procedure = (IMPOTS / "procedures" / f"{procedure}.toml").read_text(encoding="utf-8")
        self._noter(qui, "impot.ouvert", code=code, texte=texte, procedure=procedure)

    def fermer_impot(self, qui: str, code: str) -> None:
        """No first return any more. The accounts go on."""
        self._exiger(qui, "organiser")
        if code not in self.etat.impots or not self.etat.impots[code].ouvert:
            raise Irregularite("Cet impôt n'est pas ouvert")
        self._noter(qui, "impot.ferme", code=code)

    def douanes(self) -> dict[str, ReglesDouane]:
        return {f.stem: lire_douane(f) for f in sorted(DOUANE.glob("*.toml"))}

    # --- Keeping

    def _compte_fiscal(self, redevable: str) -> tuple[str | None, Compte]:
        """The account of someone, empty when nothing happened yet."""
        numero = next((n for n, r in self.m.comptes_fiscaux().items() if r == redevable), None)
        c = Compte(redevable, {k: x.impot for k, x in self.etat.impots.items()})
        for texte in self.m.etapes_impot(numero) if numero else ():
            for e in decoder(texte)["evenements"]:
                if "cle" in e:
                    e["cle"] = tuple(e["cle"])
                if e["genre"] == "créance":
                    e["creance"] = Creance(**e["creance"] | {"cle": tuple(e["creance"]["cle"])})
                c.evenements.append(e)
        return numero, c

    def _garder_impots(self, qui: str, numero: str | None, c: Compte, rang: int) -> str | None:
        if len(c.evenements) == rang:
            return numero
        numero = numero or f"I{len(self.etat.scelles_impots) + 1}"
        etapes = [e | {"creance": asdict(e["creance"])} if e["genre"] == "créance" else e for e in c.evenements[rang:]]
        contenu = coder({"redevable": c.redevable, "evenements": etapes, "sel": secrets.token_hex(16)})
        self.m.garder_impot(numero, c.redevable, contenu)
        self._noter(qui, "impot.ecrit", compte=numero, scelle=empreinte(contenu))
        return numero

    def controler_impots(self) -> list[str]:
        redevables, fautes = self.m.comptes_fiscaux(), []
        for n, scelles in self.etat.scelles_impots.items():
            lus = [json.loads(t) for t in self.m.etapes_impot(n)]
            if [empreinte(x) for x in lus] != scelles or any(x["redevable"] != redevables[n] for x in lus):
                fautes.append(f"Le compte fiscal {n} a été modifié hors de l'app")
        return fautes

    # --- Who may see and do what

    def tient_les_impots(self, qui: str, redevable: str | None = None) -> bool:
        """Nobody handles their own account, nor that of an organisation they act for."""
        personne = self._par or qui
        autre = redevable is None or redevable not in {qui, personne, *self.representees(personne)}
        return autre and any(self.peut(qui, d) for d in (ETABLIR, RECOUVRER, ENCAISSER))

    def _vue(self, qui: str, redevable: str) -> Vue:
        numero, c = self._compte_fiscal(redevable)
        sienne = qui == redevable
        tient = self.tient_les_impots(qui, redevable)
        droits = {d for d in (ETABLIR, RECOUVRER, ENCAISSER) if tient and self.peut(qui, d)} | ({REDEVABLE} if sienne else set())
        return Vue(numero, c, self.m.aujourdhui(), sienne, frozenset(droits))

    def compte_fiscal(self, qui: str, numero: str) -> Vue:
        """`moi` for one's own, even when it is still empty."""
        self._exiger(qui, "lire")
        redevable = qui if numero == "moi" else self.m.comptes_fiscaux().get(numero)
        if redevable is None or not (qui == redevable or self.tient_les_impots(qui, redevable)):
            raise Irregularite("Compte fiscal introuvable")
        return self._vue(qui, redevable)

    def ouvrir_compte_fiscal(self, qui: str, numero: str) -> Vue:
        v = self.compte_fiscal(qui, numero)
        if not v.sienne:
            self.m.tracer(f"compte fiscal {v.numero} ouvert", v.compte.redevable, self._par or qui)
        return v

    def comptes_fiscaux(self, qui: str) -> dict[str, Vue]:
        """Those this person handles."""
        return {n: self._vue(qui, r) for n, r in self.m.comptes_fiscaux().items() if self.tient_les_impots(qui, r)}

    def dossier_fiscal(self, v: Vue, objet: str) -> Dossier:
        return Dossier(v.compte, v.jour, objet, ouverts=frozenset(k for k, x in self.etat.impots.items() if x.ouvert))

    @staticmethod
    def gestes_impot(v: Vue, x: Dossier) -> dict[str, Geste]:
        return {k: f for k, f in GESTES_IMPOTS[x.genre].items() if f.droit in v.droits and f.champs(x)}

    def agir_impot(self, qui: str, numero: str, objet: str, acte: str, valeurs: dict) -> str | None:
        with self.m.ecriture():
            v = self.compte_fiscal(qui, numero)
            x, rang = self.dossier_fiscal(v, objet), len(v.compte.evenements)
            f = GESTES_IMPOTS[x.genre].get(acte)
            if f is None or f.droit not in v.droits:
                raise Irregularite("Votre rôle ne le permet pas")
            suite = f.faire(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)
            self._garder_impots(qui, v.numero, v.compte, rang)
        return suite

    def simuler_impot(self, qui: str, objet: str, valeurs: dict) -> Examen:
        """What a return would give, without keeping anything."""
        x = self.dossier_fiscal(self.compte_fiscal(qui, "moi"), objet)
        return x.impot.calculer(verifier_saisie(x.impot.champs, valeurs), x.cle[1])

    # --- A return nobody sent

    def appel_fiscal(self, qui: str) -> Appel:
        self._exiger(qui, ETABLIR)
        jour, noms = self.m.aujourdhui(), self.m.noms()
        redevables = {nom: k for k, nom in sorted(noms.items(), key=lambda y: y[1].casefold()) if self.tient_les_impots(qui, k)}
        declarations = {
            f"{x.impot.nom}, {nommer_periode(p)}": (k, p)
            for k, x in self.etat.impots.items() if x.ouvert
            for p in periodes(x.impot, jour) if jour > x.impot.a_declarer(p)
        }  # fmt: skip
        return Appel(redevables, declarations)

    def appeler_declaration(self, qui: str, valeurs: dict) -> tuple[str, str]:
        with self.m.ecriture():
            x = self.appel_fiscal(qui)
            lues = verifier_saisie(APPEL.champs(x), valeurs)
            numero, c = self._compte_fiscal(x.redevables[lues["redevable"]])
            rang = len(c.evenements)
            limite = c.mettre_en_demeure(self.m.aujourdhui(), *x.declarations[lues["declaration"]])
            return self._garder_impots(qui, numero, c, rang), f"La déclaration est attendue {_avant(limite)}"

    # --- What waits for someone

    def attentes_fiscales(self, personne: str) -> list[tuple[str, str, date | None]]:
        """What to do, where, and by when."""
        if not self.etat.impots:
            return []
        attentes, (numero, c), jour = [], self._compte_fiscal(personne), self.m.aujourdhui()
        if numero:
            for e in c._tous("mise en demeure"):
                if not c._declaration(e["cle"]):
                    limite = c._impot(e["cle"]).procedure.mise_en_demeure.fin(e["jour"])
                    attentes.append(
                        (f"Déclarer : {c.impots[e['cle'][0]].nom}, {nommer_periode(e['cle'][1])}", "/impots/moi", limite)
                    )
            for e in c._tous("proposition"):
                if (
                    c._en_cours(e["cle"]) is e
                    and jour <= (fin := c.limite_observations(e["code"]))
                    and not c._tous("observations", code=e["code"])
                ):
                    attentes.append((f"Répondre à la rectification {e['code']} de vos impôts", "/impots/moi", fin))
            for s in c.situations(jour):
                if s.reste >= CENTIME and not c.suspendue(s.creance.code):
                    attentes.append((f"Payer {dit(s.reste)} d'impôts", "/impots/moi", max(s.creance.limite, s.creance.jour)))
        for n, v in self.comptes_fiscaux(personne).items():
            if ETABLIR in v.droits:
                for e in v.compte._tous("réclamation"):
                    if not v.compte._tous("décision", code=e["code"]):
                        attentes.append(
                            (
                                f"Répondre à la réclamation {e['code']} du compte fiscal {n}",
                                f"/impots/{n}",
                                v.compte.silence(e["code"]),
                            )
                        )
            for e in v.compte._tous("proposition"):
                x = self.dossier_fiscal(v, e["code"])
                prets = self.gestes_impot(v, x)
                if "reponse" in prets:
                    limite = v.compte._impot(e["cle"]).procedure.reponse_observations.fin(x.dernier("observations")["jour"])
                    attentes.append(
                        (
                            f"Répondre aux observations sur la rectification {e['code']} du compte fiscal {n}",
                            f"/impots/{n}",
                            limite,
                        )
                    )
                elif "recouvrement" in prets:
                    attentes.append(
                        (f"Demander l'impôt de la rectification {e['code']} du compte fiscal {n}", f"/impots/{n}", None)
                    )
        return attentes
