"""Those who examine requests read in the group's registers what a rule allows, and the person sees each reading.

The rules are in `modules/echanges`. Two institutions there, two services here: whoever keeps the registers and whoever answers the
requests. Each has its own log, and the two must agree. The values read are shown once and written nowhere.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date

from app.chiffrage import Fiche
from app.registres import TENIR
from modules.demarches.dossier import EN_RETARD, INCOMPLET, INSTRUCTION, Dossier
from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import ORGANISER
from modules.echanges.echanges import Echanges, Institution, JournalAcces, Reponse, comparer
from modules.echanges.regles import Lecture, ReglesEchanges, lire_echanges
from modules.registres.chaine import ORIGINE
from modules.reglement import Irregularite

REGLES = RACINE / "regles" / "echanges"
REGISTRES, DEMANDES = "registres", "demandes"  # the two services, as the rules name them
JOURNAUX = {x: f"echanges.{x}" for x in (REGISTRES, DEMANDES)}
ENTRETIEN = "entretien de l'app"


class EtatEchanges:
    def __init__(self):
        super().__init__()
        self.echanges: ReglesEchanges | None = None

    def _echanges_ouverts(self, c, auteur, jour) -> None:
        r = lire_echanges(Fiche("echanges.toml", c["texte"]))
        # A request names the group itself: that is how the service that answers it is known.
        ici = self.institution.rpartition("/")[2]
        self.echanges = replace(r, lectures={k: replace(x, demandeur=ici) for k, x in r.lectures.items()})


class ActionsEchanges:
    def echanges_possibles(self) -> dict[str, str]:
        """The rules that read only what the group's registers hold."""
        sortie = {}
        if self.etat.regles_registres is None or not self.demandes_prevues():
            return sortie
        for f in sorted(REGLES.glob("*.toml")):
            r = lire_echanges(f)
            if any((x.detenteur, x.demandeur) != (REGISTRES, DEMANDES) for x in r.lectures.values()):
                continue
            try:
                r.verifier(REGISTRES, self.etat.regles_registres)
            except ValueError:
                continue
            sortie[f.stem] = r.nom
        return sortie

    def ouvrir_echanges(self, qui: str, code: str) -> None:
        self._exiger(qui, ORGANISER)
        if self.etat.echanges or code not in self.echanges_possibles():
            raise Irregularite("Choisissez une règle dans la liste")
        self._noter(qui, "echanges.ouverts", texte=(REGLES / f"{code}.toml").read_text(encoding="utf-8"))

    # --- The two logs

    def _journal_echanges(self, service: str) -> JournalAcces:
        if self.etat.echanges is None:
            raise Irregularite("Dans ce groupe, les demandes ne lisent pas les registres")
        j = JournalAcces(self.etat.echanges, *self.m.journal(JOURNAUX[service]))
        if j.verifier() or (j.tete != self.etat.tetes.get(JOURNAUX[service], ORIGINE)):
            raise Irregularite("Le journal des lectures a été modifié hors de l'app")
        return j

    def controler_echanges(self) -> list[str]:
        if self.etat.echanges is None:
            return []
        try:
            for x in JOURNAUX:
                self._journal_echanges(x)
        except Irregularite as e:
            return [str(e)]
        return []

    @contextmanager
    def _journaux_echanges(self, qui: str | None) -> Iterator[dict[str, JournalAcces]]:
        """Write in both logs. A reading that was refused is kept too, so the refusal waits until the logs are written."""
        refus = None
        with self.m.ecriture():
            tous = {x: self._journal_echanges(x) for x in JOURNAUX}
            avant = {x: (len(j.journal), set(j.contenus)) for x, j in tous.items()}
            try:
                yield tous
            except Irregularite as e:
                refus = e
            for x, j in tous.items():
                rang, connus = avant[x]
                self._garder_suite(qui, JOURNAUX[x], j.journal, rang, j.contenus, connus - set(j.contenus))
        if refus:
            raise refus

    def _services(self, journaux: dict[str, JournalAcces]) -> Echanges:
        registres, regles = self._charger_registres(), self.etat.echanges
        ici = self.etat.institution.rpartition("/")[2]
        return Echanges(regles, [Institution(k, registres, self.etat.mandats, journaux[x]) for k, x in ((REGISTRES, REGISTRES), (ici, DEMANDES))])  # fmt: skip

    # --- Reading

    def lectures_prevues(self, d: Dossier) -> dict[str, Lecture]:
        """What may be read for this request, now."""
        ouverte = d.etat(self.m.aujourdhui()).statut in (INCOMPLET, INSTRUCTION, EN_RETARD)
        if self.etat.echanges is None or not ouverte:
            return {}
        return {k: x for k, x in self.etat.echanges.lectures.items() if d.demarche.nom in x.procedures}

    def lire_registres(self, qui: str, code: str, type_: str) -> tuple[Lecture, Reponse]:
        d, jour = self._instruire(qui, code), self.m.aujourdhui()
        with self._journaux_echanges(qui) as journaux:
            lue = self._services(journaux).lire(jour, type_, qui, d)
        x = self.etat.echanges.lectures[type_]
        self.m.tracer(f"registres lus pour la demande {code} : {x.nom.lower()}", d.demandeur, self._par or qui)
        return x, lue

    def remplissage(self, qui: str, code: str) -> str | None:
        """The rule that fills this form in for this member. Only for an account the association tied to a record: a name that
        someone typed proves nothing."""
        d = self.demarche(code).demarche
        if self.etat.echanges is None or self.membre_de(qui) is None:
            return None
        return next((k for k, x in self.etat.echanges.lectures.items() if x.formulaire and d.nom in x.procedures), None)

    def remplir_demande(self, qui: str, code: str) -> dict[str, object]:
        type_, jour = self.remplissage(qui, code), self.m.aujourdhui()
        if type_ is None:
            raise Irregularite("Le groupe ne sait rien qui remplisse ce formulaire")
        fiche = self._charger_registres().lire(self.membre_de(qui), jour)
        connus = {c.code for c in self.demarche(code).demarche.champs}
        identite = {f: fiche[c] for c, f in self.etat.echanges.lectures[type_].identite.items() if c in fiche}
        with self._journaux_echanges(qui) as journaux:
            lue = self._services(journaux).preremplir(jour, type_, self.demarche(code).demarche, identite)
        return {k: v for k, v in identite.items() if k in connus} | dict(lue.valeurs)

    # --- What the person sees and may ask

    def _comme(self, qui: str) -> list[tuple[str, str]]:
        """Under which code each log knows this account."""
        fiche = self.etat.relies.get(qui)
        return [(DEMANDES, qui), *([(REGISTRES, fiche)] if fiche else [])]

    def lectures_sur(self, qui: str) -> list[dict]:
        """Every reading about this account, the last first."""
        if self.etat.echanges is None:
            return []
        vues, jour = {}, self.m.aujourdhui()
        for service, personne in self._comme(qui):
            vues |= {x["code"]: x for x in self._journal_echanges(service).lectures_de(personne, jour)}
        return sorted(vues.values(), key=lambda x: x["jour"], reverse=True)

    def signaler_lecture(self, qui: str, code: str, motif: str) -> None:
        motif, jour = self._propos(motif, True), self.m.aujourdhui()
        with self._journaux_echanges(qui) as journaux:
            for service, personne in self._comme(qui):
                if code in {x["code"] for x in journaux[service].lectures_de(personne, jour)}:
                    journaux[service].signaler(jour, personne, code, motif)
                    return
            raise Irregularite("Cette lecture ne vous concerne pas, ou n'existe pas")

    # --- Whoever looks into them

    def controle_les_lectures(self, qui: str) -> bool:
        return self.etat.echanges is not None and (self.peut(qui, TENIR) or self.peut(qui, ORGANISER))

    def lectures_a_examiner(self, qui: str) -> list[dict]:
        """Those someone must look into, with whether this person may: nobody answers for their own reading."""
        if not self.controle_les_lectures(qui):
            raise Irregularite("Votre rôle ne le permet pas")
        vues: dict[str, dict] = {}
        for x in JOURNAUX:
            j = self._journal_echanges(x)
            faites = {e["code"]: (e, c) for e, c in j._lignes("lecture", "refus")}
            for code, raison in j.a_examiner().items():
                e, c = faites[code]
                quoi = ", ".join(c.get("champs", ())) or f"refusée : {c.get('motif', '')}"
                vues.setdefault(code, {"code": code, "jour": date.fromisoformat(e["jour"]), "par": e["auteur"], "quoi": quoi, "raison": raison, "peut": e["auteur"] != qui})  # fmt: skip
        return list(vues.values())

    def repondre_lecture(self, qui: str, code: str, conclusion: str) -> None:
        if code not in {x["code"] for x in self.lectures_a_examiner(qui)}:
            raise Irregularite("Cette lecture n'attend pas de réponse")
        conclusion, jour = self._propos(conclusion, True), self.m.aujourdhui()
        with self._journaux_echanges(qui) as journaux:
            for j in journaux.values():
                if code in j.a_examiner():
                    j.repondre(jour, code, conclusion, qui)

    def ecarts_echanges(self) -> list[str]:
        """Readings that one log has and the other lacks."""
        e = self._services({x: self._journal_echanges(x) for x in JOURNAUX})
        return comparer(*e.institutions.values())

    def reponses_lectures(self, qui: str) -> dict[str, str]:
        """What was answered to this account about a reading it reported."""
        siennes, sortie = {x["code"] for x in self.lectures_sur(qui)}, {}
        for x in JOURNAUX:
            sortie |= {
                e["code"]: c["conclusion"] for e, c in self._journal_echanges(x)._lignes("réponse") if e["code"] in siennes
            }
        return sortie

    def attentes_echanges(self, personne: str) -> list[tuple[str, str, date | None]]:
        if not self.controle_les_lectures(personne):
            return []
        n = sum(x["peut"] for x in self.lectures_a_examiner(personne))
        return [(f"Examiner {n} lecture{'s' if n > 1 else ''} des registres", "/echanges", None)] if n else []

    def purger_echanges(self) -> None:
        if self.etat.echanges is None:
            return
        with self._journaux_echanges(None) as journaux:
            for j in journaux.values():
                j.oublier(self.m.aujourdhui(), ENTRETIEN)
