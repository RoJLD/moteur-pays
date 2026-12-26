"""The registers in the app. What they say of people stays out of the chain of events, which cannot forget.

The registers have a journal of their own, sealed. The chain only holds the fingerprint of that journal after each writing, so that
cutting its end shows.
"""

from collections.abc import Callable
from datetime import date

from modules.registres.registres import ACTIVE, CLOSE, Registres
from modules.registres.regles import ReglesRegistres, TypeFiche
from modules.reglement import Irregularite

TENIR = "tenir"


class EtatRegistres:
    def __init__(self):
        super().__init__()
        self.regles_registres: ReglesRegistres | None = None  # none for a group founded before
        self.tete_registres: str | None = None

    def _registre_ecrit(self, c, auteur, jour) -> None:
        self.tete_registres = c["empreinte"]


class ActionsRegistres:
    _registres: Registres | None = None

    def registres(self, qui: str) -> Registres:
        """To read. Only those who keep the registers may: they hold what the group knows of people, members or not."""
        self._exiger(qui, TENIR)
        return self._charger_registres()

    def _relire_registres(self) -> Registres:
        return Registres(self.etat.regles_registres, *self.m.registres())

    def _charger_registres(self) -> Registres:
        if self.etat.regles_registres is None:
            raise Irregularite("Ce groupe a été créé avant les registres : ses règles ne les prévoient pas")
        if self._registres is None:
            r = self._relire_registres()
            if fautes := r.verifier(self.etat.tete_registres):
                raise Irregularite(f"Les registres ont été modifiés hors de l'app. {fautes[0]}")
            self._registres = r
        return self._registres

    def controler_registres(self) -> list[str]:
        if self.etat.regles_registres is None:
            return []
        return self._relire_registres().verifier(self.etat.tete_registres)

    def ecrire_registre(self, qui: str, action: Callable[[Registres, date, str], str | None]) -> str | None:
        """Do one thing in the registers, and keep it. All of it is kept, or none."""
        r = self.registres(qui)
        rang, connus = len(r.journal), set(r.contenus)
        try:
            with self.m.ecriture():
                membres = self._membres_actuels(r)
                suite = action(r, self.m.aujourdhui(), self._par or qui)
                if membres - self._membres_actuels(r):
                    raise Irregularite("C'est un membre de l'association : son départ s'enregistre depuis l'association")
                self.m.garder_registres(r.journal[rang:], r.contenus, connus - set(r.contenus))
                self._noter(qui, "registre.ecrit", rang=len(r.journal), empreinte=r.tete)
        except BaseException:
            self._registres = None  # what was refused may have half changed it: read it again
            raise
        return suite

    def effacer_fiche(self, qui: str, fiche: str, demande: bool) -> None:
        self.ecrire_registre(qui, lambda r, jour, par: r.effacer(jour, fiche, par, demande))
        if self.copies:
            self.copies.oublier(fiche)

    def effacer_fiche_a_nouveau(self, fiche: str) -> None:
        """After a copy was restored: a record erased since must not come back."""
        if self.etat.regles_registres is None:
            return
        r, jour = self._charger_registres(), self.m.aujourdhui()
        type_ = fiche.rpartition("-")[0]
        if type_ not in r.regles.registres or fiche not in r._connues(type_):
            return
        auteur = "reprise d'une sauvegarde"
        rang, connus = len(r.journal), set(r.contenus)
        with self.m.ecriture():
            if r._bornes(fiche)[1] is None:
                r.clore(jour, fiche, auteur, "Effacée avant la reprise", max(jour, r._bornes(fiche)[0]))
            r.effacer(jour, fiche, auteur, demande=True)
            self.m.garder_registres(r.journal[rang:], r.contenus, connus - set(r.contenus))
            self._noter(None, "registre.ecrit", rang=len(r.journal), empreinte=r.tete)

    # --- Reading

    def type_fiche(self, fiche: str) -> TypeFiche:
        type_ = self.etat.regles_registres.registres.get(fiche.rpartition("-")[0])
        if type_ is None:
            raise Irregularite("Fiche introuvable")
        return type_

    def nom_fiche(self, r: Registres, fiche: str) -> str:
        """What people call it: the first two required fields, as they are now."""
        champs = [c for c in self.type_fiche(fiche).champs if c.obligatoire][:2]
        dernier = r.historique(fiche)[-1][1]
        return " ".join(str(dernier[c.code]) for c in champs if c.code in dernier)

    def ouvrir_fiche(self, qui: str, fiche: str) -> Registres:
        """Reading about someone leaves a line in the access log."""
        r = self.registres(qui)
        r.lire(fiche, date.max)  # one that is unknown or erased stops here
        if self.type_fiche(fiche).personnel:
            self.m.tracer(f"fiche {fiche} ouverte", self._par or qui)
        return r

    def fiches_de(self, r: Registres, registre: str, recherche: str = "", closes: bool = False) -> list[str]:
        jour = self.m.aujourdhui()
        if closes:
            return [f for f in r._connues(registre) if r.etat(f, jour) == CLOSE]
        trouvees = r.chercher(registre, jour, recherche) if recherche.strip() else r.fiches(registre, jour)
        return sorted(trouvees, key=lambda f: self.nom_fiche(r, f).casefold())

    def cibles(self, r: Registres, type_lien: str) -> dict[str, str]:
        jour = self.m.aujourdhui()
        permis = r.regles.liens[type_lien].vers
        return {f: self.nom_fiche(r, f) for x in permis for f in r.fiches(x, jour) if r.etat(f, jour) == ACTIVE}
