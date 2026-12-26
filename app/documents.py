"""Documents the group keeps: their proof, how long they stay, and a search in everything the group wrote.

An event holds the fingerprint of a file, never the file: destroying it leaves the chain whole, and still says what was destroyed.
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date

from modules.deliberation.assemblees import rediger
from modules.documents.conservation import CONSERVER, ReglesConservation, Serie
from modules.documents.recherche import Fiche, Trouve, chercher
from modules.reglement import Irregularite

FICHIER_MAX = 20_000_000
LISIBLES = (".txt", ".md", ".csv", ".toml", ".json")  # what the search can read inside


@dataclass
class Document:
    code: str
    auteur: str
    jour: date
    titre: str
    fichier: str
    taille: int
    empreinte: str
    serie: str
    depart: date | None  # when the time it must be kept started
    gel: str | None = None  # why it may not be destroyed for now
    elimine: date | None = None


class EtatDocuments:
    def __init__(self):
        super().__init__()
        self.conservation: ReglesConservation | None = None  # none for a group founded before
        self.documents: dict[str, Document] = {}

    def serie(self, d: Document) -> Serie:
        return self.conservation.series[d.serie]

    def echeance(self, d: Document) -> date | None:
        return self.serie(d).echeance(d.depart)

    def _document_verse(self, c, auteur, jour) -> None:
        depart = c["depart"] and date.fromisoformat(c["depart"])
        faits = (c["titre"], c["fichier"], c["taille"], c["empreinte"], c["serie"])
        self.documents[c["code"]] = Document(c["code"], auteur, jour, *faits, depart)

    def _document_depart(self, c, auteur, jour) -> None:
        self.documents[c["document"]].depart = date.fromisoformat(c["depart"])

    def _document_gele(self, c, auteur, jour) -> None:
        self.documents[c["document"]].gel = c["motif"]

    def _document_degele(self, c, auteur, jour) -> None:
        self.documents[c["document"]].gel = None

    def _document_elimine(self, c, auteur, jour) -> None:
        self.documents[c["document"]].elimine = jour


class ActionsDocuments:
    def verser(self, auteur: str, titre: str, serie: str, depart: date | None, fichier: str, contenu: bytes) -> str:
        """File a document. Its date may come later, for a contract that still runs."""
        self._exiger(auteur, "archiver")
        if self.etat.conservation is None:
            raise Irregularite("Ce groupe a été créé avant les documents : ses règles ne les prévoient pas")
        if serie not in self.etat.conservation.series:
            raise Irregularite("Choisissez le genre du document")
        if not contenu or len(contenu) > FICHIER_MAX:
            raise Irregularite(f"Choisissez un fichier de {FICHIER_MAX // 1_000_000} Mo au plus, et qui ne soit pas vide")
        if depart and depart > self.m.aujourdhui():
            raise Irregularite("Cette date est à venir : laissez-la vide, et complétez-la le moment venu")
        nom = "".join(c for c in fichier.replace("\\", "/").rsplit("/", 1)[-1] if c.isprintable())[-120:].strip() or "document"
        code = f"D{len(self.etat.documents) + 1}"
        with self.m.ecriture():
            self.m.garder_piece(code, contenu)
            self._noter(
                auteur, "document.verse", code=code, titre=self._titre(titre), serie=serie, fichier=nom, taille=len(contenu),
                empreinte=hashlib.sha256(contenu).hexdigest(), depart=depart and depart.isoformat(),
            )  # fmt: skip
        return code

    def document(self, personne: str, code: str) -> Document:
        """A document this person may see. A reserved one is not even said to exist."""
        self._exiger(personne, "lire")
        d = self.etat.documents.get(code)
        if d is None or (self.etat.serie(d).reserve and not self.peut(personne, "archiver")):
            raise Irregularite("Document introuvable")
        return d

    def documents_de(self, personne: str) -> list[Document]:
        archiviste = self.peut(personne, "archiver")
        return [d for d in self.etat.documents.values() if archiviste or not self.etat.serie(d).reserve]

    def lire_document(self, personne: str, code: str) -> bytes:
        d = self.document(personne, code)
        contenu = self.m.piece(code)
        if contenu is None:
            raise Irregularite(f"Ce document a été éliminé le {d.elimine:%d/%m/%Y}" if d.elimine else "Ce fichier manque")
        if hashlib.sha256(contenu).hexdigest() != d.empreinte:
            raise Irregularite("Ce fichier n'est plus celui qui a été versé : il a été modifié hors de l'app")
        if self.etat.serie(d).reserve:
            self.m.tracer(f"document réservé {code} ouvert", self._par or personne)
        return contenu

    def _present(self, personne: str, code: str) -> Document:
        self._exiger(personne, "archiver")
        d = self.document(personne, code)
        if d.elimine:
            raise Irregularite("Ce document a déjà été éliminé")
        return d

    def dater_document(self, personne: str, code: str, depart: date | None) -> None:
        d = self._present(personne, code)
        if d.depart:
            raise Irregularite("La date de départ est déjà connue")
        if depart is None or depart > self.m.aujourdhui():
            raise Irregularite("Indiquez une date passée, ou celle d'aujourd'hui")
        self._noter(personne, "document.depart", document=code, depart=depart.isoformat())

    def geler(self, personne: str, code: str, motif: str) -> None:
        """Keep a document past its term, for a dispute for instance. Without a reason, let it go again."""
        d = self._present(personne, code)
        if motif.strip():
            self._noter(personne, "document.gele", document=code, motif=self._propos(motif, True))
        elif d.gel is None:
            raise Irregularite("Dites pourquoi ce document doit être gardé")
        else:
            self._noter(personne, "document.degele", document=code)

    def eliminable(self, d: Document) -> bool:
        fin = self.etat.echeance(d)
        passe = fin is not None and fin < self.m.aujourdhui()
        return passe and not d.gel and not d.elimine and self.etat.serie(d).sort != CONSERVER

    def eliminer(self, personne: str, code: str) -> None:
        """Destroy a file whose time is over. What is left is its title, its fingerprint and who destroyed it."""
        d = self._present(personne, code)
        if not self.eliminable(d):
            raise Irregularite("Ce document doit être gardé : son délai court encore, il est gelé, ou il se garde pour toujours")
        with self.m.ecriture():
            self.m.detruire_piece(code)
            self._noter(personne, "document.elimine", document=code)

    # --- Proof

    def reconnaitre(self, personne: str, contenu: bytes) -> list[Document]:
        """The documents filed here that are this very file, to the byte."""
        empreinte = hashlib.sha256(contenu).hexdigest()
        return [d for d in self.documents_de(personne) if d.empreinte == empreinte]

    def preuve(self, personne: str, code: str) -> str:
        """What someone needs to check, without this app, that a file was filed that day: the event, and the ones after it."""
        self.document(personne, code)
        evenements = self.m.evenements()
        depart = next(e for e in evenements if e["genre"] == "document.verse" and e["contenu"]["code"] == code)
        # The events in between hold what others wrote: only their fingerprints are given.
        suite = [{"rang": e["rang"], "empreinte": e["empreinte"]} for e in evenements[depart["rang"] :]]
        return json.dumps({"evenement": depart, "suite": suite}, ensure_ascii=False, indent=1)

    # --- Search

    def _fiches(self, personne: str) -> Iterator[Fiche]:
        etat = self.etat
        for p in etat.propositions.values():
            lien, texte = f"/propositions/{p.code}", p.final or p.texte
            corps = " ".join([p.numero or "", *(a for x in texte.articles.values() for a in x), p.expose])
            yield Fiche("Décision" if p.numero else "Proposition", texte.titre, corps, lien, p.jour)
            for d in p.en_lice():
                ajouts = " ".join(x for o in d.amendement.operations for x in o.texte)
                titre = f"Amendement {d.amendement.numero}, {texte.titre}"
                yield Fiche("Amendement", titre, f"{ajouts} {d.amendement.expose}", lien, d.jour)
            for x in p.arguments:
                yield Fiche("Argument", f"Sur {texte.titre}", x["argument"].propos, lien, x["jour"])
        for v in etat.seances.values():
            if v.pv:
                jour = v.convocation.seance
                yield Fiche("Procès-verbal", f"Séance du {jour:%d/%m/%Y}", rediger(v.pv), f"/seances/{v.code}", jour)
        for p in etat.petitions.values():
            reponse = p.reponse["propos"] if p.reponse else ""
            yield Fiche("Pétition", p.titre, f"{p.texte} {reponse}", f"/petitions/{p.code}", p.jour)
        for c in etat.consultations.values():
            corps = " ".join([c.texte, *(q.texte for q in c.questions)])
            yield Fiche("Consultation", c.titre, corps, f"/consultations/{c.code}", c.jour)
        for b in etat.budgets.values():
            corps = " ".join([b.texte, *(f"{p.titre}. {p.texte}" for p in b.projets.values())])
            yield Fiche("Budget participatif", b.titre, corps, f"/budgets/{b.code}", b.jour)
        for d in self.documents_de(personne):
            lisible = d.fichier.lower().endswith(LISIBLES) and not etat.serie(d).reserve
            contenu = (self.m.piece(d.code) or b"").decode("utf-8", "replace") if lisible else ""
            yield Fiche("Document", d.titre, f"{d.fichier} {contenu}", f"/documents/{d.code}", d.jour)

    def chercher(self, personne: str, requete: str) -> list[Trouve]:
        self._exiger(personne, "lire")
        return chercher(requete[:200], self._fiches(personne))
