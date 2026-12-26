"""Copies of the group's file, and how to start again from one.

A copy is only kept once it was read back and its chain checked. Copies hold what the group holds, unencrypted: they need the same care.
"""

import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from app.magasin import Magasin

# Identifiers alone: a closed account, or an erased record, must not come back with a copy. The name dates from when it held accounts only.
EFFACES = "comptes-fermes.txt"

# Two copies of a secret ballot, before and after someone votes, would show what they voted. Whoever voted votes again.
EN_COURS = ("urne", "emargements", "sessions", "defis")


class SauvegardeImpossible(Exception):
    """The message is in French: whoever runs the app will read it."""


def _copier(source: sqlite3.Connection, cible: Path) -> None:
    """A copy that is either whole or absent."""
    essai = cible.with_name(cible.name + ".partiel")
    essai.unlink(missing_ok=True)
    try:
        os.close(os.open(essai, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(sqlite3.connect(essai)) as copie:
            source.backup(copie)
            copie.execute("PRAGMA secure_delete = ON")
            for table in EN_COURS:
                copie.execute(f"DELETE FROM {table}")
            copie.commit()
        if erreurs := controler(essai):
            raise SauvegardeImpossible(erreurs[0])
        os.replace(essai, cible)
    finally:
        essai.unlink(missing_ok=True)


def _ouvrir(fichier: Path) -> sqlite3.Connection:
    """To read only: checking a copy must not change it."""
    return sqlite3.connect(f"{fichier.resolve().as_uri()}?mode=ro", uri=True)


def controler(fichier: Path) -> list[str]:
    try:
        with closing(_ouvrir(fichier)) as base:
            if base.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                return [f"{fichier.name} est abîmé"]
            m = Magasin.lecture_seule(base)
            return m.verifier() if m.evenements() else [f"{fichier.name} ne contient aucun groupe"]
    except (sqlite3.Error, OSError):
        return [f"{fichier.name} n'est pas lisible"]


class Sauvegardes:
    """The copies of one group: `nom-AAAA-MM-JJ-HHMMSS.db`, in one folder and, if asked, in a second one on another disk."""

    def __init__(self, base: Path, dossier: Path, ailleurs: Path | None = None, maintenant=lambda: datetime.now(UTC)):
        self.base, self.dossier, self.ailleurs, self.maintenant = base, dossier, ailleurs, maintenant

    def liste(self, dossier: Path | None = None) -> list[Path]:
        """The oldest first."""
        motif = re.compile(re.escape(self.base.stem) + r"-\d{4}-\d\d-\d\d-\d{6}\.db")
        dossier = dossier or self.dossier
        return sorted(x for x in dossier.iterdir() if motif.fullmatch(x.name)) if dossier.is_dir() else []

    @staticmethod
    def instant(copie: Path) -> datetime:
        return datetime.strptime(copie.stem[-17:], "%Y-%m-%d-%H%M%S").astimezone()

    def _nouvelle(self, instant: datetime) -> Path:
        return self.dossier / f"{self.base.stem}-{instant.astimezone():%Y-%m-%d-%H%M%S}.db"

    def faire(self, m: Magasin, garder: int) -> Path:
        nom = self._nouvelle(m.maintenant()).name
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            with m.verrou:
                _copier(m.base, self.dossier / nom)
            self._ecarter(self.dossier, garder)
            if self.ailleurs:
                # Not created here: a disk that is not plugged in must be noticed.
                if not self.ailleurs.is_dir():
                    raise SauvegardeImpossible(f"le second dossier, {self.ailleurs}, est introuvable")
                with closing(_ouvrir(self.dossier / nom)) as source:
                    _copier(source, self.ailleurs / nom)
                self._reporter_effaces()
                self._ecarter(self.ailleurs, garder)
        except (OSError, sqlite3.Error) as e:
            raise SauvegardeImpossible(str(e)) from e
        return self.dossier / nom

    def _ecarter(self, dossier: Path, garder: int) -> None:
        """Keep the last copy of each day, for the last days the app was used, and every one of the last day."""
        copies = self.liste(dossier)
        par_jour = {x.stem[-17:-7]: x for x in copies}
        gardees = set(list(par_jour.values())[-garder:])
        for x in copies:
            if x not in gardees and x.stem[-17:-7] != copies[-1].stem[-17:-7]:
                x.unlink()

    # --- People who left

    def effaces(self) -> list[str]:
        lus = [d / EFFACES for d in (self.dossier, self.ailleurs) if d]
        lignes = [x for f in lus if f.is_file() for x in f.read_text(encoding="utf-8").split()]
        return list(dict.fromkeys(x for x in lignes if re.fullmatch(r"(p_|[a-z_]+-)[0-9a-f]{12}", x)))

    def oublier(self, identifiant: str) -> None:
        self.dossier.mkdir(parents=True, exist_ok=True)
        with (self.dossier / EFFACES).open("a", encoding="utf-8") as f:
            f.write(identifiant + "\n")

    def _reporter_effaces(self) -> None:
        (self.ailleurs / EFFACES).write_text("".join(f"{x}\n" for x in self.effaces()), encoding="utf-8")

    # --- Starting again

    def reprise(self) -> str:
        if not (copies := self.liste()):
            return "Aucune sauvegarde n'a été trouvée."
        return f"Pour repartir de la dernière sauvegarde : python -m app {self.base} --restaurer {copies[-1]}"

    def manque(self, m: Magasin) -> bool:
        """Whether the last copy knows what the group's file does not: a lost file, or a chain cut at its end."""
        if not (copies := self.liste()):
            return False
        try:
            with closing(_ouvrir(copies[-1])) as base:
                dernier = Magasin.lecture_seule(base).evenements()[-1]
        except (sqlite3.Error, IndexError):
            return False
        return m.empreinte_au(dernier["rang"]) != dernier["empreinte"]

    def restaurer(self, copie: Path) -> Path | None:
        """Put a copy in place of the group's file. The one that was there is set aside, never deleted: its new path is returned."""
        if erreurs := controler(copie):
            raise SauvegardeImpossible(f"Cette sauvegarde ne peut pas servir. {erreurs[0]}")
        ecarte = None
        nouveau = self.base.with_name(self.base.name + ".nouveau")
        nouveau.unlink(missing_ok=True)
        self.base.parent.mkdir(parents=True, exist_ok=True)
        with closing(_ouvrir(copie)) as source:
            _copier(source, nouveau)
        try:
            m = Magasin(nouveau, self.maintenant)
            try:
                self._effacer_a_nouveau(m)
                for x in m.liens_ouverts():  # one may have been used or revoked since the copy
                    m.fermer_lien(x["id"], "révoqué")
                m.tracer(f"groupe repris de la sauvegarde {copie.name}", None)
            finally:
                m.base.close()
            if self.base.exists():
                self._libre()
                ecarte = self.base.with_name(f"{self.base.stem}-ecarte-{self.maintenant().astimezone():%Y-%m-%d-%H%M%S}.db")
                os.replace(self.base, ecarte)
                if (journal := self.base.with_name(self.base.name + "-journal")).exists():  # it must not be applied to the copy
                    os.replace(journal, ecarte.with_name(ecarte.name + "-journal"))
            os.replace(nouveau, self.base)
            with closing(_ouvrir(self.base)) as source:  # the last copy must be of what the group now is
                _copier(source, self._nouvelle(self.maintenant()))
        finally:
            nouveau.unlink(missing_ok=True)
        return ecarte

    def _libre(self) -> None:
        """The app holds its file while it runs. A file too damaged to be opened can be set aside all the same."""
        try:
            with closing(sqlite3.connect(self.base, timeout=0)) as base:
                base.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as e:
            if "locked" in str(e):
                raise SauvegardeImpossible("L'app est en marche sur ce groupe. Arrêtez-la d'abord") from e
        except sqlite3.DatabaseError:
            pass

    def _effacer_a_nouveau(self, m: Magasin) -> None:
        from app.groupe import Groupe  # which needs this module

        g = Groupe(m)
        for x in self.effaces():
            if not x.startswith("p_"):
                g.effacer_fiche_a_nouveau(x)
        for compte in self.effaces():
            if compte in m.personnes():
                g.partir(compte, meme_en_seance=True)
