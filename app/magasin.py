"""Where the group is kept: one SQLite file.

What the group decides is a chain of events that only grows, and that shows any change made to it. It names people by an opaque
identifier. Names, keys and sessions are apart, so that a person can be erased without touching the chain.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from modules.deliberation.textes import empreinte
from modules.reglement import Irregularite

SCHEMA = """
CREATE TABLE IF NOT EXISTS evenements (
  rang INTEGER PRIMARY KEY, instant TEXT NOT NULL, jour TEXT NOT NULL, auteur TEXT, genre TEXT NOT NULL,
  contenu TEXT NOT NULL, precedente TEXT NOT NULL, empreinte TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS evenements_fixes BEFORE UPDATE ON evenements BEGIN SELECT RAISE(ABORT, 'append only'); END;
CREATE TRIGGER IF NOT EXISTS evenements_gardes BEFORE DELETE ON evenements BEGIN SELECT RAISE(ABORT, 'append only'); END;
CREATE TABLE IF NOT EXISTS comptes (id TEXT PRIMARY KEY, nom TEXT NOT NULL UNIQUE COLLATE NOCASE, ouvert_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS organisations (id TEXT PRIMARY KEY, nom TEXT NOT NULL UNIQUE COLLATE NOCASE, ouverte_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cles (
  id TEXT PRIMARY KEY, compte TEXT NOT NULL REFERENCES comptes ON DELETE CASCADE, publique BLOB NOT NULL,
  compteur INTEGER NOT NULL, creee_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  empreinte TEXT PRIMARY KEY, compte TEXT NOT NULL REFERENCES comptes ON DELETE CASCADE, jeton TEXT NOT NULL, fin TEXT NOT NULL,
  pour TEXT);
CREATE TABLE IF NOT EXISTS defis (defi TEXT PRIMARY KEY, usage TEXT NOT NULL, fin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS liens (
  id TEXT PRIMARY KEY, empreinte TEXT NOT NULL UNIQUE, roles TEXT NOT NULL, compte TEXT, fin TEXT NOT NULL,
  cree_par TEXT, etat TEXT NOT NULL DEFAULT 'ouvert');
CREATE TABLE IF NOT EXISTS acces (rang INTEGER PRIMARY KEY, instant TEXT NOT NULL, compte TEXT, par TEXT, genre TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lectures (personne TEXT PRIMARY KEY, rang INTEGER NOT NULL, seulement_moi INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS ia_preferees (personne TEXT PRIMARY KEY, lieu TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fils (code TEXT PRIMARY KEY, personne TEXT NOT NULL, objet TEXT NOT NULL, clos_le TEXT);
CREATE TABLE IF NOT EXISTS messages (
  rang INTEGER PRIMARY KEY, fil TEXT NOT NULL REFERENCES fils ON DELETE CASCADE, du_groupe INTEGER NOT NULL, auteur TEXT NOT NULL,
  instant TEXT NOT NULL, texte TEXT NOT NULL, lu INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pieces (code TEXT PRIMARY KEY, contenu BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS registre_journal (rang INTEGER PRIMARY KEY, ecriture TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS registre_contenus (rang INTEGER PRIMARY KEY, contenu TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS comptes_journal (rang INTEGER PRIMARY KEY, ecriture TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS association_journal (rang INTEGER PRIMARY KEY, ecriture TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS achats_etapes (rang INTEGER PRIMARY KEY, achat TEXT NOT NULL, contenu TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS achats_par_code ON achats_etapes (achat);
CREATE TABLE IF NOT EXISTS impots_etapes (
    rang INTEGER PRIMARY KEY, compte TEXT NOT NULL, redevable TEXT NOT NULL, contenu TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS impots_par_compte ON impots_etapes (compte);
CREATE TABLE IF NOT EXISTS journaux (
    nom TEXT NOT NULL, rang INTEGER NOT NULL, ecriture TEXT NOT NULL, contenu TEXT, PRIMARY KEY (nom, rang));
CREATE TABLE IF NOT EXISTS demandes (code TEXT PRIMARY KEY, version TEXT NOT NULL, demandeur TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS etapes (
  rang INTEGER PRIMARY KEY, demande TEXT NOT NULL REFERENCES demandes ON DELETE CASCADE, contenu TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS envois (
  numero INTEGER PRIMARY KEY, demande TEXT NOT NULL REFERENCES demandes ON DELETE CASCADE, piece TEXT NOT NULL, nom TEXT NOT NULL,
  contenu BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS emargements (scrutin TEXT, votant TEXT, PRIMARY KEY (scrutin, votant)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS urne (scrutin TEXT, cle TEXT, bulletin TEXT NOT NULL, PRIMARY KEY (scrutin, cle)) WITHOUT ROWID;
"""
ORIGINE = "0" * 64
DUREE_SESSION, DUREE_DEFI, DUREE_LIEN = timedelta(hours=12), timedelta(minutes=5), timedelta(days=30)


def _secret() -> str:
    return secrets.token_urlsafe(32)


def _hache(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class Magasin:
    def __init__(self, chemin: Path | str, maintenant=lambda: datetime.now(UTC)):
        self.maintenant = maintenant
        self.verrou = threading.RLock()
        self.base = sqlite3.connect(chemin, check_same_thread=False, isolation_level=None)
        self.base.row_factory = sqlite3.Row
        self.base.executescript("PRAGMA foreign_keys = ON; PRAGMA secure_delete = ON;" + SCHEMA)
        if chemin != ":memory:":
            os.chmod(chemin, 0o600)  # other accounts of this machine have no business in it
        if "pour" not in {c["name"] for c in self._lire("PRAGMA table_info(sessions)")}:  # a file from the first version
            self.base.execute("ALTER TABLE sessions ADD COLUMN pour TEXT")

    @classmethod
    def lecture_seule(cls, base: sqlite3.Connection) -> "Magasin":
        """Around a file opened elsewhere, to read it as it is."""
        m = cls.__new__(cls)
        m.verrou, m.base = threading.RLock(), base
        base.row_factory = sqlite3.Row
        return m

    def reserver(self) -> None:
        """Hold the file until the app stops. A second app, or a restoration, would otherwise work behind our back."""
        self.base.execute("PRAGMA busy_timeout = 0")
        self.base.execute("PRAGMA locking_mode = EXCLUSIVE")
        self.base.execute("BEGIN EXCLUSIVE")
        self.base.execute("COMMIT")

    @contextmanager
    def ecriture(self) -> Iterator[None]:
        """Everything inside is kept, or nothing is."""
        with self.verrou:
            if self.base.in_transaction:
                yield
                return
            self.base.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.base.execute("ROLLBACK")
                raise
            self.base.execute("COMMIT")

    def _lire(self, requete: str, *valeurs) -> list[sqlite3.Row]:
        with self.verrou:
            return self.base.execute(requete, valeurs).fetchall()

    def _une(self, requete: str, *valeurs) -> sqlite3.Row | None:
        return next(iter(self._lire(requete, *valeurs)), None)

    def _echeance(self, duree: timedelta) -> str:
        return (self.maintenant() + duree).isoformat()

    def aujourdhui(self) -> date:
        """The day where the group lives, taken from the machine that serves it."""
        return self.maintenant().astimezone().date()

    # --- The chain

    def noter(self, auteur: str | None, genre: str, contenu: dict) -> dict:
        with self.ecriture():
            dernier = self._une("SELECT rang, empreinte FROM evenements ORDER BY rang DESC LIMIT 1")
            corps = {
                "rang": dernier["rang"] + 1 if dernier else 1,
                "instant": self.maintenant().isoformat(timespec="seconds"),
                "jour": self.aujourdhui().isoformat(),
                "auteur": auteur,
                "genre": genre,
                "contenu": json.loads(json.dumps(contenu, ensure_ascii=False)),
                "precedente": dernier["empreinte"] if dernier else ORIGINE,
            }
            e = corps | {"empreinte": empreinte(corps)}
            valeurs = e | {"contenu": json.dumps(contenu, ensure_ascii=False)}
            colonnes = ", ".join(valeurs)
            self.base.execute(
                f"INSERT INTO evenements ({colonnes}) VALUES ({', '.join('?' * len(valeurs))})", tuple(valeurs.values())
            )
            return e

    def evenements(self, apres: int = 0) -> list[dict]:
        return [
            dict(e) | {"contenu": json.loads(e["contenu"])}
            for e in self._lire("SELECT * FROM evenements WHERE rang > ? ORDER BY rang", apres)
        ]

    def empreinte_au(self, rang: int) -> str | None:
        x = self._une("SELECT empreinte FROM evenements WHERE rang = ?", rang)
        return x and x["empreinte"]

    def verifier(self) -> list[str]:
        erreurs, precedente = [], ORIGINE
        for rang, e in enumerate(self.evenements(), 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e["rang"] != rang or e["precedente"] != precedente or e["empreinte"] != empreinte(corps):
                erreurs.append(f"L'événement {rang} a été modifié, ou ne suit pas le précédent")
            precedente = e["empreinte"]
        return erreurs

    # --- People

    def _nom_libre(self, nom: str, sauf: str | None = None) -> str:
        nom = " ".join(nom.split())
        if not 2 <= len(nom) <= 60:
            raise Irregularite("Choisissez un nom de 2 à 60 caractères")
        for table in ("comptes", "organisations"):
            if (x := self._une(f"SELECT id FROM {table} WHERE nom = ?", nom)) and x["id"] != sauf:
                raise Irregularite("Ce nom est déjà pris dans le groupe")
        return nom

    def renommer(self, compte: str, nom: str) -> None:
        with self.ecriture():
            self.base.execute("UPDATE comptes SET nom = ? WHERE id = ?", (self._nom_libre(nom, compte), compte))

    def _nommer(self, table: str, lettre: str, nom: str) -> str:
        nom = self._nom_libre(nom)
        identifiant = f"{lettre}_{secrets.token_hex(6)}"
        with self.ecriture():
            self.base.execute(f"INSERT INTO {table} VALUES (?, ?, ?)", (identifiant, nom, self.aujourdhui().isoformat()))
        return identifiant

    def creer_compte(self, nom: str) -> str:
        return self._nommer("comptes", "p", nom)

    def creer_organisation(self, nom: str) -> str:
        """A member without keys: people act for it."""
        return self._nommer("organisations", "o", nom)

    def personnes(self) -> dict[str, str]:
        return {c["id"]: c["nom"] for c in self._lire("SELECT id, nom FROM comptes")}

    def noms(self) -> dict[str, str]:
        """People and organisations."""
        return self.personnes() | {c["id"]: c["nom"] for c in self._lire("SELECT id, nom FROM organisations")}

    def effacer_compte(self, compte: str) -> None:
        """Forget who this was: the name, keys, sessions, access log, letters. The identifier stays in the chain, alone."""
        with self.ecriture():
            self.base.execute("DELETE FROM liens WHERE compte = ?", (compte,))
            self.base.execute("DELETE FROM acces WHERE compte = ?", (compte,))
            self.base.execute("DELETE FROM fils WHERE personne = ?", (compte,))
            self.base.execute("DELETE FROM lectures WHERE personne = ?", (compte,))
            self.base.execute("DELETE FROM ia_preferees WHERE personne = ?", (compte,))
            self.base.execute("DELETE FROM comptes WHERE id = ?", (compte,))

    def ajouter_cle(self, compte: str, identifiant: str, publique: bytes, compteur: int) -> None:
        if self._une("SELECT 1 FROM cles WHERE id = ?", identifiant):
            raise Irregularite("Cette clé est déjà enregistrée")
        with self.ecriture():
            valeurs = (identifiant, compte, publique, compteur, self.aujourdhui().isoformat())
            self.base.execute("INSERT INTO cles VALUES (?, ?, ?, ?, ?)", valeurs)

    def cle(self, identifiant: str) -> sqlite3.Row | None:
        return self._une("SELECT * FROM cles WHERE id = ?", identifiant)

    def cles_de(self, compte: str) -> list[sqlite3.Row]:
        return self._lire("SELECT * FROM cles WHERE compte = ? ORDER BY creee_le", compte)

    def retirer_cle(self, compte: str, identifiant: str) -> None:
        if len(self.cles_de(compte)) < 2:
            raise Irregularite("Gardez au moins une clé, ou vous ne pourriez plus entrer")
        with self.ecriture():
            self.base.execute("DELETE FROM cles WHERE compte = ? AND id = ?", (compte, identifiant))

    def remplacer_cles(self, compte: str, identifiant: str, publique: bytes, compteur: int) -> None:
        """One new key, and every earlier one closed with its sessions: whoever found the lost device is out."""
        with self.ecriture():
            self.base.execute("DELETE FROM cles WHERE compte = ?", (compte,))
            self.fermer_sessions(compte)
            self.ajouter_cle(compte, identifiant, publique, compteur)

    def compter(self, identifiant: str, compteur: int) -> None:
        with self.ecriture():
            self.base.execute("UPDATE cles SET compteur = ? WHERE id = ?", (compteur, identifiant))

    # --- Challenges, sessions, links: only their fingerprint is kept

    def _purger(self, table: str) -> None:
        self.base.execute(f"DELETE FROM {table} WHERE fin < ?", (self.maintenant().isoformat(),))

    def nouveau_defi(self, usage: str) -> str:
        defi = _secret()
        with self.ecriture():
            self._purger("defis")
            self.base.execute("INSERT INTO defis VALUES (?, ?, ?)", (defi, usage, self._echeance(DUREE_DEFI)))
        return defi

    def consommer_defi(self, defi: str, usage: str) -> bool:
        """True once only."""
        with self.ecriture():
            self._purger("defis")
            return self.base.execute("DELETE FROM defis WHERE defi = ? AND usage = ?", (defi, usage)).rowcount == 1

    def ouvrir_session(self, compte: str) -> str:
        secret = _secret()
        with self.ecriture():
            self._purger("sessions")
            self.base.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, NULL)",
                (_hache(secret), compte, _secret(), self._echeance(DUREE_SESSION)),
            )
        return secret

    def session(self, secret: str) -> sqlite3.Row | None:
        return self._une("SELECT * FROM sessions WHERE empreinte = ? AND fin >= ?", _hache(secret), self.maintenant().isoformat())

    def agir_pour(self, secret: str, organisation: str | None) -> None:
        with self.ecriture():
            self.base.execute("UPDATE sessions SET pour = ? WHERE empreinte = ?", (organisation, _hache(secret)))

    def fermer_session(self, secret: str) -> None:
        with self.ecriture():
            self.base.execute("DELETE FROM sessions WHERE empreinte = ?", (_hache(secret),))

    def sessions_de(self, compte: str) -> list[str]:
        requete = "SELECT fin FROM sessions WHERE compte = ? AND fin >= ? ORDER BY fin"
        return [x["fin"] for x in self._lire(requete, compte, self.maintenant().isoformat())]

    def fermer_sessions(self, compte: str) -> None:
        with self.ecriture():
            self.base.execute("DELETE FROM sessions WHERE compte = ?", (compte,))

    def creer_lien(self, roles: list[str], par: str | None, compte: str | None = None) -> str:
        """An invitation, or with `compte` a way back in for someone who lost their key."""
        secret = _secret()
        with self.ecriture():
            self.base.execute(
                "INSERT INTO liens (id, empreinte, roles, compte, fin, cree_par) VALUES (?, ?, ?, ?, ?, ?)",
                (secrets.token_hex(6), _hache(secret), json.dumps(roles), compte, self._echeance(DUREE_LIEN), par),
            )
        return secret

    def lien(self, secret: str) -> sqlite3.Row | None:
        requete = "SELECT * FROM liens WHERE empreinte = ? AND etat = 'ouvert' AND fin >= ?"
        return self._une(requete, _hache(secret), self.maintenant().isoformat())

    def liens_ouverts(self) -> list[sqlite3.Row]:
        return self._lire("SELECT * FROM liens WHERE etat = 'ouvert' AND fin >= ? ORDER BY fin", self.maintenant().isoformat())

    def fermer_lien(self, identifiant: str, etat: str) -> None:
        with self.ecriture():
            self.base.execute("UPDATE liens SET etat = ? WHERE id = ? AND etat = 'ouvert'", (etat, identifiant))

    # --- Files, which can be destroyed when their time is over

    def garder_piece(self, code: str, contenu: bytes) -> None:
        with self.ecriture():
            self.base.execute("INSERT INTO pieces VALUES (?, ?)", (code, contenu))

    def piece(self, code: str) -> bytes | None:
        x = self._une("SELECT contenu FROM pieces WHERE code = ?", code)
        return x and x["contenu"]

    def detruire_piece(self, code: str) -> None:
        with self.ecriture():
            self.base.execute("DELETE FROM pieces WHERE code = ?", (code,))

    # --- What each person has read, and letters

    def lecture(self, personne: str) -> tuple[int, bool]:
        x = self._une("SELECT * FROM lectures WHERE personne = ?", personne)
        return (x["rang"], bool(x["seulement_moi"])) if x else (0, False)

    def noter_lecture(self, personne: str, rang: int | None = None, seulement_moi: bool | None = None) -> None:
        avant = self.lecture(personne)
        valeurs = (personne, max(avant[0], rang or 0), avant[1] if seulement_moi is None else seulement_moi)
        with self.ecriture():
            self.base.execute("INSERT OR REPLACE INTO lectures VALUES (?, ?, ?)", valeurs)

    def ia_preferee(self, personne: str) -> str:
        x = self._une("SELECT lieu FROM ia_preferees WHERE personne = ?", personne)
        return x["lieu"] if x else ""

    def preferer_ia(self, personne: str, lieu: str) -> None:
        with self.ecriture():
            self.base.execute("INSERT OR REPLACE INTO ia_preferees VALUES (?, ?)", (personne, lieu))

    def fils(self, personne: str | None = None, code: str | None = None) -> list[sqlite3.Row]:
        requete = "SELECT * FROM fils WHERE (?1 IS NULL OR personne = ?1) AND (?2 IS NULL OR code = ?2)"
        return self._lire(requete, personne, code)

    def messages(self, fil: str) -> list[sqlite3.Row]:
        return self._lire("SELECT * FROM messages WHERE fil = ? ORDER BY rang", fil)

    def creer_fil(self, code: str, personne: str, objet: str) -> None:
        with self.ecriture():
            self.base.execute("INSERT INTO fils VALUES (?, ?, ?, NULL)", (code, personne, objet))

    def ajouter_message(self, fil: str, du_groupe: bool, auteur: str, texte: str) -> None:
        with self.ecriture():
            valeurs = (fil, du_groupe, auteur, self.maintenant().isoformat(timespec="seconds"), texte)
            self.base.execute("INSERT INTO messages (fil, du_groupe, auteur, instant, texte) VALUES (?, ?, ?, ?, ?)", valeurs)

    def marquer_messages(self, fil: str, lus_par_le_groupe: bool) -> None:
        with self.ecriture():
            self.base.execute("UPDATE messages SET lu = 1 WHERE fil = ? AND du_groupe = ?", (fil, not lus_par_le_groupe))

    def clore_fil(self, code: str) -> None:
        with self.ecriture():
            self.base.execute("UPDATE fils SET clos_le = ? WHERE code = ?", (self.aujourdhui().isoformat(), code))

    # --- Registers, books, and what requests say

    def registres(self) -> tuple[list[dict], dict[int, dict]]:
        journal = [json.loads(x["ecriture"]) for x in self._lire("SELECT ecriture FROM registre_journal ORDER BY rang")]
        return journal, {x["rang"]: json.loads(x["contenu"]) for x in self._lire("SELECT * FROM registre_contenus ORDER BY rang")}

    def garder_registres(self, ecritures: list[dict], contenus: dict[int, dict], oublies: set[int]) -> None:
        with self.ecriture():
            for x in ecritures:
                rang = x["rang"]
                self.base.execute("INSERT INTO registre_journal VALUES (?, ?)", (rang, json.dumps(x, ensure_ascii=False)))
                if rang in contenus:  # an erasure in the same go may have taken it
                    contenu = json.dumps(contenus[rang], ensure_ascii=False)
                    self.base.execute("INSERT INTO registre_contenus VALUES (?, ?)", (rang, contenu))
            self.base.executemany("DELETE FROM registre_contenus WHERE rang = ?", [(x,) for x in oublies])

    def ecritures_comptables(self) -> list[dict]:
        return [json.loads(x["ecriture"]) for x in self._lire("SELECT ecriture FROM comptes_journal ORDER BY rang")]

    def garder_comptes(self, ecritures: list[dict]) -> None:
        with self.ecriture():
            lignes = [(x["rang"], json.dumps(x, ensure_ascii=False)) for x in ecritures]
            self.base.executemany("INSERT INTO comptes_journal VALUES (?, ?)", lignes)

    def vie_association(self) -> list[dict]:
        return [json.loads(x["ecriture"]) for x in self._lire("SELECT ecriture FROM association_journal ORDER BY rang")]

    def garder_vie(self, ecritures: list[dict]) -> None:
        with self.ecriture():
            lignes = [(x["rang"], json.dumps(x, ensure_ascii=False)) for x in ecritures]
            self.base.executemany("INSERT INTO association_journal VALUES (?, ?)", lignes)

    def etapes_achat(self, achat: str) -> list[str]:
        return [x["contenu"] for x in self._lire("SELECT contenu FROM achats_etapes WHERE achat = ? ORDER BY rang", achat)]

    def garder_achat(self, achat: str, contenu: dict) -> None:
        with self.ecriture():
            valeurs = (achat, json.dumps(contenu, ensure_ascii=False))
            self.base.execute("INSERT INTO achats_etapes (achat, contenu) VALUES (?, ?)", valeurs)

    def demande(self, code: str) -> sqlite3.Row | None:
        return self._une("SELECT * FROM demandes WHERE code = ?", code)

    def creer_demande(self, code: str, version: str, demandeur: str) -> None:
        with self.ecriture():
            self.base.execute("INSERT INTO demandes VALUES (?, ?, ?)", (code, version, demandeur))

    def etapes(self, demande: str) -> list[sqlite3.Row]:
        return self._lire("SELECT contenu FROM etapes WHERE demande = ? ORDER BY rang", demande)

    def ajouter_etape(self, demande: str, contenu: dict) -> None:
        with self.ecriture():
            valeurs = (demande, json.dumps(contenu, ensure_ascii=False))
            self.base.execute("INSERT INTO etapes (demande, contenu) VALUES (?, ?)", valeurs)

    def pieces_de(self, demande: str) -> list[sqlite3.Row]:
        requete = "SELECT numero, piece, nom, length(contenu) AS taille FROM envois WHERE demande = ? ORDER BY numero"
        return self._lire(requete, demande)

    def contenu_piece(self, numero: int) -> bytes:
        return self._une("SELECT contenu FROM envois WHERE numero = ?", numero)["contenu"]

    def ajouter_piece(self, demande: str, piece: str, nom: str, contenu: bytes) -> None:
        with self.ecriture():
            self.base.execute(
                "INSERT INTO envois (demande, piece, nom, contenu) VALUES (?, ?, ?, ?)", (demande, piece, nom, contenu)
            )

    def effacer_demande(self, code: str) -> None:
        with self.ecriture():
            self.base.execute("DELETE FROM demandes WHERE code = ?", (code,))

    # --- Access log

    def comptes_fiscaux(self) -> dict[str, str]:
        """The number of each tax account, and whose it is."""
        lignes = self._lire("SELECT compte, redevable FROM impots_etapes GROUP BY compte ORDER BY min(rang)")
        return {x["compte"]: x["redevable"] for x in lignes}

    def etapes_impot(self, compte: str) -> list[str]:
        return [x["contenu"] for x in self._lire("SELECT contenu FROM impots_etapes WHERE compte = ? ORDER BY rang", compte)]

    def garder_impot(self, compte: str, redevable: str, contenu: dict) -> None:
        with self.ecriture():
            valeurs = (compte, redevable, json.dumps(contenu, ensure_ascii=False))
            self.base.execute("INSERT INTO impots_etapes (compte, redevable, contenu) VALUES (?, ?, ?)", valeurs)

    def journal(self, nom: str) -> tuple[list[dict], dict[int, dict]]:
        """The entries of a journal, and the contents that were not erased."""
        lignes = self._lire("SELECT rang, ecriture, contenu FROM journaux WHERE nom = ? ORDER BY rang", nom)
        contenus = {x["rang"]: json.loads(x["contenu"]) for x in lignes if x["contenu"] is not None}
        return [json.loads(x["ecriture"]) for x in lignes], contenus

    def garder_journal(self, nom: str, ecritures: list[dict], contenus: dict[int, dict], oublies: set[int]) -> None:
        with self.ecriture():
            for x in ecritures:
                contenu = json.dumps(contenus[x["rang"]], ensure_ascii=False) if x["rang"] in contenus else None
                valeurs = (nom, x["rang"], json.dumps(x, ensure_ascii=False), contenu)
                self.base.execute("INSERT INTO journaux VALUES (?, ?, ?, ?)", valeurs)
            self.base.executemany("UPDATE journaux SET contenu = NULL WHERE nom = ? AND rang = ?", [(nom, x) for x in oublies])

    def tracer(self, genre: str, compte: str | None, par: str | None = None) -> None:
        with self.ecriture():
            valeurs = (self.maintenant().isoformat(timespec="seconds"), compte, par or compte, genre)
            self.base.execute("INSERT INTO acces (instant, compte, par, genre) VALUES (?, ?, ?, ?)", valeurs)

    def acces(self, compte: str | None = None) -> list[sqlite3.Row]:
        """Accesses, last first, of everyone or about one person."""
        filtre, valeurs = ("WHERE compte = ?", (compte,)) if compte else ("", ())
        return self._lire(f"SELECT * FROM acces {filtre} ORDER BY rang DESC", *valeurs)

    def purger_acces(self, passe: Callable[[str], bool]) -> None:
        with self.ecriture():
            for x in self._lire("SELECT DISTINCT substr(instant, 1, 10) AS jour FROM acces"):
                if passe(x["jour"]):
                    self.base.execute("DELETE FROM acces WHERE substr(instant, 1, 10) = ?", (x["jour"],))

    def purger_courrier(self, passe: Callable[[str], bool]) -> None:
        with self.ecriture():
            for x in self._lire("SELECT code, clos_le FROM fils WHERE clos_le IS NOT NULL"):
                if passe(x["clos_le"]):
                    self.base.execute("DELETE FROM fils WHERE code = ?", (x["code"],))

    # --- Secret ballots: who voted on one side, what was voted on the other, and nothing to tie them

    def voter_secretement(self, scrutin: str, votant: str, bulletin: str) -> None:
        with self.ecriture():
            try:
                self.base.execute("INSERT INTO emargements VALUES (?, ?)", (scrutin, votant))
            except sqlite3.IntegrityError as e:
                raise Irregularite("Ce bulletin secret est déjà dans l'urne, on ne peut plus le reprendre") from e
            self.base.execute("INSERT INTO urne VALUES (?, ?, ?)", (scrutin, _secret(), bulletin))

    def emarges(self, scrutin: str) -> list[str]:
        return [x["votant"] for x in self._lire("SELECT votant FROM emargements WHERE scrutin = ? ORDER BY votant", scrutin)]

    def emargements_de(self, votant: str) -> list[str]:
        return [x["scrutin"] for x in self._lire("SELECT scrutin FROM emargements WHERE votant = ? ORDER BY scrutin", votant)]

    def vider_urne(self, scrutin: str) -> tuple[list[str], list[str]]:
        """Who voted and what was found in the box, each in alphabetical order, then forget the box."""
        with self.ecriture():
            votants = self.emarges(scrutin)
            bulletins = [
                x["bulletin"] for x in self._lire("SELECT bulletin FROM urne WHERE scrutin = ? ORDER BY bulletin", scrutin)
            ]
            self.base.execute("DELETE FROM urne WHERE scrutin = ?", (scrutin,))
            self.base.execute("DELETE FROM emargements WHERE scrutin = ?", (scrutin,))
        return votants, bulletins
