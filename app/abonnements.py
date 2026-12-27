"""Water, waste and the like in the town hall: who subscribes, what the meter says, the bills and what is left to pay.

The rules are in `modules/services_publics`. The town picks its services among the files of `regles/services/`, copied that day.
Subscriptions are a journal, whose contents about a person can be erased.
"""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from app.chiffrage import Fiche
from app.comptes import un_choix
from app.gestes import Geste
from app.urbanisme import MEMBRE, SIEN, _certain, _si_oui, champs_de_donnees, lire_donnees
from modules.agents.journal import Journal
from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import DATE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite, construire, lire_fiche
from modules.regles.commande import montant
from modules.regles.legislation import lire_legislation
from modules.services_publics.abonnement import Abonnement, Facture, Service, lire_service

SERVICES = RACINE / "regles" / "services"


def services_proposes() -> dict[str, str]:
    """The files that describe a service, and not only its prices."""
    fichiers = (f for f in sorted(SERVICES.glob("*.toml")) if "parts" in tomllib.loads(f.read_text(encoding="utf-8")))
    return {f.stem: lire_service(f).nom for f in fichiers}


def copier_service(code: str) -> dict[str, str]:
    fichier = SERVICES / f"{code}.toml"
    regles = {f"regles.{i}": (RACINE / r).read_text(encoding="utf-8") for i, r in enumerate(lire_service(fichier).regles)}
    return {"service": fichier.read_text(encoding="utf-8")} | regles


def lire_copie_service(textes: dict[str, str]) -> Service:
    loi = lire_legislation(*(Fiche(f"{k}.toml", x) for k, x in sorted(textes.items()) if k != "service"))
    copie = type("ServiceCopie", (Service,), {"loi": loi, "__deepcopy__": lambda self, _: self})
    return construire(copie, lire_fiche(Fiche("service.toml", textes["service"])), "service")


@dataclass
class Abonne:
    nom: str
    compte: str
    service: str
    a: Abonnement
    ferme: date | None = None


class Abonnes(Journal):
    GESTES = {"abonnes": "tenir les abonnements"}  # noqa: RUF012

    def __init__(self, services: dict[str, Service]):
        super().__init__()
        self.services = services
        self.abonnes: dict[str, Abonne] = {}

    def ecrire_fait(self, genre: str, code: str, jour: date, par: str, **contenu) -> None:
        self._noter("abonnes", genre, code, jour, par, **contenu)

    def titulaire(self, code: str) -> str | None:
        return self.abonnes[code].compte if code in self.abonnes else None

    def abonner(self, jour: date, par: str, **contenu) -> str:
        code = f"abonne-{1 + sum(e['genre'] == 'abonnement' for e in self.journal)}"
        self.ecrire_fait("abonnement", code, jour, par, **contenu)
        return code

    def _a_abonnement(self, code: str, c: dict, jour: date) -> None:
        a = Abonnement(self.services[c["service"]], code, date.fromisoformat(c["depuis"]), c["index"], c["principale"], c["donnees"])  # fmt: skip
        self.abonnes[code] = Abonne(c["nom"], c["compte"], c["service"], a)

    def _a_releve(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].a.relever(date.fromisoformat(c["le"]), c["index"])

    def _a_facture(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].a.facturer(jour, c["habituelle"])

    def _a_fuite(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].a.attester_reparation(jour, c["numero"])

    def _a_paiement(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].a.payer(date.fromisoformat(c["le"]), c["montant"])

    def _a_aide(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].a.demander_aide(jour)

    def _a_fermeture(self, code: str, c: dict, jour: date) -> None:
        self.abonnes[code].ferme = jour

    def oublier(self, jour: date, code: str, par: str) -> None:
        self._oublier("abonnes", code, jour, par)

    def _a_effacement(self, code: str, c: dict, jour: date) -> None:
        self.abonnes.pop(code, None)


def _a_demander(s: Service) -> list[str]:
    """What the price depends on besides use."""
    return [k for k in s.loi.donnees if k not in (s.quantite, s.duree)]


def _depart(s: Service) -> dict:
    return {k: d for k in _a_demander(s) if (d := s.loi.donnees[k].defaut) is not None}


def _passe(x, quand: date) -> str:
    if quand > x.jour:
        raise Irregularite("Cette date n'est pas encore arrivée")
    return quand.isoformat()


# --- The desk


def _compteur(s: Service) -> Champ:
    return Champ("index", f"Compteur ce jour-là, en {s.unite}", NOMBRE, minimum=0)


def _abonner(s: str) -> Callable:
    def faire(x, v: dict, par: str) -> str:
        code = x.abonnes.abonner(
            x.jour, par, nom=" ".join(v["nom"].split()), compte=x.compte(v.get("compte")), service=s, depuis=_passe(x, v["depuis"]),
            index=v["index"], principale=v["principale"], donnees=lire_donnees(_a_demander(x.abonnes.services[s]), v),
        )  # fmt: skip
        return f"L'abonnement est ouvert, sous le code {code}"

    return faire


def _champs_abonnement(x, s: Service) -> tuple[Champ, ...]:
    return (
        Champ("nom", "Nom de la personne ou du foyer"),
        *un_choix("compte", "Son compte dans le groupe", tuple(x.noms.values()), obligatoire=False, raison="Avec un compte, la personne lit ses factures ici"),
        Champ("depuis", "Abonné depuis le", DATE), _compteur(s), Champ("principale", "C'est sa résidence principale", OUI_NON),
        *champs_de_donnees(s.loi, _a_demander(s)),
    )  # fmt: skip


def _champs_estimation(x, s: Service) -> tuple[Champ, ...]:
    dates = Champ("debut", "Du", DATE), Champ("fin", "Au", DATE)
    return *dates, Champ("quantite", f"Quantité, en {s.unite}", NOMBRE, minimum=0), *champs_de_donnees(s.loi, _a_demander(s))


def estimer(x, s: str, v: dict) -> tuple[Service, date, date, float, dict]:
    service = x.abonnes.services[s]
    if v["fin"] <= v["debut"]:
        raise Irregularite("Le dernier jour vient après le premier")
    donnees = lire_donnees(_a_demander(service), v)
    service.montants(v["debut"], v["fin"], v["quantite"], donnees)  # refuses a year without prices
    return service, v["debut"], v["fin"], v["quantite"], donnees


def gestes_abonnements(services: dict[str, Service]) -> dict[str, Geste]:
    gestes = {}
    for k, s in services.items():
        gestes[f"estimation-{k}"] = Geste(f"Estimer une facture : {s.nom}", MEMBRE, lambda x, s=s: _champs_estimation(x, s), lambda x, v, par: None, "Un calcul, qui ne garde rien.", True, lambda x, s=s: _depart(s) | {"debut": date(x.jour.year, 1, 1), "fin": x.jour})  # fmt: skip
        gestes[f"abonnement-{k}"] = Geste(f"Ouvrir un abonnement : {s.nom}", "facturer", lambda x, s=s: _champs_abonnement(x, s), _abonner(k), depart=lambda x, s=s: _depart(s) | {"depuis": x.jour, "index": 0})  # fmt: skip
    return gestes


# --- One subscription


def _abonne(x) -> Abonne | None:
    return x.abonnes.abonnes.get(x.objet)


def _ouvert(x) -> bool:
    return (y := _abonne(x)) is not None and y.ferme is None


def _dire(x, genre: str, par: str, mot: str, prevenir: bool = False, **contenu) -> str:
    x.abonnes.ecrire_fait(genre, x.objet, x.jour, par, **contenu)
    if prevenir and _abonne(x).compte:
        x.noter.append(("commune.signalee", {"pour": [_abonne(x).compte], "lien": f"/commune/abonnements/{x.objet}"}))
    return mot


def a_facturer(y: Abonne) -> bool:
    return y.a.releves[-1][0] > max((f.fin for f in y.a.factures), default=y.a.debut)


def _champs_facture(x) -> tuple[Champ, ...]:
    if (y := _abonne(x)) is None or not a_facturer(y):
        return ()
    certain = _certain(f"Facturer jusqu'au relevé du {y.a.releves[-1][0]:%d/%m/%Y}")
    if (fuite := y.a.service.fuite) and y.a.habituelle(max((f.fin for f in y.a.factures), default=y.a.debut), y.a.releves[-1][0]) is None:  # fmt: skip
        raison = f"L'abonnement a moins de {fuite.annees} ans : sans cette référence, une fuite ne se voit pas"
        return *certain, Champ("habituelle", "Consommation habituelle du quartier sur ce temps", NOMBRE, False, minimum=0, raison=raison)  # fmt: skip
    return certain


def _facturer(x, v: dict, par: str) -> str:
    _dire(x, "facture", par, "", True, habituelle=v.get("habituelle"))
    f = _abonne(x).a.factures[-1]
    alerte = ". Elle dépasse de loin l'habitude : la personne doit être prévenue d'une fuite possible" if _abonne(x).a.anormale(f) else ""  # fmt: skip
    return f"La facture {f.numero} est de {montant(f.total)} €{alerte}"


def _fuites(x) -> dict[str, Facture]:
    if (y := _abonne(x)) is None:
        return {}
    corrigees = {f.corrige for f in y.a.factures}
    return {f"Facture {f.numero}, du {f.jour:%d/%m/%Y}": f for f in y.a.factures if y.a.anormale(f) and f.numero not in corrigees}  # fmt: skip


def _attester(x, v: dict, par: str) -> str:
    _dire(x, "fuite", par, "", True, numero=_fuites(x)[v["facture"]].numero)
    return f"La facture est corrigée de {montant(-_abonne(x).a.factures[-1].total)} €"


def _payer(x, v: dict, par: str) -> str:
    if v["montant"] > max(0.0, _abonne(x).a.solde(x.jour)):
        raise Irregularite(f"Il reste {montant(max(0.0, _abonne(x).a.solde(x.jour)))} € à payer, pas plus")
    return _dire(x, "paiement", par, "Le paiement est noté", le=_passe(x, v["le"]), montant=v["montant"])


def _aidable(x) -> bool:
    y = _abonne(x)
    return y is not None and y.a.service.aide is not None and bool(y.a.restes(x.jour)) and x.jour not in y.a.aides


def effacable(y: Abonne, jour: date) -> bool:
    return y.ferme is not None and not a_facturer(y) and y.a.solde(jour) == 0


GESTES_ABONNE = {
    "releve": Geste("Noter un relevé", "facturer", lambda x: (Champ("le", "Relevé du", DATE), _compteur(_abonne(x).a.service)) if _ouvert(x) else (), lambda x, v, par: _dire(x, "releve", par, "Le relevé est noté", le=_passe(x, v["le"]), index=v["index"]), courante=True, depart=lambda x: {"le": x.jour}),
    "facture": Geste("Facturer", "facturer", _champs_facture, _si_oui(_facturer), "L'app ne l'envoie pas. Une personne qui a un compte la lit ici.", True),
    "paiement": Geste("Noter un paiement", "payer", lambda x: (Champ("le", "Payé le", DATE), Champ("montant", "Montant", NOMBRE, minimum=0.01)) if _abonne(x) and _abonne(x).a.restes(x.jour) else (), _payer, "Il va d'abord à la facture la plus ancienne.", True, lambda x: {"le": x.jour, "montant": _abonne(x).a.solde(x.jour)} if _abonne(x) else {}),
    "fuite": Geste("Corriger après une fuite réparée", "facturer", lambda x: un_choix("facture", "Facture", tuple(_fuites(x))), _attester, "Quand la personne prouve la réparation dans le délai, ce qui dépasse la limite lui est rendu.", True),
    "aide": Geste("Dire qu'une aide est demandée", SIEN, lambda x: _certain("Une demande d'aide au paiement est faite aujourd'hui") if _aidable(x) else (), _si_oui(lambda x, v, par: _dire(x, "aide", par, "C'est noté : le recouvrement attend la réponse")), "L'app ne fait pas la demande elle-même.", True),
    "fermeture": Geste("Fermer cet abonnement", "facturer", lambda x: _certain("Plus aucun relevé ne sera noté") if _ouvert(x) else (), _si_oui(lambda x, v, par: _dire(x, "fermeture", par, "L'abonnement est fermé")), "Notez le dernier relevé avant."),
    "effacement": Geste("Effacer cet abonnement", "facturer", lambda x: _certain("Effacer ce dossier pour toujours") if _abonne(x) and effacable(_abonne(x), x.jour) else (), _si_oui(lambda x, v, par: x.abonnes.oublier(x.jour, x.objet, par)), "Possible une fois fermé et soldé. Voyez la durée avec les archives."),
}  # fmt: skip
