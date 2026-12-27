"""A town hall in the app: its council, its acts, its books, its staff, its registers.

The rules are in `modules/commune`. Who may do what comes from the functions held there, not from the roles of the group. Each part
keeps a journal of its own, and the chain of the group only holds the last fingerprint of each.
"""

import copy
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date

from app.abonnements import Abonnes, lire_copie_service
from app.chiffrage import Fiche
from app.gestes import Geste, verifier_saisie
from app.gestes_commune import Carnet, Guichet, delivrer, essayer, gestes_du_guichet
from app.personnel import EMPLOYE, compte_et_nom
from app.urbanisme import MEMBRE, SIEN, Lieu, Terrains, lire_lieu
from modules.agents.journal import Journal
from modules.agents.paie import ReglesPaie
from modules.agents.patrimoine import ReglesPatrimoine
from modules.commune.commune import PARTIES, Commune
from modules.commune.etat_civil import ReglesEtatCivil
from modules.commune.regles import REGLES, ReglesCommune, lire_regles_commune
from modules.commune.services import ReglesServices
from modules.comptabilite.regles import ReglesComptables
from modules.deliberation.actes import lire_regles_actes
from modules.deliberation.assemblees import lire_assemblee
from modules.deliberation.votes import lire_regle
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite, construire, lire_fiche
from modules.services_publics.abonnement import Service

COMMUNES = REGLES / "communes"
IMPOSSIBLE = "Votre fonction ne le permet pas, ou il n'y a rien à faire ici pour l'instant"
# Who may open each desk: whoever may do one of these things there. None is for every member.
GUICHETS = {
    "conseil": None,
    "actes": None,
    "comptes": None,
    "biens": None,
    "personnel": ("effectifs", "conges", "etablir_paie"),
    "etat-civil": ("etat_civil", "delivrer"),
    "services": ("services", "facturer"),
    "courrier": ("courrier",),
    "urbanisme": None,
    "abonnements": None,
}
# At a desk open to all, who works there.
TIENNENT = {
    "conseil": ("conseil",),
    "actes": ("conseil", "publier", "decider"),
    "comptes": ("engager", "ordonner", "payer", "ecrire"),
    "biens": ("inventorier",),
    "urbanisme": ("publier", "decider"),
    "abonnements": ("facturer", "payer"),
}
PLUS = ("urbanisme", "abonnements")  # opened when the town hall needs them
SANS_COMPTE = {
    "personnel": "effectifs",
    "urbanisme": "publier",
    "abonnements": "facturer",
}  # who asks for someone without an account


def _fichiers(r: ReglesCommune) -> dict[str, str]:
    """The files that these rules name: a short key to where each one is."""
    return {
        "assemblee": f"regles/assemblees/{r.assemblee}.toml",
        **{f"votes.{k}": f"regles/votes/{v}.toml" for k, v in r.votes.items()},
        "actes": f"regles/actes/{r.actes}.toml",
        "comptables": f"modules/comptabilite/regles/{r.comptabilite}.toml",
        "etat_civil": f"regles/etat_civil/{r.etat_civil}.toml",
        "services": f"regles/quotidien/{r.services}.toml",
        **{f"paie.{k}": f"regles/paie/{v}.toml" for k, v in r.paie.items()},
        "patrimoine": f"regles/patrimoine/{r.patrimoine}.toml",
    }


def lire_copie_commune(texte: str, copies: dict[str, str]) -> ReglesCommune:
    """The rules as they were copied in the group: a file changed since changes nothing."""

    def lire(cle: str, classe):
        return construire(classe, lire_fiche(Fiche(f"{cle}.toml", copies[cle])), cle)

    def lire_tous(prefixe: str, lire_un) -> dict:
        return {k.removeprefix(prefixe): lire_un(k) for k in copies if k.startswith(prefixe)}

    lues = {
        "regles_assemblee": lire_assemblee(Fiche("assemblee.toml", copies["assemblee"])),
        "regles_votes": lire_tous("votes.", lambda k: lire_regle(Fiche(f"{k}.toml", copies[k]))),
        "regles_actes": lire_regles_actes(Fiche("actes.toml", copies["actes"])),
        "regles_comptables": lire("comptables", ReglesComptables),
        "regles_etat_civil": lire("etat_civil", ReglesEtatCivil),
        "regles_services": lire("services", ReglesServices),
        "regles_paie": lire_tous("paie.", lambda k: lire(k, ReglesPaie)),
        "regles_patrimoine": lire("patrimoine", ReglesPatrimoine),
    }
    copiees = type("ReglesCopiees", (ReglesCommune,), lues)
    return construire(copiees, lire_fiche(Fiche("commune.toml", texte)), "commune")


@dataclass(frozen=True)
class Mairie:
    nom: str
    regles: ReglesCommune
    identite: str = ""  # at the head of each payslip
    employeur: dict[str, float] = field(default_factory=dict)
    lieu: Lieu | None = None
    services: dict[str, Service] = field(default_factory=dict)

    def journaux_de_plus(self) -> dict[str, Journal]:
        lieu = {"urbanisme": Terrains(self.lieu)} if self.lieu else {}
        return lieu | ({"abonnements": Abonnes(self.services)} if self.services else {})


class EtatCommune:
    def __init__(self):
        super().__init__()
        self.mairie: Mairie | None = None

    def _commune_ouverte(self, c, auteur, jour) -> None:
        self.mairie = Mairie(c["nom"], lire_copie_commune(c["texte"], c["copies"]))

    def _commune_reglee(self, c, auteur, jour) -> None:
        self.mairie = replace(self.mairie, identite=c["identite"], employeur=c["donnees"])

    def _commune_etendue(self, c, auteur, jour) -> None:
        if c["ou"] == "urbanisme":
            self.mairie = replace(self.mairie, lieu=lire_lieu(c["textes"]))
        else:
            services = self.mairie.services | {c["code"]: lire_copie_service(c["textes"])}
            self.mairie = replace(self.mairie, services=services)

    def _commune_signalee(self, c, auteur, jour) -> None:
        pass  # only there to tell the person concerned

    def _commune_convoquee(self, c, auteur, jour) -> None:
        pass  # only there to tell the councillors

    def _commune_publiee(self, c, auteur, jour) -> None:
        pass  # only there to tell everyone


class ActionsCommune:
    _mairie_lue: tuple[Mairie, dict, Commune, Carnet] | None = None

    def communes_possibles(self) -> dict[str, str]:
        if self.etat.mairie is not None:
            return {}
        return {f.stem: lire_regles_commune(f).nom for f in sorted(COMMUNES.glob("*.toml"))}

    def ouvrir_commune(self, qui: str, code: str, nom: str) -> None:
        self._exiger(qui, "organiser")
        nom = " ".join(nom.split())
        if code not in self.communes_possibles():
            raise Irregularite("Choisissez des règles dans la liste")
        if not 2 <= len(nom) <= 80:
            raise Irregularite("Donnez le nom de la commune, de 2 à 80 caractères")
        fichier = COMMUNES / f"{code}.toml"
        copies = {k: (RACINE / f).read_text(encoding="utf-8") for k, f in _fichiers(lire_regles_commune(fichier)).items()}
        self._noter(qui, "commune.ouverte", nom=nom, texte=fichier.read_text(encoding="utf-8"), copies=copies)

    # --- Reading

    def _charger_commune(self) -> tuple[Commune, Carnet]:
        """The town hall as it stands. It is only read: what writes works on a copy."""
        etat = self.etat
        if (mairie := etat.mairie) is None:
            raise Irregularite("Ce groupe ne tient pas de mairie")
        tetes = {k: v for k, v in etat.tetes.items() if k.startswith("commune.")}
        if self._mairie_lue is None or self._mairie_lue[0] is not mairie or self._mairie_lue[1] != tetes:
            c = Commune(mairie.regles, f"{etat.institution}/commune", mairie.employeur)
            c.comptes.entrees = self._relire_livre("commune.comptes")
            for e in c.comptes.entrees:
                c.comptes._appliquer(e)
            c.actes.entrees = self._relire_livre("commune.actes")
            for nom in PARTIES[2:]:
                self._relire_journal(f"commune.{nom}", getattr(c, nom))
            self._relire_journal("commune.conseil", c)
            carnet = self._relire_journal("commune.carnet", Carnet())
            carnet.plus = {k: self._relire_journal(f"commune.{k}", j) for k, j in mairie.journaux_de_plus().items()}
            self._mairie_lue = (mairie, tetes, c, carnet)
        return self._mairie_lue[2:]

    def _guichet_de(self, qui: str, objet: str, c: Commune, carnet: Carnet) -> Guichet:
        return Guichet(
            c, carnet, self.m.aujourdhui(), self._par or qui, objet, self.m.personnes(), self.etat.mairie.identite, qui
        )

    def sert(self, qui: str, ou: str) -> bool:
        """Whether this person works at that desk."""
        c, _ = self._charger_commune()
        gestes = GUICHETS[ou] or TIENNENT[ou]
        return any(c.peut(qui, g, self.m.aujourdhui()) for g in gestes)

    def mes_contrats_communaux(self, qui: str) -> list[str]:
        if self.etat.mairie is None:
            return []
        return [k for k, x in self._charger_commune()[0].personnel.contrats.items() if compte_et_nom(x.personne)[0] == qui]

    def guichet(self, qui: str, ou: str, objet: str = "", neuf: tuple[Commune, Carnet] | None = None) -> Guichet:
        """A desk, or one thing of it, for whoever may see it."""
        self._exiger(qui, "lire")
        x = self._guichet_de(qui, objet, *(neuf or self._charger_commune()))
        ouvert = (GUICHETS[ou] is None and (ou not in PLUS or ou in x.carnet.plus)) or self.sert(qui, ou)
        if ou == "personnel" and not ouvert:
            siens = self.mes_contrats_communaux(qui)
            ouvert = bool(siens) and (not objet or (x.bureau.contrat is not None and x.bureau.contrat.code in siens))
        if ou in PLUS and ouvert and (sien := self._titulaire(ou, x)) is not None:
            ouvert = sien == qui or self.sert(qui, ou)
        if not ouvert or (objet and not self._existe(ou, x)):
            raise Irregularite("Introuvable, ou votre fonction ne le permet pas")
        if ou == "actes" and objet and not self.sert(qui, ou) and "publication" not in x.c.actes.formalites(objet):
            raise Irregularite("Introuvable, ou votre fonction ne le permet pas")
        return x

    @staticmethod
    def _titulaire(ou: str, x: Guichet) -> str | None:
        """The account of the person this is about, empty when they have none. None when it is about nobody."""
        if ou in PLUS:
            return x.carnet.plus[ou].titulaire(x.objet)
        if ou == "personnel" and x.bureau.contrat:
            return compte_et_nom(x.bureau.contrat.personne)[0]
        return x.carnet.familles[x.objet]["compte"] if ou == "services" and x.objet in x.carnet.familles else None

    @staticmethod
    def _existe(ou: str, x: Guichet) -> bool:
        c, p = x.c, x.c.personnel
        connus = {
            "conseil": (c.etat.reunions, x.carnet.points),
            "actes": (c.actes.actes(),),
            "biens": (c.patrimoine.biens,),
            "personnel": (p.contrats, p.conges, p.regles),
            "etat-civil": (c.etat_civil.actes,),
            "services": (x.carnet.familles, c.regles.regles_services.services),
            "courrier": (c.courrier.lettres,),
            "urbanisme": (x.terrains.demandes, x.terrains.cadastre.parcelles) if ou == "urbanisme" else (),
            "abonnements": (x.abonnes.abonnes,) if ou == "abonnements" else (),
        }
        return any(x.objet in y for y in connus.get(ou, ()))

    def ouvrir_en_mairie(self, qui: str, ou: str, objet: str) -> Guichet:
        """Something about a person: whoever opens it leaves a trace, which that person sees when they have an account."""
        x = self.guichet(qui, ou, objet)
        compte = self._titulaire(ou, x)
        if compte != qui and (compte is not None or ou not in PLUS):
            self.m.tracer(f"mairie, {objet} ouvert", compte or None, self._par or qui)
        return x

    # --- Doing

    def gestes_commune(self, qui: str, ou: str, x: Guichet) -> dict[str, Geste]:
        """What this person may do there now."""
        compte = self._titulaire(ou, x) if ou in SANS_COMPTE else None
        sien = bool(compte) and compte in {qui, self._par}

        def permis(k: str, f: Geste) -> bool:
            if f.droit == MEMBRE:
                return True
            if f.droit in (EMPLOYE, SIEN):  # someone without an account asks through those who work there
                return sien or (compte == "" and x.c.peut(qui, SANS_COMPTE[ou], x.jour))
            if k == "installation" and not x.c.journal:
                return self.peut(qui, "organiser")
            return x.c.peut(qui, f.droit, x.jour) and not sien

        return {k: f for k, f in gestes_du_guichet(ou, x).items() if permis(k, f) and f.champs(x)}

    @contextmanager
    def _mairie_ouverte(self, qui: str) -> Iterator[tuple[Commune, Carnet]]:
        """The town hall, to write in. All of it is kept, or none."""
        with self.m.verrou:
            c, carnet = copy.deepcopy(self._charger_commune())
            journaux = {f"commune.{k}": getattr(c, k) for k in PARTIES[2:]} | {"commune.conseil": c, "commune.carnet": carnet}
            journaux |= {f"commune.{k}": j for k, j in carnet.plus.items()}
            avant = {k: (len(j.journal), set(j.contenus)) for k, j in journaux.items()}
            livres = {"commune.comptes": len(c.comptes.entrees), "commune.actes": len(c.actes.entrees)}
            c._brancher()
            c.personnel.autorise = None  # a contract is kept with a name, which the module cannot match: the app checked
            try:
                with self.m.ecriture():
                    yield c, carnet
                    for k, rang in livres.items():
                        self._garder_suite(qui, k, (c.comptes if k == "commune.comptes" else c.actes).entrees, rang, {}, set())
                    for k, (rang, connus) in avant.items():
                        j = getattr(c, k.removeprefix("commune.")) if k.removeprefix("commune.") in PARTIES else journaux[k]
                        self._garder_suite(qui, k, j.journal, rang, j.contenus, connus - set(j.contenus))
            except ValueError as e:
                if isinstance(e, Irregularite):
                    raise
                raise Irregularite("Les règles de cette commune ne permettent pas cette opération") from e

    def agir_commune(self, qui: str, ou: str, objet: str, acte: str, valeurs: dict) -> str | None:
        return self._agir_commune(qui, ou, objet, acte, valeurs, None)

    def _agir_commune(self, qui: str, ou: str, objet: str, acte: str, valeurs: dict, faire) -> str | None:
        with self._mairie_ouverte(qui) as neuf:
            x = self.guichet(qui, ou, objet, neuf)
            f = self.gestes_commune(qui, ou, x).get(acte)
            if f is None:
                raise Irregularite(IMPOSSIBLE)
            mot = (faire or f.faire)(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)
            for genre, contenu in x.noter:
                self._noter(qui, genre, **contenu)
        return mot

    def delivrer_copie(self, qui: str, numero: str, valeurs: dict) -> str:
        """The text of a copy, which is not kept: the register only says that one left."""
        return self._agir_commune(qui, "etat-civil", numero, "copie", valeurs, delivrer)

    def essayer_paie_communale(self, qui: str, valeurs: dict) -> tuple[date, dict[str, dict]]:
        x = self.guichet(qui, "personnel")
        if (f := self.gestes_commune(qui, "personnel", x).get("paie")) is None:
            raise Irregularite(IMPOSSIBLE)
        return essayer(x, verifier_saisie(f.champs(x), valeurs))

    # --- What waits, and what is kept about someone

    def attentes_commune(self, personne: str) -> list[tuple[str, str, date | None]]:
        if self.etat.mairie is None:
            return []
        c, carnet = self._charger_commune()
        jour, attentes = self.m.aujourdhui(), []
        if c.peut(personne, "conseil", jour) and (taches := c.a_faire(jour)):
            quand = min((q for q, _ in taches if q), default=None)
            attentes.append((f"Mairie : {len(taches)} chose{'s' if len(taches) > 1 else ''} à faire", "/commune", quand))
        for r in c.etat.reunions.values():
            if r.pv is None and r.seance >= jour and personne in c.conseil(r.seance):
                attentes.append((f"Venir au conseil municipal du {r.seance:%d/%m/%Y}", f"/commune/conseil/{r.code}", r.seance))
        return attentes + self._attentes_de_plus(personne, c, carnet, jour)

    def _attentes_de_plus(self, personne: str, c: Commune, carnet: Carnet, jour: date) -> list[tuple[str, str, date | None]]:
        attentes = []
        for k, d in carnet.plus["urbanisme"].demandes.items() if "urbanisme" in carnet.plus else ():
            etat, lien = d.dossier.etat(jour), f"/commune/urbanisme/{k}"
            if d.finie(jour):
                continue
            if personne == d.qui:
                if etat.manquantes:
                    attentes.append((f"Remettre les pièces de la demande « {d.projet.nom} »", lien, None))
            elif c.peut(personne, "decider", jour):
                attentes.append((f"Répondre à la demande « {d.projet.nom} »", lien, etat.limite))
        for k, y in carnet.plus["abonnements"].abonnes.items() if "abonnements" in carnet.plus else ():
            if y.compte == personne:
                for n in y.a.restes(jour):
                    f = y.a.factures[n - 1]
                    attentes.append((f"Payer la facture {n}, {y.a.service.nom}", f"/commune/abonnements/{k}", y.a.service.paiement.fin(f.jour)))  # fmt: skip
        return attentes

    def ma_mairie(self, qui: str) -> list[dict]:
        """What the town hall holds about someone, for the copy of their data."""
        if self.etat.mairie is None:
            return []
        c, carnet = self._charger_commune()
        codes = {*self.mes_contrats_communaux(qui), *(k for k, x in carnet.familles.items() if x["compte"] == qui)}
        codes |= {e["code"] for j in carnet.plus.values() for e in j.journal if j.titulaire(e["code"]) == qui}
        siens = [
            {"jour": e["jour"], "genre": e["genre"], "code": e["code"], "contenu": j.contenus.get(e["rang"])}
            for j in (c.personnel, c.services, carnet, *carnet.plus.values()) for e in j.journal if e["code"] in codes
        ]  # fmt: skip
        if elu := c.etat.elus.get(qui):
            siens.append({"genre": "élu", "nom": elu.nom, "naissance": elu.naissance.isoformat()})
        return siens
