"""Requests people make to the group: the form, the documents, the examination, the decision and the appeals.

What a request says is private and must be erasable: it is kept apart, and the chain only holds a sealed fingerprint of each step.
What a step means, and what silence does, is in `modules/demarches`.
"""

import hashlib
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.chiffrage import Fiche
from app.versements import versements_possibles
from modules.deliberation.textes import empreinte
from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import (
    ACCORDE,
    BROUILLON,
    REFUSE,
    RETIRE,
    Demarche,
    Dossier,
    lire_demarche,
)
from modules.demarches.droit import Examen, examiner
from modules.registres.champs import erreurs
from modules.reglement import Irregularite, construire, lire_fiche
from modules.versements.suivi import ReglesVersement, lire_versement
from modules.vie_privee.regles import passe

INSTRUIRE = "instruire"
PIECES_MAX = 40  # files kept for one request


@dataclass
class Ouverte:
    """A procedure the group offers."""

    code: str
    version: str
    demarche: Demarche
    ouverte: bool = True


@dataclass(frozen=True)
class Envoi:
    """A file sent for one of the documents asked for."""

    piece: str
    nom: str
    contenu: bytes


def coder(objet):
    """As plain JSON, days included, those that name an amount by its month too."""
    if isinstance(objet, date):
        return {"$jour": objet.isoformat()}
    if isinstance(objet, Decimal):
        return {"$nombre": str(objet)}
    if isinstance(objet, dict):
        if any(isinstance(k, date) for k in objet):
            return {"$mois": [[k.isoformat(), coder(v)] for k, v in objet.items()]}
        return {k: coder(v) for k, v in objet.items()}
    return [coder(x) for x in objet] if isinstance(objet, list | tuple) else objet


def decoder(texte: str) -> dict:
    def lire(o: dict):
        if set(o) == {"$jour"}:
            return date.fromisoformat(o["$jour"])
        if set(o) == {"$nombre"}:
            return Decimal(o["$nombre"])
        return {date.fromisoformat(k): v for k, v in o["$mois"]} if set(o) == {"$mois"} else o

    return json.loads(texte, object_hook=lire)


def _relire(code: str, texte: str) -> Demarche:
    """The procedure as it was when the group opened it. The rules of a right are read in the repository and may have moved since:
    the requests must still open, without the calculation."""
    try:
        return lire_demarche(Fiche(f"{code}.toml", texte))
    except ValueError:
        fiche = lire_fiche(Fiche(f"{code}.toml", texte))
        return construire(Demarche, {k: v for k, v in fiche.items() if k != "droit"}, code)


class EtatDemandes:
    def __init__(self):
        super().__init__()
        self.demarches: dict[str, Ouverte] = {}
        self.versions: dict[str, Demarche] = {}
        self.versements: dict[str, ReglesVersement] = {}  # how each version is paid, once granted
        self.demandes: dict[str, str] = {}  # each request to who made it
        self.scelles: dict[str, list[str]] = {}  # the seals of the steps of each request
        self.demandes_effacees: set[str] = set()

    def _demarche_ouverte(self, c, auteur, jour) -> None:
        d = self.versions[c["version"]] = _relire(c["code"], c["texte"])
        self.demarches[c["code"]] = Ouverte(c["code"], c["version"], d)
        if c.get("versement"):
            self.versements[c["version"]] = lire_versement(Fiche("versement.toml", c["versement"]))

    def _demarche_fermee(self, c, auteur, jour) -> None:
        self.demarches[c["code"]].ouverte = False

    def _demande_ecrite(self, c, auteur, jour) -> None:
        self.demandes.setdefault(c["demande"], auteur)
        self.scelles.setdefault(c["demande"], []).append(c["scelle"])

    def _demande_effacee(self, c, auteur, jour) -> None:
        self.demandes_effacees.add(c["demande"])


class ActionsDemandes:
    # --- The procedures the group offers

    def demarches_possibles(self) -> dict[str, str]:
        """The rule files that are not open yet."""
        ouvertes = {c for c, x in self.etat.demarches.items() if x.ouverte}
        return {f.stem: lire_demarche(f).nom for f in sorted(DEMARCHES.glob("*.toml")) if f.stem not in ouvertes}

    def demandes_prevues(self) -> bool:
        """Whether some role examines requests. A group founded before has none."""
        return self.etat.nom is not None and any(INSTRUIRE in r["droits"] for r in self.etat.droits.roles.values())

    def ouvrir_demarche(self, qui: str, code: str) -> None:
        self._exiger(qui, "organiser")
        if not self.demandes_prevues():
            raise Irregularite("Les règles de ce groupe ne prévoient personne pour instruire des demandes")
        if code not in self.demarches_possibles():
            raise Irregularite("Choisissez une démarche dans la liste")
        texte = (DEMARCHES / f"{code}.toml").read_text(encoding="utf-8")
        version, versement = f"{code}/{len(self.etat.versions) + 1}", versements_possibles().get(code)
        self._noter(qui, "demarche.ouverte", code=code, version=version, texte=texte, versement=versement)

    def fermer_demarche(self, qui: str, code: str) -> None:
        """No new request. Those already made go on."""
        self._exiger(qui, "organiser")
        if code not in self.etat.demarches or not self.etat.demarches[code].ouverte:
            raise Irregularite("Cette démarche n'est pas ouverte")
        self._noter(qui, "demarche.fermee", code=code)

    def demarche(self, code: str) -> Ouverte:
        x = self.etat.demarches.get(code)
        if x is None or not x.ouverte:
            raise Irregularite("Cette démarche n'est pas ouverte dans ce groupe")
        return x

    # --- Keeping

    def _dossier(self, code: str) -> Dossier:
        x = self.m.demande(code)
        if x is None:
            raise Irregularite("Demande introuvable")
        d = Dossier(self.etat.versions[x["version"]], self.etat.institution, x["demandeur"])
        d.evenements = self._evenements_de(code, "evenement")
        return d

    def _evenements_de(self, code: str, genre: str) -> list[dict]:
        """`evenement` for the request itself, `versement` or `subvention` for the payments that follow it."""
        lus = (decoder(x["contenu"]) for x in self.m.etapes(code))
        return [x[genre] for x in lus if genre in x]

    def _sceller(self, qui: str, code: str, genre: str, etapes: list[dict], fichiers: list[dict] = ()) -> None:
        for etape in etapes:
            contenu = coder({genre: etape, "fichiers": fichiers, "sel": secrets.token_hex(16)})
            self.m.ajouter_etape(code, contenu)
            self._noter(qui, "demande.ecrite", demande=code, scelle=empreinte(contenu))

    def _ecrire_demande(self, qui: str, code: str, d: Dossier, action: Callable[[Dossier], object], envois=()) -> None:
        """Do one thing to a request, keep the steps it adds and the files that came with it."""
        with self.m.ecriture():
            rang = len(d.evenements)
            action(d)
            fichiers = [
                {"piece": x.piece, "nom": x.nom, "taille": len(x.contenu), "empreinte": hashlib.sha256(x.contenu).hexdigest()}
                for x in envois
            ]
            self._sceller(qui, code, "evenement", d.evenements[rang:], fichiers)
            for x in envois:
                self.m.ajouter_piece(code, x.piece, x.nom, x.contenu)

    def controler_demandes(self) -> list[str]:
        """What shows that a request was altered outside the app."""
        fautes = []
        for code, scelles in self.etat.scelles.items():
            trouves = [empreinte(json.loads(x["contenu"])) for x in self.m.etapes(code)]
            if trouves != ([] if code in self.etat.demandes_effacees else scelles):
                fautes.append(f"La demande {code} a été modifiée hors de l'app")
        return fautes

    # --- Who may see what

    def _instruit(self, qui: str, demandeur: str) -> bool:
        """Nobody examines their own request, nor the one of an organisation they act for."""
        personne = self._par or qui
        soi = {qui, personne, *self.representees(personne)}
        return self.peut(qui, INSTRUIRE) and demandeur not in soi

    def demande(self, qui: str, code: str) -> Dossier:
        """A request this person may see. Another one is not even said to exist."""
        demandeur = self.etat.demandes.get(code)
        if demandeur is None or code in self.etat.demandes_effacees or not (qui == demandeur or self._instruit(qui, demandeur)):
            raise Irregularite("Demande introuvable")
        return self._dossier(code)

    def ouvrir_demande(self, qui: str, code: str) -> Dossier:
        d = self.demande(qui, code)
        if d.demandeur != qui:
            self.m.tracer(f"demande {code} ouverte", d.demandeur, self._par or qui)
        return d

    def _instruire(self, qui: str, code: str) -> Dossier:
        self._exiger(qui, INSTRUIRE)
        d = self.demande(qui, code)
        if not self._instruit(qui, d.demandeur):
            raise Irregularite("On n'instruit pas sa propre demande")
        return d

    def mes_demandes(self, qui: str) -> dict[str, Dossier]:
        siennes = [c for c, x in self.etat.demandes.items() if x == qui and c not in self.etat.demandes_effacees]
        return {c: self._dossier(c) for c in reversed(siennes)}

    def demandes_a_instruire(self, qui: str) -> dict[str, Dossier]:
        """Everyone's requests, the ones to answer first, by the day they are due."""
        self._exiger(qui, INSTRUIRE)
        jour = self.m.aujourdhui()
        vues = {
            c: self._dossier(c)
            for c, x in self.etat.demandes.items()
            if c not in self.etat.demandes_effacees and self._instruit(qui, x)
        }

        def rang(c: str):
            etat = vues[c].etat(jour)
            return (not self.en_attente(vues[c]), etat.limite or date.max)

        return {c: vues[c] for c in sorted(vues, key=rang)}

    def en_attente(self, d: Dossier) -> bool:
        """Whether the group still has something to answer."""
        etat = d.etat(self.m.aujourdhui())
        return etat.statut not in (ACCORDE, REFUSE, RETIRE, BROUILLON) or bool(self.recours_en_attente(d))

    def recours_en_attente(self, d: Dossier) -> list[str]:
        jour = self.m.aujourdhui()
        return [e["code"] for e in d._tous("recours") if d._reponse(e["code"], jour) is None]

    # --- The person who asks

    def simuler(self, code: str, reponses: dict) -> Examen:
        """What the answers would give, without keeping anything."""
        demarche = self.demarche(code).demarche
        if demarche.droit is None:
            raise Irregularite("Aucun calcul n'est prévu pour cette démarche")
        if fautes := erreurs(demarche.champs, reponses):
            raise Irregularite(". ".join(fautes))
        return examiner(demarche.droit, reponses, self.m.aujourdhui())

    def _envois(self, code: str, envois: list[Envoi]) -> list[Envoi]:
        if any(not x.contenu for x in envois):
            raise Irregularite("Un des fichiers est vide")
        if len(self.m.pieces_de(code)) + len(envois) > PIECES_MAX:
            raise Irregularite(f"Une demande reçoit au plus {PIECES_MAX} fichiers")
        return envois

    def deposer_demande(self, qui: str, demarche: str, reponses: dict, envois: list[Envoi]) -> str:
        self._exiger(qui, "lire")
        x, code, jour = self.demarche(demarche), f"N{len(self.etat.demandes) + 1}", self.m.aujourdhui()
        reponses = {k: v for k, v in reponses.items() if v not in (None, "", [])}
        d = Dossier(x.demarche, self.etat.institution, qui)
        with self.m.ecriture():
            self.m.creer_demande(code, x.version, qui)
            pieces = [y.piece for y in self._envois(code, envois)]
            self._ecrire_demande(qui, code, d, lambda d: d.deposer(jour, reponses, pieces), envois)
        return code

    def _la_sienne(self, qui: str, code: str) -> Dossier:
        d = self.demande(qui, code)
        if d.demandeur != qui:
            raise Irregularite("Seule la personne qui a fait la demande peut faire cela")
        return d

    def fournir_pieces(self, qui: str, code: str, envois: list[Envoi]) -> None:
        d, jour = self._la_sienne(qui, code), self.m.aujourdhui()
        if not envois:
            raise Irregularite("Choisissez au moins un fichier")
        pieces = [x.piece for x in self._envois(code, envois)]
        self._ecrire_demande(qui, code, d, lambda d: d.fournir(jour, *pieces), envois)

    def retirer_demande(self, qui: str, code: str) -> None:
        jour = self.m.aujourdhui()
        self._ecrire_demande(qui, code, self._la_sienne(qui, code), lambda d: d.retirer(jour))

    def contester(self, qui: str, code: str, recours: str, motif: str) -> None:
        d, jour, motif = self._la_sienne(qui, code), self.m.aujourdhui(), self._propos(motif, True)
        self._ecrire_demande(qui, code, d, lambda d: d.former_recours(jour, recours, motif))

    # --- The group

    def demander_pieces(self, qui: str, code: str, pieces: list[str], limite: date | None) -> None:
        d, jour = self._instruire(qui, code), self.m.aujourdhui()
        if limite is None:
            raise Irregularite("Dites jusqu'à quel jour les pièces sont attendues")
        self._ecrire_demande(qui, code, d, lambda d: d.demander(jour, limite, *pieces))

    def franchir_etape(self, qui: str, code: str, etape: str, avis: str) -> None:
        d, jour, avis = self._instruire(qui, code), self.m.aujourdhui(), self._propos(avis, False)
        self._ecrire_demande(qui, code, d, lambda d: d.franchir(jour, etape, avis))

    def decider_demande(self, qui: str, code: str, sens: str, motif: str, montant: float | None = None) -> None:
        d, jour, motif = self._instruire(qui, code), self.m.aujourdhui(), self._propos(motif, False)
        if sens not in ("accord", "refus"):
            raise Irregularite("Choisissez d'accorder ou de refuser")
        if montant is not None and not 0 <= montant < 1e12:
            raise Irregularite("Ce montant n'est pas possible")
        # The page of the request tells every appeal and its last day, so the notice does say how to appeal.
        self._ecrire_demande(qui, code, d, lambda d: d.decider(jour, sens, motif, self._par or qui, montant=montant))

    def repondre_au_recours(self, qui: str, code: str, recours: str, succes: bool, motif: str) -> None:
        d, jour, motif = self._instruire(qui, code), self.m.aujourdhui(), self._propos(motif, True)
        if recours not in self.recours_en_attente(d):
            raise Irregularite("Ce recours n'attend pas de réponse")
        self._ecrire_demande(qui, code, d, lambda d: d.repondre_recours(jour, recours, succes, motif))

    def lire_piece(self, qui: str, code: str, numero: int) -> tuple[str, bytes]:
        d = self.demande(qui, code)
        x = next((x for x in self.m.pieces_de(code) if x["numero"] == numero), None)
        if x is None:
            raise Irregularite("Fichier introuvable")
        contenu = self.m.contenu_piece(numero)
        connues = {
            f["empreinte"] for y in self.m.etapes(code) for f in json.loads(y["contenu"])["fichiers"] if f["piece"] == x["piece"]
        }
        if hashlib.sha256(contenu).hexdigest() not in connues:
            raise Irregularite("Ce fichier n'est plus celui qui a été envoyé : il a été modifié hors de l'app")
        if d.demandeur != qui:
            self.m.tracer(f"pièce de la demande {code} ouverte", d.demandeur, self._par or qui)
        return x["nom"], contenu

    # --- Keeping no longer than needed

    def fin_demande(self, code: str, d: Dossier) -> date | None:
        """The day a request was over, or none while something is still awaited."""
        etat = d.etat(self.m.aujourdhui())
        if self.en_attente(d) or etat.depuis is None:
            return None
        reponses = [x["jour"] for r in d.demarche.recours if (x := d._reponse(r.code, self.m.aujourdhui()))]
        if not self.subvention_finie(code):
            return None
        reponses += [e["jour"] for x in self._evenements_de(code, "subvention")[-1:] for e in x["evenements"]]
        if s := self.suivi(code, d):
            if not self.versements_finis(s):
                return None
            reponses += [x["jour"] for x in s.evenements]
        return max(etat.depuis, d.evenements[-1]["jour"], *reponses)

    def purger_demandes(self) -> None:
        regles, jour = self.etat.vie_privee, self.m.aujourdhui()
        if regles is None or regles.demandes is None:
            return
        for code in [c for c in self.etat.demandes if c not in self.etat.demandes_effacees]:
            fin = self.fin_demande(code, self._dossier(code))
            if fin and passe(regles.demandes, fin.isoformat(), jour):
                with self.m.ecriture():
                    self.m.effacer_demande(code)
                    self._noter(None, "demande.effacee", demande=code)

    def retirer_ses_demandes(self, qui: str) -> None:
        """Someone leaves: what the group had not answered is withdrawn."""
        for code, d in self.mes_demandes(qui).items():
            if d.etat(self.m.aujourdhui()).statut not in (ACCORDE, REFUSE, RETIRE):
                self.retirer_demande(qui, code)
