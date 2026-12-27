"""An institution composed in the app: which pieces, which settings, then the rule files they make. Nobody touches the code.

What comes out are the same files as those of `regles/`, kept in one event. From there the pages of the association serve: only the
pieces chosen show. Whether the law allows these settings is not checked here, and each page says so.
"""

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction

from app.chiffrage import Fiche
from app.comptes import lire_regles_comptables, un_choix
from app.gestes import verifier_saisie
from app.registres import TENIR
from app.statuts import lire_composee
from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import ORGANISER
from modules.institution.statuts import StatutsInstitution
from modules.registres.champs import LISTE, NOMBRE, OUI_NON, Champ
from modules.registres.regles import lire_regles_registres
from modules.reglement import Irregularite

SANS_LOI = (
    "L'app vérifie que ces réglages vont ensemble, pas que la loi les permet. "
    "Avant de vous en servir pour de vrai, faites-les relire par quelqu'un qui connaît le droit"
)
REPORT, PARTAGE = "Gardé pour l'année suivante", "Partagé entre les membres, après une mise en réserve"
AUSSITOT, PUBLIEE = "Aussitôt le procès-verbal enregistré", "Une fois la décision publiée"
TRANSMISE = "Une fois la décision publiée et transmise à une autorité"
FORMALITES = {PUBLIEE: ("publication",), TRANSMISE: ("publication", "transmission")}
SIMPLE, DEUX_TIERS = "exemple-majorite-simple", "exemple-majorite-des-deux-tiers"
MAJORITES = {"Plus de la moitié des voix": SIMPLE, "Deux tiers des voix": DEUX_TIERS}
NOM = "institution"  # the name its own rule files go by

ASSOCIATION, COOPERATIVE = "fr-association", "fr-cooperative"
COMPTES = {  # where each piece writes, in each chart of accounts that knows them
    ASSOCIATION: {"cotisations": "756", "dons": "7541", "ventes": "70", "excedent": "110", "deficit": "119"},
    COOPERATIVE: {
        "cotisations": "75", "dons": "75", "ventes": "707", "excedent": "110", "deficit": "119", "capital": "1013",
        "banque": "512", "legale": "1061", "statutaire": "1063", "dus": "457",
    },
}  # fmt: skip
CARNETS = {  # what an office holds: the question asked, then the acts it gives
    "f_membres": ("Tient la liste des membres", ("inscrire",)),
    "f_argent": (
        "Tient l'argent et les comptes",
        ("encaisser", "vendre", "budgeter", "engager", "ordonner", "payer", "ecrire", "cloturer"),
    ),
    "f_assemblees": ("Convoque les assemblées et applique leurs décisions", ("convoquer", "publier", "declarer")),
}

PIECES = (
    Champ("cotisations", "Les membres paient une cotisation", OUI_NON),
    Champ("dons", "L'institution reçoit des dons", OUI_NON),
    Champ("parts", "Les membres achètent des parts", OUI_NON, raison="Elles sont remboursées à qui s'en va, et ne donnent pas plus de voix"),
    Champ("ventes", "Elle vend quelque chose", OUI_NON),
    *un_choix("resultat", "Ce qui reste à la fin de l'année", (REPORT, PARTAGE), raison="Un partage demande des parts et des ventes"),
    *un_choix("effet", "Quand une décision votée s'applique", (AUSSITOT, *FORMALITES), raison="Une élection s'applique toujours aussitôt"),
)  # fmt: skip
PIECES_AU_DEPART = {"cotisations": True, "dons": False, "parts": False, "ventes": False, "resultat": REPORT, "effet": AUSSITOT}


def _nombre(code: str, nom: str, minimum: int = 0, **plus) -> Champ:
    return Champ(code, nom, NOMBRE, minimum=minimum, **plus)


def pieces_de(v: dict) -> list[str]:
    """The names that the factory knows, from what was answered."""
    choisies = [p for p in ("cotisations", "dons", "parts", "ventes") if v.get(p)]
    partage = v.get("resultat") == PARTAGE
    if partage and not {"parts", "ventes"} <= set(choisies):
        raise Irregularite("Un partage entre les membres suit leurs parts et leurs achats : il faut des parts et des ventes")
    return [*choisies, "partage" if partage else "report", *(["formalites"] if v.get("effet") in FORMALITES else [])]


def reglages(v: dict) -> tuple[Champ, ...]:
    """What is asked once the pieces are chosen."""
    p, champs = pieces_de(v), []
    if "cotisations" in p:
        ligne = (
            Champ("t_nom", "Nom du tarif"),
            _nombre("t_montant", "Montant pour une période"),
            Champ("t_libre", "Un membre peut donner plus", OUI_NON, obligatoire=False),
            Champ("t_organisation", "C'est un tarif pour les organisations", OUI_NON, obligatoire=False),
        )
        champs += [
            Champ("tarifs", "Cotisation", LISTE, champs=ligne, raison="Une ligne par tarif"),
            _nombre("periode", "Une cotisation dure, en mois", 1),
        ]
    if "parts" in p:
        champs += [
            Champ("part_valeur", "Prix d'une part", NOMBRE, minimum=0.01),
            _nombre("part_minimum", "Nombre de parts pour être membre, au moins", 1),
        ]
    if "ventes" in p:
        raison = "En pourcentage. L'app prévient quand c'est dépassé. Vide : aucune limite"
        champs.append(
            _nombre("clients_max", "Part des ventes faites à des non-membres, au plus", obligatoire=False, raison=raison)
        )
    if "partage" in p:
        champs += [
            _nombre("reserve", "Part de l'excédent mise en réserve, en %, au moins", raison="Jusqu'à ce que les réserves égalent le capital"),
            _nombre("interet_max", "Intérêt versé sur les parts, en % par an, au plus"),
        ]  # fmt: skip
    if {"cotisations", "parts"} & set(p):
        champs.append(Champ("a_jour", "Pour voter, il faut avoir payé ce qu'on doit", OUI_NON))
    ligne = (
        Champ("f_nom", "Nom de la fonction", raison="Pas le nom d'une personne"),
        _nombre("f_nombre", "Combien de personnes, au plus", 1),
        *(Champ(k, titre, OUI_NON, obligatoire=False) for k, (titre, _) in CARNETS.items()),
    )
    return (
        *champs,
        _nombre("age_min", "Âge pour voter, au moins", obligatoire=False, raison="Vide : pas de condition. Sinon, la date de naissance est demandée"),
        _nombre("anciennete", "Mois d'adhésion avant de voter", obligatoire=False, raison="Vide : on vote aussitôt"),
        *un_choix("majorite", "Pour adopter une décision ordinaire", tuple(MAJORITES)),
        _nombre("convocation", "Jours entre la convocation et l'assemblée, au moins", raison="Avec 0, une assemblée peut se tenir le jour même : pratique pour essayer"),
        _nombre("quorum", "Part des membres qui doit être là pour voter, en %", raison="0 : pas de minimum"),
        _nombre("pouvoirs", "Pouvoirs qu'une personne peut porter, au plus"),
        Champ("fonctions", "Fonction", LISTE, champs=ligne, raison="Une ligne par fonction. À elles toutes, elles tiennent les membres, l'argent et les assemblées"),
        _nombre("mandat", "Durée d'un mandat, en mois", 1, obligatoire=False, raison="Vide : sans fin"),
        Champ("cumul", "Une personne peut avoir plusieurs fonctions", OUI_NON),
    )  # fmt: skip


def reglages_au_depart(v: dict) -> dict:
    """An ordinary institution, to change rather than to write from nothing."""
    fonctions = [
        {"f_nom": "Présidence", "f_nombre": 1, "f_membres": True, "f_assemblees": True},
        {"f_nom": "Trésorerie", "f_nombre": 1, "f_membres": True, "f_argent": True},
    ]
    tout = {
        "tarifs": [{"t_nom": "Plein tarif", "t_montant": 20}], "periode": 12, "part_valeur": 20, "part_minimum": 1, "reserve": 15,
        "interet_max": 2, "a_jour": True, "majorite": next(iter(MAJORITES)), "convocation": 15, "quorum": 25, "pouvoirs": 2,
        "fonctions": fonctions, "mandat": 24, "cumul": False,
    }  # fmt: skip
    return {c.code: tout[c.code] for c in reglages(v) if c.code in tout}


# --- From the answers to the rule files


def _toml(valeur) -> str:
    if isinstance(valeur, str):  # a JSON string is a TOML one, but for the character 127
        return json.dumps(valeur, ensure_ascii=False).replace("\x7f", "")
    if isinstance(valeur, bool | int):
        return json.dumps(valeur)
    if isinstance(valeur, dict):
        return "{ " + ", ".join(f"{k} = {_toml(x)}" for k, x in valeur.items()) + " }"
    return "[" + ", ".join(_toml(x) for x in valeur) + "]"


def _ecrire(entete: dict, tables: dict[str, dict] | None = None) -> str:
    lignes = [f"{k} = {_toml(x)}" for k, x in entete.items()]
    for nom, table in (tables or {}).items():
        lignes += ["", f"[{nom}]", *(f"{k} = {_toml(x)}" for k, x in table.items())]
    return "\n".join(lignes) + "\n"


def _codes(noms: Iterable[str], quoi: str) -> dict[str, str]:
    """A short code for each name, to be read in the file."""
    codes: dict[str, str] = {}
    for nom in noms:
        if nom.casefold() in {x.casefold() for x in codes}:
            raise Irregularite(f"Deux {quoi} ont le même nom : {nom}")
        lettres = unicodedata.normalize("NFKD", nom.casefold()).encode("ascii", "ignore").decode()
        base = code = re.sub(r"[^a-z0-9]+", "_", lettres).strip("_")[:40] or "sans_nom"
        while code in codes.values():
            code = f"{base}_{len(codes) + 1}"
        codes[nom] = code
    return codes


def _part(pourcent: float, champ: str) -> str:
    if (part := Fraction(str(pourcent)) / 100) > 1:
        raise Irregularite(f"« {champ} » : 100 % au plus")
    return str(part)


def _montant(valeur: float, champ: str) -> int | str:
    exact = Decimal(str(valeur))
    if exact != round(exact, 2):
        raise Irregularite(f"« {champ} » : au plus deux chiffres après la virgule")
    return int(exact) if exact == int(exact) else f"{exact:f}"


def _propre(texte: str) -> str:
    return " ".join("".join(x for x in texte if x.isprintable() or x.isspace()).split())


def _fonctions(lignes: list[dict], permis: set[str]) -> dict[str, dict]:
    noms = [_propre(x["f_nom"]) for x in lignes]
    codes, fonctions = _codes(noms, "fonctions"), {}
    for nom, x in zip(noms, lignes, strict=True):
        gestes = [g for k, (_, siens) in CARNETS.items() if x.get(k) for g in siens if g in permis]
        fonctions[codes[nom]] = {"nom": nom, "nombre": x["f_nombre"], "minimum": int(bool(gestes)), "gestes": gestes}
    for k, (titre, _) in CARNETS.items():
        if not any(x.get(k) for x in lignes):
            raise Irregularite(f"Aucune fonction ne fait ceci : « {titre} »")
    return fonctions


@dataclass(frozen=True)
class Composee:
    """The files of one institution, before they are kept."""

    texte: str
    annexes: dict[str, str]
    statuts: StatutsInstitution


DECIMAUX = {"t_montant", "part_valeur", "clients_max", "reserve", "interet_max", "quorum"}
PLAFONDS = {"t_montant": 1_000_000, "part_valeur": 1_000_000, "part_minimum": 1_000_000}


def _nets(champs: Iterable[Champ], v: dict) -> dict:
    """The same answers, with months, days and people as whole numbers, unlike amounts and shares."""
    nets = dict(v)
    for c in champs:
        if c.code not in v:
            continue
        if c.type == LISTE:
            nets[c.code] = [_nets(c.champs, ligne) for ligne in v[c.code]]
        elif c.type == NOMBRE:
            if v[c.code] > PLAFONDS.get(c.code, 1_000):
                raise Irregularite(f"« {c.nom} » : ce nombre est trop grand")
            if c.code not in DECIMAUX:
                if v[c.code] != int(v[c.code]):
                    raise Irregularite(f"« {c.nom} » : un nombre entier est attendu")
                nets[c.code] = int(v[c.code])
    return nets


def composer(nom: str, choix: dict, valeurs: dict, plan: str, registres, comptabilite, jour: date) -> Composee:
    """The rule files that these answers make. `plan` is the chart of accounts, by the name of its file."""
    choix, champs = verifier_saisie(PIECES, choix), reglages(choix)
    v, pieces = _nets(champs, verifier_saisie(champs, valeurs)), pieces_de(choix)
    titres = {c.code: c.nom for c in champs}
    source = f"Composé dans l'app le {jour:%d/%m/%Y}. Personne n'a vérifié que la loi le permet"
    formalites, majorite = FORMALITES.get(choix["effet"]), MAJORITES[v["majorite"]]
    tables: dict[str, dict] = {}
    if "cotisations" in pieces:
        noms = [_propre(x["t_nom"]) for x in v["tarifs"]]
        codes = _codes(noms, "tarifs")
        tables["tarifs"] = {
            codes[n]: {"nom": n, "montant": _montant(x["t_montant"], n)}
            | {k: True for k in ("libre", "organisation") if x.get(f"t_{k}")}
            for n, x in zip(noms, v["tarifs"], strict=True)
        }
        if all("organisation" in t for t in tables["tarifs"].values()):
            raise Irregularite("Il faut au moins un tarif pour les personnes : ce sont elles qui tiennent les fonctions")
        tables["periode"] = {"mois": v["periode"]}
    if "parts" in pieces:
        minimum = v["part_minimum"]
        prix = _montant(v["part_valeur"], titres["part_valeur"])
        tables["parts"] = {"valeur": prix, "minimum": minimum, "minimum_organisation": minimum}
    if "ventes" in pieces and "clients_max" in v:
        tables["clients"] = {"part_max": _part(v["clients_max"], titres["clients_max"])}
    if "partage" in pieces:
        tables["partage"] = {k: _part(v[k], titres[k]) for k in ("reserve", "interet_max")}
    vote = {"a_jour": v.get("a_jour", False)} | ({"age_min": v["age_min"]} if "age_min" in v else {})
    tables["vote"] = vote | ({"anciennete": {"mois": v["anciennete"]}} if v.get("anciennete") else {})
    permis = (
        set(StatutsInstitution.GESTES) | ({"vendre"} if "ventes" in pieces else set()) | ({"publier"} if formalites else set())
    )
    fonctions = _fonctions(v["fonctions"], permis)
    if formalites:
        signataire = next(k for k, f in fonctions.items() if "convoquer" in f["gestes"])
        tables["formalites"] = {"actes": NOM, "type": "resolution", "signataire": signataire}
    tables["fonctions"] = fonctions
    besoins = {
        "cotisations": ("cotisations",), "dons": ("dons",), "ventes": ("ventes",), "report": ("excedent",),
        "parts": ("capital", "banque"), "partage": ("legale", "statutaire", "dus"),
    }  # fmt: skip
    utiles = [c for p in pieces for c in besoins.get(p, ())]
    entete = {
        "nom": f"Règles de « {_propre(nom)} »", "source": source, "pieces": pieces, "registres": ASSOCIATION, "comptabilite": plan,
        "assemblee": NOM,
        "votes": {"ordinaire": majorite, "renforcee": DEUX_TIERS, "election": "exemple-election-bureau"},
        "comptes": {c: COMPTES[plan][c] for c in (*utiles, "deficit")},
        "cumul": v["cumul"], "assemblee_annuelle": {"mois": 6},
    } | ({"mandat": {"mois": v["mandat"]}} if "mandat" in v else {})  # fmt: skip
    assemblee = {
        "nom": "Assemblée générale", "source": source, "convocation": {"jours": v["convocation"]},
        "quorum": _part(v["quorum"], titres["quorum"]), "quorum_strict": False, "quorum_representes": True,
        "seconde_convocation": v["convocation"], "pouvoirs": v["pouvoirs"],
    }  # fmt: skip
    annexes = {f"assemblees/{NOM}": _ecrire(assemblee)}
    if formalites:
        annexes[f"actes/{NOM}"] = _ecrire(
            {"nom": "Décisions", "source": source, "types": {"resolution": "RES"}, "formalites": formalites}
        )
    for x in dict.fromkeys(entete["votes"].values()):
        annexes[f"votes/{x}"] = (RACINE / "regles" / "votes" / f"{x}.toml").read_text(encoding="utf-8")
    texte = _ecrire(entete, tables)
    try:
        statuts = lire(texte, annexes, registres, comptabilite)[0]
        statuts.regles_assemblee  # noqa: B018  # read now, so that nothing wrong is kept
    except ValueError as err:
        raise Irregularite("Ces réglages ne vont pas ensemble") from err
    return Composee(texte, annexes, statuts)


def lire(texte: str, annexes: dict[str, str], registres, comptabilite):
    lues = {k: Fiche(f"{k}.toml", t) for k, t in annexes.items()}
    return lire_composee(Fiche("institution.toml", texte), lues, registres, comptabilite)


class EtatInstitution:
    def __init__(self):
        super().__init__()
        self.composition: dict | None = None  # the event that made the statutes, when they were composed in the app

    def _institution_composee(self, c, auteur, jour) -> None:
        if x := c["regles"].get("registres"):
            self.regles_registres = lire_regles_registres(Fiche("registres.toml", x))
        if x := c["regles"].get("comptabilite"):
            self.regles_comptables = lire_regles_comptables(Fiche("comptabilite.toml", x))
        self.statuts, self.classe_institution = lire(c["texte"], c["annexes"], self.regles_registres, self.regles_comptables)
        self.composition = c


def _fichier(genre: str, nom: str) -> str:
    dossier = {"registres": "regles/registres", "comptabilite": "modules/comptabilite/regles"}[genre]
    return (RACINE / dossier / f"{nom}.toml").read_text(encoding="utf-8")


class ActionsInstitution:
    def peut_composer(self, qui: str | None) -> bool:
        """Until it is founded, the rules can still change. Statutes picked with the group are not replaced."""
        libre = self.etat.statuts is None or (self.etat.composition is not None and not self.fondee())
        return libre and all(self.peut(qui, x) for x in (ORGANISER, TENIR, "cloturer"))

    def _regles_voulues(self, pieces: list[str]) -> tuple[str, dict[str, str]]:
        """The chart of accounts to use, and the rules of the group to replace. What is already written in is never moved."""
        noms = {k: lire_regles_comptables(Fiche(f"{k}.toml", _fichier("comptabilite", k))).nom for k in COMPTES}
        r, c, neufs = self.etat.regles_registres, self.etat.regles_comptables, {}
        plan = next((k for k, nom in noms.items() if c and c.nom == nom), None)
        if plan is None or ("parts" in pieces and plan != COOPERATIVE):
            if self.etat.tete_comptes:
                raise Irregularite(
                    "Les comptes du groupe sont déjà commencés, et leur plan ne prévoit pas ce choix. "
                    "Choisissez d'autres pièces, ou composez cette institution dans un nouveau groupe"
                )
            plan = COOPERATIVE if "parts" in pieces else ASSOCIATION
            neufs["comptabilite"] = _fichier("comptabilite", plan)
        if r is None or not {"personnes", "organisations"} <= set(r.registres) or "adhere" not in r.liens:
            if self.etat.tete_registres:
                raise Irregularite(
                    "Les registres du groupe sont déjà commencés, et ne disent pas qui adhère à quoi. "
                    "Composez cette institution dans un nouveau groupe"
                )
            neufs["registres"] = _fichier("registres", ASSOCIATION)
        return plan, neufs

    def essayer_institution(self, qui: str, choix: dict, valeurs: dict) -> tuple[Composee, dict[str, str]]:
        """What these answers make, without keeping anything."""
        if not self.peut_composer(qui):
            raise Irregularite("Cette institution existe déjà, ou votre rôle ne permet pas de la composer")
        plan, neufs = self._regles_voulues(pieces_de(choix))
        registres, comptabilite = self.etat.regles_registres, self.etat.regles_comptables
        if "registres" in neufs:
            registres = lire_regles_registres(Fiche("registres.toml", neufs["registres"]))
        if "comptabilite" in neufs:
            comptabilite = lire_regles_comptables(Fiche("comptabilite.toml", neufs["comptabilite"]))
        return composer(self.etat.nom, choix, valeurs, plan, registres, comptabilite, self.m.aujourdhui()), neufs

    def composer_institution(self, qui: str, choix: dict, valeurs: dict) -> None:
        x, neufs = self.essayer_institution(qui, choix, valeurs)
        reponses = {"choix": choix, "valeurs": valeurs}
        self._noter(qui, "institution.composee", texte=x.texte, annexes=x.annexes, regles=neufs, reponses=reponses)
        self._registres = self._comptes = self._association = None  # their rules may have changed
