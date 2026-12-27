"""A group that is an association: members, fees, gifts, general meetings and offices, on the group's own records and books.

`modules/association` does the work. Its journal is kept apart, and the chain of the group holds the fingerprint of its head, as for the
registers and the books. A member there is a record; `relies` says which account of the app, if any, belongs to it. What an account
may do comes from the office its record holds, never from a role in the group.
"""

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

from app.comptes import (
    JOUR,
    JUSTIFICATIF,
    MONTANT,
    MOTIF,
    PROJET,
    annee_de,
    code,
    exercices,
    lignes_budget,
    montant_exact,
    postes_budget,
    tresorerie,
    un_choix,
)  # fmt: skip
from app.registres import TENIR
from app.tenue import Tenue
from modules.association.association import BUDGET, COMPTES, DISCUSSION, ELECTION, RESOLUTION, TARIFS, Association
from modules.association.statuts import GESTES, Statuts
from modules.comptabilite.livre import Comptes, de
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ, erreurs
from modules.registres.registres import ACTIVE, CLOSE, Registres
from modules.reglement import Irregularite

PROPRES = ("inscrire", "encaisser", "convoquer", "declarer")  # the acts that are not of the books
SANS_NOM = "Le journal ne s'efface pas : rien de personnel"
EFFACEE = "Fiche effacée"


class EtatAssociation:
    def __init__(self):
        super().__init__()
        self.statuts: Statuts | None = None  # none for a group that is not an association
        self.tete_association: str | None = None
        self.relies: dict[str, str] = {}  # account to its record

    def _association_ecrite(self, c, auteur, jour) -> None:
        self.tete_association = c["empreinte"]

    def _membre_relie(self, c, auteur, jour) -> None:
        self.relies = {k: v for k, v in self.relies.items() if v != c["membre"]}
        if c["compte"]:
            self.relies[c["compte"]] = c["membre"]


# --- What each form asks and does


@dataclass
class Atelier:
    """What a form works on. `liens` collects the accounts to tie to members once the rest is done."""

    g: object
    a: Association
    jour: date
    qui: str
    liens: list[tuple[str | None, str]] = field(default_factory=list)

    @property
    def s(self) -> Statuts:
        return self.a.statuts

    def dit(self, montant: int) -> str:
        return self.a.comptes.regles.ecrire_montant(montant)

    def noms(self, membres: Iterable[str]) -> dict[str, str]:
        """Names to choose from, each leading to its record. The end of the code tells apart those that are the same."""
        noms = {m: self.g.nom_membre(self.a, m) for m in membres}
        vus = list(noms.values())
        return {n if vus.count(n) == 1 else f"{n} ({m[-4:]})": m for m, n in noms.items()}

    def membres(self) -> dict[str, str]:
        return self.noms(self.a.membres(self.jour))

    def comptes(self) -> dict[str, str]:
        """Accounts that can be tied to a member: not one's own, nor one that is already."""
        libres = {c: n for c, n in self.g.m.noms().items() if c not in self.g.etat.relies and c != self.qui}
        vus = list(libres.values())
        return {n if vus.count(n) == 1 else f"{n} ({c[-4:]})": c for c, n in libres.items()}

    def connues(self, organisations: bool | None = None) -> dict[str, str]:
        """Active records, other than the association itself."""
        r, f = self.a.registres, self.s.fiches
        genres = {False: ["personnes"], True: ["organisations"], None: ["personnes", "organisations"]}[organisations]
        codes = [
            x for g in genres for x in r.fiches(f[g], self.jour) if r.etat(x, self.jour) == ACTIVE and x != self.a.organisation
        ]
        return self.noms(codes)

    def dues(self, intactes: bool = False) -> tuple[str, ...]:
        """Fees left to pay. `intactes`: only those on which nothing was paid."""
        membres = set(self.a.membres(self.jour))
        return tuple(
            f"{x.code} {self.g.nom_membre(self.a, x.membre)}, {self.dit(x.reste())}"
            for x in self.a.appels.values()
            if x.membre in membres and x.reste() > 0 and (not intactes or x.reste() == x.montant)
        )


def tarifs(x: Atelier, organisation: bool | None = None) -> dict[str, str]:
    """Fees as offered to a new member, with their amount of the day, each leading to its code."""
    return {
        f"{t.nom}, {x.dit(x.a.tarif(k, x.jour))}": k
        for k, t in x.s.tarifs.items()
        if organisation is None or t.organisation == organisation
    }


def _fiche(x: Atelier, genre: str) -> tuple[Champ, ...]:
    return tuple(c for c in x.s.regles_registres.registres[x.s.fiches[genre]].champs if c.type != LISTE)


def _remplie(champs: Iterable[Champ], v: dict) -> dict:
    return {c.code: v[c.code] for c in champs if c.code in v}


LIBRE = Champ("a_montant", "Montant, s'il est libre", NOMBRE, minimum=0, obligatoire=False)
HOMONYME = Champ("a_distincte", "C'est une autre personne que celle qui lui ressemble", OUI_NON, obligatoire=False,
                 raison="À remplir seulement si l'app signale une fiche proche")  # fmt: skip


def _compte(x: Atelier) -> tuple[Champ, ...]:
    raison = "La personne verra sa cotisation et ses assemblées, et pourra agir si elle a une fonction"
    return un_choix("a_compte", "Son compte dans l'app", tuple(x.comptes()), obligatoire=False, raison=raison)


def _adhesion(organisation: bool) -> Callable:
    def champs(x: Atelier) -> tuple[Champ, ...]:
        prix, fiche = tuple(tarifs(x, organisation)), _fiche(x, "organisations" if organisation else "personnes")
        return (*fiche, *un_choix("a_tarif", "Cotisation", prix), LIBRE, *_compte(x), HOMONYME) if prix else ()

    return champs


def _adherer(organisation: bool) -> Callable:
    def faire(x: Atelier, v: dict, par: str) -> str:
        fiche = _remplie(_fiche(x, "organisations" if organisation else "personnes"), v)
        membre = x.a.adherer(x.jour, fiche, tarifs(x)[v["a_tarif"]], par, _libre(x, v), v.get("a_distincte", False))
        return _accueillir(x, v, membre)

    return faire


def _libre(x: Atelier, v: dict):
    return montant_exact(x.a.comptes, v["a_montant"]) if "a_montant" in v else None


def _accueillir(x: Atelier, v: dict, membre: str) -> str:
    if v.get("a_compte"):
        x.liens.append((x.comptes()[v["a_compte"]], membre))
    return f"{x.g.nom_membre(x.a, membre)} est membre, et sa cotisation est appelée"


def _anciennes(x: Atelier) -> dict[str, str]:
    membres = set(x.a.membres(x.jour))
    return {n: f for n, f in x.connues().items() if f not in membres}


def _adhesion_connue(x: Atelier) -> tuple[Champ, ...]:
    if not (fiches := tuple(_anciennes(x))):
        return ()
    return (
        *un_choix("fiche", "Fiche du registre", fiches),
        *un_choix("a_tarif", "Cotisation", tuple(tarifs(x))),
        LIBRE,
        *_compte(x),
    )


def _adherer_connue(x: Atelier, v: dict, par: str) -> str:
    membre = x.a.adherer(x.jour, _anciennes(x)[v["fiche"]], tarifs(x)[v["a_tarif"]], par, _libre(x, v))
    return _accueillir(x, v, membre)


def _membre(x: Atelier, titre: str = "Membre") -> tuple[Champ, ...]:
    return un_choix("membre", titre, tuple(x.membres()))


def _relier(x: Atelier, v: dict, par: str) -> str:
    membre = x.membres()[v["membre"]]
    compte = x.comptes()[v["a_compte"]] if v.get("a_compte") else None
    if x.g.etat.relies.get(x.qui) == membre:
        raise Irregularite("Une autre personne du bureau relie votre propre compte")
    if compte is None and membre not in x.g.etat.relies.values():
        raise Irregularite("Choisissez un compte")
    x.liens.append((compte, membre))
    return "Le compte est relié" if compte else "Le compte n'est plus relié à ce membre"


def _encaissement(x: Atelier) -> tuple[Champ, ...]:
    if not (dues := x.dues()):
        return ()
    reste = Champ("montant", "Montant", NOMBRE, minimum=0, obligatoire=False, raison="Laissez vide si tout est payé")
    return *un_choix("appel", "Cotisation", dues), JOUR, reste, *tresorerie(x.a.comptes), JUSTIFICATIF


def _encaisser(x: Atelier, v: dict, par: str) -> None:
    montant = montant_exact(x.a.comptes, v["montant"]) if "montant" in v else None
    x.a.encaisser(v["jour"], code(v["appel"]), code(v["par"]), v["piece"], par, montant, inscrit_le=x.jour)


def _don(x: Atelier) -> tuple[Champ, ...]:
    qui = un_choix("donateur", "De qui", tuple(x.connues()), obligatoire=False, raison="Sans nom, aucun reçu ne sera possible")
    return JOUR, MONTANT, *qui, *tresorerie(x.a.comptes), JUSTIFICATIF, PROJET


def _donner(x: Atelier, v: dict, par: str) -> None:
    donateur = x.connues()[v["donateur"]] if v.get("donateur") else None
    montant = montant_exact(x.a.comptes, v["montant"])
    x.a.donner(v["jour"], montant, code(v["par"]), v["piece"], par, donateur, v.get("projet"), inscrit_le=x.jour)


def _rejet(x: Atelier) -> tuple[Champ, ...]:
    recus = tuple(
        f"{d.piece} {x.g.nom_membre(x.a, d.donateur) if d.donateur else 'Don anonyme'}, {x.dit(d.montant)} le {d.jour:%d/%m/%Y}"
        for d in reversed(x.a.dons)
        if not next(e for e in x.a.comptes.exercices.values() if e.debut <= d.jour <= e.fin).clos
    )
    return (*un_choix("recu", "Versement", recus), JOUR, MOTIF) if recus else ()


def _levee(annuler: bool) -> Callable:
    def champs(x: Atelier) -> tuple[Champ, ...]:
        if not (dues := x.dues(intactes=True)):
            return ()
        motif = Champ("motif", "Pourquoi", raison=SANS_NOM)
        autre = un_choix("a_tarif", "La rappeler à un autre tarif", tuple(tarifs(x)), obligatoire=False) if annuler else ()
        return *un_choix("appel", "Cotisation", dues), motif, *autre

    return champs


def _annuler(x: Atelier, v: dict, par: str) -> None:
    x.a.annuler_appel(x.jour, code(v["appel"]), v["motif"], par, tarifs(x)[v["a_tarif"]] if v.get("a_tarif") else None)


def _renouvellement(x: Atelier) -> tuple[Champ, ...]:
    ligne = (*_membre(x), *un_choix("a_tarif", "Cotisation", tuple(tarifs(x))))
    return (
        Champ("horizon", "Appeler celles qui finissent d'ici, en jours", NOMBRE, minimum=0),
        Champ(
            "tarifs", "Changer de tarif", LISTE, champs=ligne, obligatoire=False, raison="Pour qui a changé d'âge ou de situation"
        ),
    )


def _renouveler(x: Atelier, v: dict, par: str) -> str:
    membres, avant = x.membres(), len(x.a.appels)
    autres = {membres[y["membre"]]: tarifs(x)[y["a_tarif"]] for y in v.get("tarifs", ())}
    ecartes = x.a.renouveler(x.jour, par, int(v["horizon"]), autres)
    n = len(x.a.appels) - avant
    if not n and not ecartes:
        raise Irregularite("Aucune cotisation n'est à appeler d'ici là")
    aparte = " ; ".join(f"{x.g.nom_membre(x.a, m)} : {pourquoi}" for m, pourquoi in ecartes.items())
    return f"Cotisations appelées : {n}" + (f". Laissées de côté : {aparte}" if ecartes else "")


def _depart(x: Atelier) -> tuple[Champ, ...]:
    return *_membre(x), Champ("motif", "Pourquoi", raison="Effacé avec la fiche")


def _parties(x: Atelier) -> dict[str, str]:
    r, f = x.a.registres, x.s.fiches
    codes = [c for g in ("personnes", "organisations") for c in r._connues(f[g]) if r.etat(c, x.jour) == CLOSE]
    return x.noms(codes)


def _effacement(x: Atelier) -> tuple[Champ, ...]:
    if not (fiches := tuple(_parties(x))):
        return ()
    demande = Champ(
        "demande", "La personne le demande", OUI_NON, raison="Sinon, il faut attendre la fin du délai de conservation"
    )
    return *un_choix("fiche", "Fiche d'un ancien membre", fiches), demande


def _effacer(x: Atelier, v: dict, par: str) -> str:
    fiche = _parties(x)[v["fiche"]]
    x.a.effacer(x.jour, fiche, par, v["demande"])
    if x.g.copies:
        x.g.copies.oublier(fiche)
    return "La fiche est effacée. Ses versements restent au livre, sans nom"


def _recu(x: Atelier) -> tuple[Champ, ...]:
    donateurs = tuple(x.noms(dict.fromkeys(d.donateur for d in x.a.dons if d.donateur)))
    if not x.s.recus.habilitee or not donateurs:
        return ()
    return *un_choix("donateur", "Pour", donateurs), Champ("annee", "Année des dons", NOMBRE, minimum=1901)


def _etablir(x: Atelier, v: dict, par: str) -> str:
    donateur = x.noms(dict.fromkeys(d.donateur for d in x.a.dons if d.donateur))[v["donateur"]]
    recu = x.a.etablir_recu(x.jour, donateur, int(v["annee"]), par)
    return f"Reçu {recu['numero']} : {x.dit(recu['montant'])}. Il reste à remplir et signer le formulaire officiel"


def _declaration(x: Atelier) -> tuple[Champ, ...]:
    return (Champ("reference", "Référence du récépissé"),) if x.a.a_declarer else ()


# --- The agenda of a general meeting


def _sans_quorum(x: Atelier) -> tuple[str, ...]:
    """Meetings that could not decide for want of members."""
    return tuple(
        f"{r.seance:%d/%m/%Y}"
        for r in x.a.reunions.values()
        if r.pv and r.apres is None and not any(p["votes"] for p in r.pv["points"]) and any(p["regle"] for p in r.pv["points"])
    )


def majorites(x: Atelier) -> dict[str, str]:
    regles = x.s.regles_votes
    noms = {"ordinaire": "Ordinaire"}
    return {f"{noms.get(k, k.capitalize())} : {r.nom}": k for k, r in regles.items() if k != "election"}


def _ordre_du_jour(x: Atelier) -> tuple[Champ, ...]:
    c, a = x.a.comptes, x.a
    ouverts = exercices(c, lambda an, e: not e.clos)
    futurs = tuple(
        str(an)
        for an in range(min(c.exercices), max(c.exercices) + 3)
        if an not in c.exercices or not (c.exercices[an].vote or c.exercices[an].clos)
    )
    candidats = tuple(x.noms(m for m in a.membres(x.jour) if a._genre(m) == x.s.fiches["personnes"]))
    ligne_tarif = (*un_choix("a_tarif", "Cotisation", tuple(tarifs(x))), Champ("montant", "Nouveau montant", NOMBRE, minimum=0))
    fonctions = tuple(f.nom for f in x.s.fonctions.values())
    return (
        Champ("seance", "Jour de l'assemblée", DATE),
        *un_choix("apres", "À la suite de celle-ci, sans quorum", _sans_quorum(x), obligatoire=False),
        Champ("discussions", "Points à discuter, sans vote", LISTE, champs=(Champ("objet", "Objet"),), obligatoire=False),
        *un_choix("comptes", "Approuver les comptes de", ouverts, obligatoire=False),
        *un_choix("budget", "Voter le budget de", futurs, obligatoire=False, raison="Remplissez alors ses recettes et ses dépenses"),
        *(Champ(y.code, y.nom, LISTE, champs=y.champs, obligatoire=False) for y in postes_budget(c)),
        Champ("depuis", "Nouvelles cotisations à partir du", DATE, obligatoire=False),
        Champ("tarifs", "Nouvelles cotisations", LISTE, champs=ligne_tarif, obligatoire=False),
        Champ("resolutions", "Résolutions", LISTE, obligatoire=False, champs=(
            Champ("objet", "Objet"), Champ("texte", "Texte mis aux voix"), *un_choix("vote", "Majorité", tuple(majorites(x))))),
        Champ("elections", "Élections", LISTE, obligatoire=False, raison="Une ligne par candidature",
              champs=(*un_choix("fonction", "Fonction", fonctions), *un_choix("candidat", "Candidate ou candidat", candidats))),
    )  # fmt: skip


def _points(x: Atelier, v: dict) -> list[dict]:
    c, points = x.a.comptes, []

    def ajouter(genre: str, objet: str, **plus) -> None:
        points.append({"code": f"p{len(points) + 1}", "genre": genre, "objet": objet, **plus})

    for y in v.get("discussions", ()):
        ajouter(DISCUSSION, y["objet"])
    if v.get("comptes"):
        ajouter(COMPTES, f"Comptes {v['comptes']}", annee=annee_de(c, v["comptes"]))
    lignes = [[s, compte, str(m)] for s, compte, m in lignes_budget(c, v)]
    if bool(lignes) != bool(v.get("budget")):
        raise Irregularite("Un budget à voter dit son année, ses recettes et ses dépenses")
    if lignes:
        ajouter(BUDGET, f"Budget {v['budget']}", annee=int(v["budget"]), lignes=lignes)
    if bool(v.get("tarifs")) != bool(v.get("depuis")):
        raise Irregularite("De nouvelles cotisations disent leur montant, et à partir de quand")
    if v.get("tarifs"):
        montants = {tarifs(x)[y["a_tarif"]]: str(montant_exact(c, y["montant"])) for y in v["tarifs"]}
        ajouter(TARIFS, f"Cotisations à partir du {v['depuis']:%d/%m/%Y}", montants=montants, depuis=v["depuis"].isoformat())
    for y in v.get("resolutions", ()):
        ajouter(RESOLUTION, y["objet"], texte=y["texte"], vote=majorites(x)[y["vote"]])
    par_fonction: dict[str, list[str]] = {}
    fonctions, membres = {f.nom: k for k, f in x.s.fonctions.items()}, x.membres()
    for y in v.get("elections", ()):
        siens = par_fonction.setdefault(fonctions[y["fonction"]], [])
        if (m := membres[y["candidat"]]) not in siens:
            siens.append(m)
    for f, candidats in par_fonction.items():
        ajouter(ELECTION, f"Élection : {x.s.fonctions[f].nom}", fonction=f, candidats=candidats)
    if not points:
        raise Irregularite("Une assemblée a au moins un point à son ordre du jour")
    return points


def _convoquer(x: Atelier, v: dict, par: str) -> str:
    apres = next((r.seance for r in x.a.reunions.values() if f"{r.seance:%d/%m/%Y}" == v.get("apres")), None)
    x.a.convoquer(x.jour, v["seance"], _points(x, v), par, apres)
    return "L'assemblée est convoquée dans l'app. Il reste à prévenir les membres qui n'y ont pas de compte"


# --- The start


def _fondation(x: Atelier) -> tuple[Champ, ...]:
    ligne = (*un_choix("b_fonction", "Fonction", tuple(f.nom for f in x.s.fonctions.values())), *_fiche(x, "personnes"),
             *un_choix("a_tarif", "Cotisation", tuple(tarifs(x, False))),
             *un_choix("a_compte", "Son compte dans l'app", tuple(_tous_les_comptes(x)), obligatoire=False))  # fmt: skip
    annee = (
        Champ("a_debut", "Premier jour de l'exercice comptable", DATE),
        Champ("a_fin", "Dernier jour de l'exercice comptable", DATE),
    )
    return (
        *_fiche(x, "organisations"),
        *(() if x.a.comptes.exercices else annee),
        Champ("bureau", "Premier bureau", LISTE, champs=ligne, raison="Une ligne par personne"),
    )


def _tous_les_comptes(x: Atelier) -> dict[str, str]:
    return Atelier(x.g, x.a, x.jour, "").comptes()  # whoever starts it is often one of the first officers


def _fonder(x: Atelier, v: dict, par: str) -> str:
    fonctions, comptes = {f.nom: k for k, f in x.s.fonctions.items()}, _tous_les_comptes(x)
    bureau, siens = {}, {}
    for y in v["bureau"]:
        f = fonctions[y["b_fonction"]]
        bureau.setdefault(f, []).append((_remplie(_fiche(x, "personnes"), y), tarifs(x)[y["a_tarif"]]))
        siens.setdefault(f, []).append(comptes.get(y.get("a_compte")))
    fiche, r = _remplie(_fiche(x, "organisations"), v), x.a.registres
    # Its record may be in the registers already.
    deja = [f for f in r.ressemblantes(x.s.fiches["organisations"], fiche) if r.etat(f, x.jour) == ACTIVE]
    codes = x.a.fonder(x.jour, deja[0] if deja else fiche, bureau, v.get("a_debut"), v.get("a_fin"))
    x.liens += [(c, m) for f in codes for c, m in zip(siens[f], codes[f], strict=True) if c]
    return "L'association est créée"


def _au_depart(x: Atelier) -> dict:
    jour = x.jour
    fonctions = [{"b_fonction": f.nom} for f in x.s.fonctions.values() for _ in range(max(1, f.minimum))]
    return {
        "nom": x.g.etat.nom,
        "a_debut": jour.replace(month=1, day=1),
        "a_fin": jour.replace(month=12, day=31),
        "bureau": fonctions,
    }


def _simple(action: str, *noms: str) -> Callable:
    """An act of the association that takes what was answered as it is."""
    return lambda x, v, par: getattr(x.a, action)(x.jour, *(code(v[n]) if n == "appel" else v[n] for n in noms), par)


def _aujourdhui(x: Atelier) -> dict:
    return {"jour": x.jour}


def _vide(x: Atelier) -> dict:
    return {}


@dataclass(frozen=True)
class Geste:
    """One thing to do in the association. `champs` is empty when there is nothing to do it on."""

    titre: str
    droit: str | None  # one of PROPRES, given by an office. None for the start, when there is no office yet
    champs: Callable[[Atelier], tuple[Champ, ...]]
    faire: Callable  # returns what to say, if anything
    aide: str = ""
    courante: bool = False
    depart: Callable[[Atelier], dict] = _vide  # what is filled in at first


FONDATION = "fondation"
ACTES = {
    FONDATION: Geste("Créer l'association", None, _fondation, _fonder, "Sa fiche, son premier bureau, et la première année de ses comptes.", depart=_au_depart),
    "adhesion": Geste("Nouveau membre", "inscrire", _adhesion(False), _adherer(False), courante=True),
    "encaissement": Geste("Encaisser une cotisation", "encaisser", _encaissement, _encaisser, courante=True, depart=_aujourdhui),
    "don": Geste("Inscrire un don", "encaisser", _don, _donner, courante=True, depart=_aujourdhui),
    "assemblee": Geste("Convoquer une assemblée générale", "convoquer", _ordre_du_jour, _convoquer, "Laissez vide ce qui n'est pas à l'ordre du jour. Chaque décision est essayée avant : rien d'impossible n'est mis aux voix.", True),
    "organisation": Geste("Nouvelle organisation membre", "inscrire", _adhesion(True), _adherer(True)),
    "adhesion-connue": Geste("Faire adhérer une fiche du registre", "inscrire", _adhesion_connue, _adherer_connue),
    "lien": Geste("Relier un membre à son compte", "inscrire", lambda x: (*_membre(x), *_compte(x)), _relier, "Sans compte choisi, le lien actuel est défait."),
    "depart": Geste("Départ d'un membre", "inscrire", _depart, lambda x, v, par: x.a.quitter(x.jour, x.membres()[v["membre"]], v["motif"], par), "Ses fonctions prennent fin, et le délai avant l'effacement de sa fiche commence. Avant une exclusion, faites ce que demandent les statuts."),
    "effacement": Geste("Effacer un ancien membre", "inscrire", _effacement, _effacer),
    "renouvellement": Geste("Appeler les cotisations suivantes", "encaisser", _renouvellement, _renouveler, "Pour chaque membre dont la période finit bientôt.", depart=lambda x: {"horizon": 45}),
    "dispense": Geste("Dispenser d'une cotisation", "encaisser", _levee(False), _simple("dispenser", "appel", "motif"), "La période comptera comme payée."),
    "erreur": Geste("Annuler une cotisation appelée par erreur", "encaisser", _levee(True), _annuler),
    "rejet": Geste("Versement refusé par la banque", "encaisser", _rejet, lambda x, v, par: x.a.rejeter(v["jour"], code(v["recu"]), v["motif"], par, inscrit_le=x.jour), "La cotisation redevient due.", depart=_aujourdhui),
    "recu": Geste("Établir un reçu fiscal", "encaisser", _recu, _etablir, "Pour les dons d'une année finie. L'association répond de son droit à en établir."),
    "declaration": Geste("Noter une déclaration faite", "declarer", _declaration, _simple("declarer", "reference"), "Le changement de dirigeants a été déclaré à la préfecture."),
}  # fmt: skip


class ActionsAssociation:
    _association: Association | None = None
    _lue: tuple = ()

    # --- Reading

    def _tetes(self) -> tuple:
        return self.etat.tete_registres, self.etat.tete_comptes, self.etat.tete_association

    def _charger_association(self) -> Association:
        """The records are the group's own object; the books are read apart, since rights are not asked the same way there."""
        if self.etat.statuts is None:
            raise Irregularite("Ce groupe n'a pas été créé comme une association")
        if self._association is None or self._lue != self._tetes():
            if fautes := self.controler_association():
                raise Irregularite(fautes[0])
            a = Association(self.etat.statuts, self.etat.institution)
            a.registres = self._charger_registres()
            a.comptes = Comptes(self.etat.regles_comptables, self.etat.institution, a.peut)
            a.comptes.entrees = self.m.ecritures_comptables()
            for e in a.comptes.entrees:
                a.comptes._appliquer(e)
            a.vie = self.m.vie_association()
            for e in a.vie:
                a._appliquer(e)
            self._association, self._lue = a, self._tetes()
        return self._association

    def controler_association(self) -> list[str]:
        if self.etat.statuts is None:
            return []
        a = Association(self.etat.statuts, self.etat.institution)
        a.registres, a.comptes = self._relire_registres(), self._relire_comptes()
        a.vie = self.m.vie_association()
        if not a.vie:
            return ["Le journal de l'association manque"] if self.etat.tete_association else []
        fautes = a.verifier(self.etat.tete_association)
        return [f"L'association a été modifiée hors de l'app. {x}" for x in fautes]

    def association(self, qui: str) -> Association:
        """To read. What each page shows of it depends on who asks."""
        self._exiger(qui, "lire")
        return self._charger_association()

    def fondee(self) -> bool:
        return self.etat.tete_association is not None

    def _membres_actuels(self, r: Registres) -> set[str]:
        """Read from the registers alone, to see what an action on them would change."""
        if not self.fondee():
            return set()
        a, lien = self._charger_association(), self.etat.statuts.fiches["lien"]
        return {x.de for x in r.liens(a.organisation, self.m.aujourdhui(), lien)}

    def membre_de(self, qui: str) -> str | None:
        """The record of this account, while it is a member."""
        membre = self.etat.relies.get(qui)
        a = self._charger_association() if membre else None
        return membre if a and a._adhesion(membre, self.m.aujourdhui()) else None

    def peut_association(self, qui: str, geste: str) -> bool:
        membre = self.membre_de(qui) if self.peut(qui, "lire") else None
        return membre is not None and self._charger_association().peut(membre, geste, self.m.aujourdhui())

    def tient_l_association(self, qui: str) -> bool:
        """Whether this person sees the list of members and what each one paid."""
        return any(self.peut_association(qui, x) for x in PROPRES)

    def nom_membre(self, a: Association, membre: str) -> str:
        try:
            return self.nom_fiche(a.registres, membre)
        except Irregularite:
            return EFFACEE

    def en_noms(self, a: Association, texte: str) -> str:
        """Names in place of the codes that the engine writes."""
        genres = "|".join(re.escape(x) for x in a.registres.regles.registres)
        return re.sub(rf"\b(?:{genres})-[0-9a-f]{{12}}\b", lambda m: self.nom_membre(a, m[0]), texte)

    def fiche_membre(self, qui: str, membre: str) -> Association:
        """Everything about one member, for the officers. It leaves a line in the access log."""
        a = self.association(qui)
        if not self.tient_l_association(qui) or a._adhesion(membre, self.m.aujourdhui()) is None:
            raise Irregularite("Membre introuvable")
        self.m.tracer(f"fiche {membre} ouverte", self._par or qui)
        return a

    def mon_adhesion(self, compte: str) -> dict | None:
        """What the association keeps about the member this account belongs to, for them to take away."""
        if (membre := self.etat.relies.get(compte)) is None:
            return None
        a = self._charger_association()
        try:
            fiche = a.registres.historique(membre)
        except Irregularite:  # erased since
            fiche = []
        return {
            "identifiant": membre,
            "fiche": [{"depuis": depuis, **valeurs} for depuis, valeurs in fiche],
            "ecritures": [e for e in a.vie if f'"{membre}"' in json.dumps(e["contenu"])],
        }

    # --- Doing

    def atelier(self, qui: str) -> Atelier:
        return Atelier(self, self.association(qui), self.m.aujourdhui(), qui)

    def _permis(self, qui: str, geste: Geste) -> bool:
        if geste.droit is None:
            return not self.fondee() and self.peut(qui, TENIR) and self.peut(qui, "cloturer")
        return self.fondee() and self.peut_association(qui, geste.droit)

    def actes_possibles(self, qui: str) -> dict[str, Geste]:
        x = self.atelier(qui)
        return {k: f for k, f in ACTES.items() if self._permis(qui, f) and f.champs(x)}

    def agir(self, qui: str, acte: str, valeurs: dict) -> str | None:
        """Do one thing in the association, and keep it. All of it is kept, or none. Returns what to say about it."""
        f, x = ACTES[acte], self.atelier(qui)
        if not self._permis(qui, f):
            raise Irregularite(
                f"Votre fonction ne permet pas {de(GESTES[f.droit])}"
                if f.droit
                else "L'association existe déjà, ou votre rôle ne permet pas de la créer"
            )
        if not (champs := f.champs(x)):
            raise Irregularite("Il n'y a rien à faire ici pour l'instant")
        valeurs = {k: v for k, v in valeurs.items() if v not in (None, "", [])}
        if fautes := erreurs(champs, valeurs):
            raise Irregularite(". ".join(fautes))
        return self._garder(x, lambda par: f.faire(x, valeurs, par))

    def _garder(self, x: Atelier, action: Callable[[str], str | None], **dit) -> str | None:
        """`dit` goes to the chain with the fingerprint: only what every member may know."""
        a, qui = x.a, x.qui
        rangs = len(a.registres.journal), len(a.comptes.entrees), len(a.vie)
        connus = set(a.registres.contenus)
        try:
            with self.m.ecriture():
                suite = action(self.membre_de(qui) or "")
                r, c = a.registres, a.comptes
                if len(r.journal) > rangs[0]:
                    self.m.garder_registres(r.journal[rangs[0] :], r.contenus, connus - set(r.contenus))
                    self._noter(qui, "registre.ecrit", rang=len(r.journal), empreinte=r.tete)
                if len(c.entrees) > rangs[1]:
                    self.m.garder_comptes(c.entrees[rangs[1] :])
                    self._noter(qui, "comptes.ecrits", rang=len(c.entrees), empreinte=c.tete)
                if len(a.vie) > rangs[2]:
                    self.m.garder_vie(a.vie[rangs[2] :])
                    convoquee = next((e["contenu"]["seance"] for e in a.vie[rangs[2] :] if e["genre"] == "convocation"), None)
                    dit |= {"convoquee": convoquee} if convoquee else {}
                    self._noter(qui, "association.ecrite", rang=len(a.vie), empreinte=a.tete, **dit)
                for compte, membre in x.liens:
                    self._noter(qui, "membre.relie", compte=compte, membre=membre)
        except BaseException as err:
            message = self.en_noms(a, str(err)) if isinstance(err, Irregularite) else ""
            if isinstance(err, ValueError) and not isinstance(err, Irregularite):
                message = "Les règles de cette association ne permettent pas cette opération"
            self._association = None
            if message:
                raise Irregularite(message) from err
            raise
        finally:
            self._registres = self._comptes = None  # both may have changed: read them again
        self._lue = self._tetes()
        return suite

    # --- The general meeting

    def tenue(self, qui: str, assemblee: str, formulaire) -> Tenue:
        """A meeting as it is being written down, from what the form holds so far."""
        x = self.atelier(qui)
        if not self.peut_association(qui, "convoquer"):
            raise Irregularite("Votre fonction ne permet pas d'enregistrer une assemblée")
        r = x.a._reunion(assemblee)
        if x.jour < r.seance:
            raise Irregularite(f"Cette assemblée se tient le {r.seance:%d/%m/%Y}")
        return Tenue(x.a, r, formulaire, x.noms(x.a.electeurs(r.seance)))

    def conclure_assemblee(self, qui: str, t: Tenue) -> list[str]:
        x, faits = self.atelier(qui), []
        pv = t.lever()
        self._garder(x, lambda par: faits.extend(x.a.conclure(x.jour, t.r.code, pv, par)), tenue=t.r.seance.isoformat())
        return faits
