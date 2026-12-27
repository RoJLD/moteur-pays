"""A group that is an association, or an institution composed in the app: members, money, general meetings and offices, on the group's
own records and books.

`modules/institution` does the work, and each form shows only if the statutes have the piece it needs. Its journal is kept apart, and the chain of the group holds the fingerprint of its head, as for the
registers and the books. A member there is a record; `relies` says which account of the app, if any, belongs to it. What an account
may do comes from the office its record holds, never from a role in the group.
"""

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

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
from app.gestes import Geste, verifier_saisie
from app.registres import TENIR
from app.tenue import Tenue
from modules.comptabilite.livre import Comptes, de
from modules.deliberation.actes import FORMALITE, PUBLICATION
from modules.institution.fabrique import PIECES
from modules.institution.institution import BUDGET, COMPTES, DISCUSSION, ELECTION, RESOLUTION, Institution
from modules.institution.pieces.cotisations import TARIFS
from modules.institution.statuts import StatutsInstitution
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.registres.registres import ACTIVE, CLOSE, Registres
from modules.reglement import Delai, Irregularite

PROPRES = ("inscrire", "encaisser", "convoquer", "declarer", "vendre", "publier")  # the acts that are not of the books
SANS_NOM = "Le journal ne s'efface pas : rien de personnel"
EFFACEE = "Fiche effacée"
ACTES_TENUS = "association.actes"  # the journal of the decisions, when they wait to be published


class EtatAssociation:
    def __init__(self):
        super().__init__()
        self.statuts: StatutsInstitution | None = None  # none for a group that is neither
        self.classe_institution: type[Institution] | None = None
        self.tete_association: str | None = None
        self.relies: dict[str, str] = {}  # account to its record

    def _association_ecrite(self, c, auteur, jour) -> None:
        self.tete_association = c["empreinte"]

    def _membre_relie(self, c, auteur, jour) -> None:
        self.relies = {k: v for k, v in self.relies.items() if v != c["membre"]}
        if c["compte"]:
            self.relies[c["compte"]] = c["membre"]


def a_piece(a: Institution, piece: str) -> bool:
    """Whether the institution has this piece of the factory."""
    return isinstance(a, PIECES[piece][1])


# --- What each form asks and does


@dataclass
class Atelier:
    """What a form works on. `liens` collects the accounts to tie to members once the rest is done."""

    g: object
    a: Institution
    jour: date
    qui: str
    liens: list[tuple[str | None, str]] = field(default_factory=list)

    @property
    def s(self) -> StatutsInstitution:
        return self.a.statuts

    def a_piece(self, piece: str) -> bool:
        return a_piece(self.a, piece)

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
        if not self.a_piece("cotisations"):
            return ()
        membres = set(self.a.membres(self.jour))
        return tuple(
            f"{x.code} {self.g.nom_membre(self.a, x.membre)}, {self.dit(x.reste())}"
            for x in self.a.appels.values()
            if x.membre in membres and x.reste() > 0 and (not intactes or x.reste() == x.montant)
        )


def tarifs(x: Atelier, organisation: bool | None = None) -> dict[str, str]:
    """Fees as offered to a new member, with their amount of the day, each leading to its code."""
    if not x.a_piece("cotisations"):
        return {}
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


def _entree(x: Atelier, organisation: bool | None = None, libre: bool = True) -> tuple[Champ, ...] | None:
    """What a new member brings: a fee, shares, both, or nothing. None when no fee fits them."""
    champs: tuple[Champ, ...] = ()
    if x.a_piece("cotisations"):
        if not (prix := tuple(tarifs(x, organisation))):
            return None
        champs = (*un_choix("a_tarif", "Cotisation", prix), *((LIBRE,) if libre else ()))
    if x.a_piece("parts"):
        p, r = x.s.parts, x.a.comptes.regles
        minimum = p.minimum_organisation if organisation else p.minimum
        champs += (Champ("a_parts", "Nombre de parts achetées", NOMBRE, minimum=minimum,
                         raison=f"{r.ecrire_montant(x.s.valeur)} l'une, payées aujourd'hui à la banque"),)  # fmt: skip
    return champs


def _apport(x: Atelier, v: dict) -> dict:
    """The same, as the institution reads it."""
    apport = {}
    if "a_tarif" in v:
        apport = {"tarif": tarifs(x)[v["a_tarif"]], "montant": _libre(x, v)}
    return apport | ({"parts": v["a_parts"]} if "a_parts" in v else {})


def _adhesion(organisation: bool) -> Callable:
    def champs(x: Atelier) -> tuple[Champ, ...]:
        if (entree := _entree(x, organisation)) is None:
            return ()
        return *_fiche(x, "organisations" if organisation else "personnes"), *entree, *_compte(x), HOMONYME

    return champs


def _adherer(organisation: bool) -> Callable:
    def faire(x: Atelier, v: dict, par: str) -> str:
        fiche = _remplie(_fiche(x, "organisations" if organisation else "personnes"), v)
        membre = x.a.adherer(x.jour, fiche, _apport(x, v), par, organisation, v.get("a_distincte", False))
        return _accueillir(x, v, membre)

    return faire


def _libre(x: Atelier, v: dict):
    return montant_exact(x.a.comptes, v["a_montant"]) if "a_montant" in v else None


def _accueillir(x: Atelier, v: dict, membre: str) -> str:
    if v.get("a_compte"):
        x.liens.append((x.comptes()[v["a_compte"]], membre))
    nom, suite = x.g.nom_membre(x.a, membre), []
    if x.a_piece("cotisations"):
        suite.append("sa cotisation est appelée")
    if x.a_piece("parts"):
        suite.append("ses parts sont inscrites")
    return f"{nom} est membre" + "".join(f", et {y}" for y in suite)


def _anciennes(x: Atelier) -> dict[str, str]:
    membres = set(x.a.membres(x.jour))
    return {n: f for n, f in x.connues().items() if f not in membres}


def _adhesion_connue(x: Atelier) -> tuple[Champ, ...]:
    if not (fiches := tuple(_anciennes(x))):
        return ()
    return (
        *un_choix("fiche", "Fiche du registre", fiches),
        *(_entree(x) or ()),
        *_compte(x),
    )


def _adherer_connue(x: Atelier, v: dict, par: str) -> str:
    membre = x.a.adherer(x.jour, _anciennes(x)[v["fiche"]], _apport(x, v), par)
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
    if not x.a_piece("dons"):
        return ()
    qui = un_choix("donateur", "De qui", tuple(x.connues()), obligatoire=False, raison="Sans nom, aucun reçu ne sera possible")
    return JOUR, MONTANT, *qui, *tresorerie(x.a.comptes), JUSTIFICATIF, PROJET


def _donner(x: Atelier, v: dict, par: str) -> None:
    donateur = x.connues()[v["donateur"]] if v.get("donateur") else None
    montant = montant_exact(x.a.comptes, v["montant"])
    x.a.donner(v["jour"], montant, code(v["par"]), v["piece"], par, donateur, v.get("projet"), inscrit_le=x.jour)


def _rejet(x: Atelier) -> tuple[Champ, ...]:
    recus = tuple(
        f"{d.piece} {x.g.nom_membre(x.a, d.donateur) if d.donateur else 'Don anonyme'}, {x.dit(d.montant)} le {d.jour:%d/%m/%Y}"
        for d in reversed(getattr(x.a, "dons", ()))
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
    if not x.a_piece("cotisations"):
        return ()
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
    if not x.a_piece("dons") or not x.s.recus.habilitee:
        return ()
    donateurs = tuple(x.noms(dict.fromkeys(d.donateur for d in x.a.dons if d.donateur)))
    if not donateurs:
        return ()
    return *un_choix("donateur", "Pour", donateurs), Champ("annee", "Année des dons", NOMBRE, minimum=1901)


def _etablir(x: Atelier, v: dict, par: str) -> str:
    donateur = x.noms(dict.fromkeys(d.donateur for d in x.a.dons if d.donateur))[v["donateur"]]
    recu = x.a.etablir_recu(x.jour, donateur, int(v["annee"]), par)
    return f"Reçu {recu['numero']} : {x.dit(recu['montant'])}. Il reste à remplir et signer le formulaire officiel"


def _declaration(x: Atelier) -> tuple[Champ, ...]:
    return (Champ("reference", "Référence du récépissé"),) if x.a.a_declarer and x.s.declaration_dirigeants else ()


def _annee_suivante(x: Atelier) -> tuple[Champ, ...]:
    """Asked for once the last year of accounts is about to end: without the next one, no money can come in."""
    fin = max((e.fin for e in x.a.comptes.exercices.values()), default=None)
    if fin is None or (fin - x.jour).days > 60:
        return ()
    return (
        Champ("fin", "Dernier jour de la nouvelle année de comptes", DATE, raison=f"Elle commence le {_lendemain(fin):%d/%m/%Y}"),
    )


def _lendemain(jour: date) -> date:
    return jour + timedelta(days=1)


def _ouvrir_annee(x: Atelier, v: dict, par: str) -> str:
    debut = _lendemain(max(e.fin for e in x.a.comptes.exercices.values()))
    x.a.comptes.ouvrir(debut, v["fin"], par, inscrit_le=x.jour)
    return "L'année de comptes est ouverte"


def _un_an(x: Atelier) -> dict:
    return {"fin": Delai(mois=12).fin(_lendemain(max(e.fin for e in x.a.comptes.exercices.values()))) - timedelta(days=1)}


# --- Shares, sales, and decisions that wait


def _entier(n: float, quoi: str) -> int:
    if n != int(n):
        raise Irregularite(f"{quoi} : un nombre entier est attendu")
    return int(n)


def _souscription(x: Atelier) -> tuple[Champ, ...]:
    return (*_membre(x), Champ("parts", "Nombre de parts", NOMBRE, minimum=1)) if x.a_piece("parts") else ()


def _remboursement(x: Atelier) -> tuple[Champ, ...]:
    if not x.a_piece("parts") or not x.a.a_rembourser:
        return ()
    return *un_choix("membre", "À qui", tuple(x.noms(x.a.a_rembourser))), JUSTIFICATIF


def _rembourser(x: Atelier, v: dict, par: str) -> str:
    return f"Versé : {x.dit(x.a.rembourser(x.jour, x.noms(x.a.a_rembourser)[v['membre']], v['piece'], par))}"


def _vente(x: Atelier) -> tuple[Champ, ...]:
    if not x.a_piece("ventes"):
        return ()
    raison = "Laissez vide pour une vente à quelqu'un qui n'est pas membre"
    qui = un_choix("acheteur", "À quel membre", tuple(x.membres()), obligatoire=False, raison=raison)
    return MONTANT, *qui, *tresorerie(x.a.comptes), JUSTIFICATIF


def _vendre(x: Atelier, v: dict, par: str) -> None:
    membre = x.membres()[v["acheteur"]] if v.get("acheteur") else None
    x.a.vendre(x.jour, montant_exact(x.a.comptes, v["montant"]), code(v["par"]), v["piece"], par, membre)


def _annulation_vente(x: Atelier) -> tuple[Champ, ...]:
    if not x.a_piece("ventes"):
        return ()
    clos = [e for e in x.a.comptes.exercices.values() if e.clos]
    ventes = tuple(
        f"{y.piece} {x.dit(y.montant)} le {y.jour:%d/%m/%Y}, {x.g.nom_membre(x.a, y.membre) if y.membre else 'non-membre'}"
        for y in reversed(x.a.ventes)
        if not any(e.debut <= y.jour <= e.fin for e in clos)
    )
    return (*un_choix("vente", "Vente", ventes), MOTIF) if ventes else ()


def _versement(x: Atelier) -> tuple[Champ, ...]:
    if not x.a_piece("partage") or not x.a.a_verser:
        return ()
    return *un_choix("membre", "À qui", tuple(x.noms(x.a.a_verser))), JUSTIFICATIF


def _verser(x: Atelier, v: dict, par: str) -> str:
    return f"Versé : {x.dit(x.a.verser(x.jour, x.noms(x.a.a_verser)[v['membre']], v['piece'], par))}"


def _formalites(x: Atelier) -> dict[str, tuple[str, str]]:
    """What is left to do for each decision: words to choose from, each leading to (number, formality)."""
    if not x.a_piece("formalites"):
        return {}
    r, annules = x.a.actes, x.a.actes._annulations()
    return {
        f"{n} {a['objet']} : {f}": (n, f)
        for n, a in r.actes().items()
        if n not in annules
        for f in r.regles.formalites
        if f not in r.formalites(n)
    }


def _publier(x: Atelier, v: dict, par: str) -> str:
    numero, formalite = _formalites(x)[v["decision"]]
    if (depuis := x.a.accomplir(x.jour, numero, formalite, par)) is None:
        return f"{numero} : c'est noté. {x.a._reste_a_faire(numero).capitalize()}"
    a_faire = (e := x.a.effets.get(numero)) and e.fait is None
    return f"{numero} compte à partir du {depuis:%d/%m/%Y}" + (". Il reste à l'appliquer" if a_faire else "")


def _applicables(x: Atelier) -> tuple[str, ...]:
    if not x.a_piece("formalites"):
        return ()
    en_vigueur = ((n, x.a.actes.en_vigueur_le(n)) for n, e in x.a.effets.items() if e.fait is None)
    return tuple(f"{n} {x.a.effets[n].point['objet']}" for n, depuis in en_vigueur if depuis and depuis <= x.jour)


def _annulables(x: Atelier) -> tuple[Champ, ...]:
    if not x.a_piece("formalites"):
        return ()
    annules = x.a.actes._annulations()
    actes = tuple(f"{n} {a['objet']}" for n, a in x.a.actes.actes().items() if n not in annules)
    return (*un_choix("decision", "Décision", actes), Champ("motif", "Pourquoi, et par qui", raison=SANS_NOM)) if actes else ()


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
    noms = {"renforcee": "Renforcée"}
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
    tarifs_a_voter = (
        Champ("depuis", "Nouvelles cotisations à partir du", DATE, obligatoire=False),
        Champ("tarifs", "Nouvelles cotisations", LISTE, champs=ligne_tarif, obligatoire=False),
    )
    partage = (
        Champ(
            "interet",
            "Intérêt versé sur les parts, en %",
            NOMBRE,
            minimum=0,
            obligatoire=False,
            raison="Seulement avec des comptes à approuver",
        ),
        Champ(
            "ristournes",
            "Somme rendue aux membres, selon leurs achats",
            NOMBRE,
            minimum=0,
            obligatoire=False,
            raison="Seulement avec des comptes à approuver",
        ),
    )
    return (
        Champ("seance", "Jour de l'assemblée", DATE),
        *un_choix("apres", "À la suite de celle-ci, sans quorum", _sans_quorum(x), obligatoire=False),
        Champ("discussions", "Points à discuter, sans vote", LISTE, champs=(Champ("objet", "Objet"),), obligatoire=False),
        *un_choix("comptes", "Approuver les comptes de", ouverts, obligatoire=False),
        *(partage if x.a_piece("partage") else ()),
        *un_choix("budget", "Voter le budget de", futurs, obligatoire=False, raison="Remplissez alors ses recettes et ses dépenses"),
        *(Champ(y.code, y.nom, LISTE, champs=y.champs, obligatoire=False) for y in postes_budget(c)),
        *(tarifs_a_voter if x.a_piece("cotisations") else ()),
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
    partage = {}
    if v.get("interet"):
        partage["interet"] = str(Fraction(Decimal(str(v["interet"]))) / 100)
    if v.get("ristournes"):
        partage["ristournes"] = str(montant_exact(c, v["ristournes"]))
    if v.get("comptes"):
        ajouter(COMPTES, f"Comptes {v['comptes']}", annee=annee_de(c, v["comptes"]), **partage)
    elif partage:
        raise Irregularite("Un partage se vote avec les comptes de l'année à approuver")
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
             *(_entree(x, False, libre=False) or ()),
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
        bureau.setdefault(f, []).append((_remplie(_fiche(x, "personnes"), y), _apport(x, y)))
        siens.setdefault(f, []).append(comptes.get(y.get("a_compte")))
    fiche, r = _remplie(_fiche(x, "organisations"), v), x.a.registres
    # Its record may be in the registers already.
    deja = [f for f in r.ressemblantes(x.s.fiches["organisations"], fiche) if r.etat(f, x.jour) == ACTIVE]
    codes = x.a.fonder(x.jour, deja[0] if deja else fiche, bureau, v.get("a_debut"), v.get("a_fin"))
    x.liens += [(c, m) for f in codes for c, m in zip(siens[f], codes[f], strict=True) if c]
    return f"L'{x.g.sorte()} est créée"


def _au_depart(x: Atelier) -> dict:
    jour = x.jour
    parts = {"a_parts": x.s.parts.minimum} if x.a_piece("parts") else {}
    fonctions = [{"b_fonction": f.nom} | parts for f in x.s.fonctions.values() for _ in range(max(1, f.minimum))]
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


FONDATION = "fondation"
ACTES = {
    FONDATION: Geste("Créer l'association", None, _fondation, _fonder, "Sa fiche, son premier bureau, et la première année de ses comptes.", depart=_au_depart),
    "adhesion": Geste("Nouveau membre", "inscrire", _adhesion(False), _adherer(False), courante=True),
    "encaissement": Geste("Encaisser une cotisation", "encaisser", _encaissement, _encaisser, courante=True, depart=_aujourdhui),
    "don": Geste("Inscrire un don", "encaisser", _don, _donner, courante=True, depart=_aujourdhui),
    "vente": Geste("Enregistrer une vente", "vendre", _vente, _vendre, "Une vente d'aujourd'hui, ou le total de plusieurs.", True),
    "publication": Geste("Publier une décision", "publier", lambda x: un_choix("decision", "Décision", tuple(_formalites(x))), _publier, "À noter une fois que c'est fait : la décision est affichée, ou envoyée. Le texte à publier se trouve dans la liste des décisions.", True),
    "execution": Geste("Appliquer une décision", "convoquer", lambda x: un_choix("decision", "Décision", _applicables(x)), lambda x, v, par: x.a.executer(x.jour, code(v["decision"]), par), "Elle a été votée, puis publiée : elle peut maintenant changer les comptes, le budget ou les cotisations.", True),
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
    "souscription": Geste("Ajouter des parts à un membre", "encaisser", _souscription, lambda x, v, par: x.a.souscrire(x.jour, x.membres()[v["membre"]], _entier(v["parts"], "Nombre de parts"), par), "Payées aujourd'hui à la banque. Cela ne donne pas plus de voix."),
    "remboursement": Geste("Rembourser les parts d'un ancien membre", "encaisser", _remboursement, _rembourser, "Les pertes de l'institution, s'il y en a, réduisent ce qui est rendu."),
    "versement": Geste("Verser intérêts et ristournes", "encaisser", _versement, _verser, "Ce que l'assemblée a voté pour chaque membre."),
    "annulation-vente": Geste("Annuler une vente", "vendre", _annulation_vente, lambda x, v, par: x.a.annuler_vente(x.jour, code(v["vente"]), v["motif"], par)),
    "annulation-decision": Geste("Noter l'annulation d'une décision", "publier", _annulables, lambda x, v, par: x.a.annuler_acte(x.jour, code(v["decision"]), v["motif"], par), "Par un juge, ou par l'institution elle-même. Ce qu'une décision déjà appliquée a changé reste à défaire."),
    "annee": Geste("Ouvrir une nouvelle année de comptes", "cloturer", _annee_suivante, _ouvrir_annee, "Il en faut une pour chaque jour où de l'argent entre ou sort.", depart=_un_an),
    "declaration": Geste("Noter une déclaration faite", "declarer", _declaration, _simple("declarer", "reference"), "Le changement de dirigeants a été déclaré à la préfecture."),
}  # fmt: skip


class ActionsAssociation:
    _association: Institution | None = None
    _lue: tuple = ()

    # --- Reading

    def _tetes(self) -> tuple:
        return self.etat.tete_registres, self.etat.tete_comptes, self.etat.tete_association

    def sorte(self) -> str:
        """What the pages call it."""
        return "association" if self.etat.composition is None else "institution"

    def gestes_association(self) -> dict[str, Geste]:
        return ACTES | {FONDATION: replace(ACTES[FONDATION], titre=f"Créer l'{self.sorte()}")}

    def _nouvelle_institution(self) -> Institution:
        """Empty, with its journals still to be read."""
        a = self.etat.classe_institution(self.etat.statuts, self.etat.institution)
        a.vie = self.m.vie_association()
        if a_piece(a, "formalites"):
            a.actes.entrees = self.m.journal(ACTES_TENUS)[0]
        return a

    def _charger_association(self) -> Institution:
        """The records are the group's own object; the books are read apart, since rights are not asked the same way there."""
        if self.etat.statuts is None:
            raise Irregularite("Ce groupe n'a pas été créé comme une association, et aucune institution n'y est composée")
        if self._association is None or self._lue != self._tetes():
            if fautes := self.controler_association():
                raise Irregularite(fautes[0])
            a = self._nouvelle_institution()
            a.registres = self._charger_registres()
            a.comptes = Comptes(self.etat.regles_comptables, self.etat.institution, a.peut)
            a.comptes.entrees = self.m.ecritures_comptables()
            for e in a.comptes.entrees:
                a.comptes._appliquer(e)
            for e in a.vie:
                a._appliquer(e)
            self._association, self._lue = a, self._tetes()
        return self._association

    def controler_association(self) -> list[str]:
        if self.etat.statuts is None:
            return []
        a = self._nouvelle_institution()
        a.registres, a.comptes = self._relire_registres(), self._relire_comptes()
        if not a.vie:
            return ["Le journal de l'association manque"] if self.etat.tete_association else []
        fautes = a.verifier(self.etat.tete_association)
        if a_piece(a, "formalites") and a.actes.tete != a.vie[-1]["actes"]:
            fautes.append("Le registre des décisions n'est pas celui que le journal connaît")
        return [f"L'association a été modifiée hors de l'app. {x}" for x in fautes]

    def association(self, qui: str) -> Institution:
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
        if self.etat.statuts is None or geste not in self.etat.statuts.GESTES:
            return False
        membre = self.membre_de(qui) if self.peut(qui, "lire") else None
        return membre is not None and self._charger_association().peut(membre, geste, self.m.aujourdhui())

    def tient_l_association(self, qui: str) -> bool:
        """Whether this person sees the list of members and what each one paid."""
        return any(self.peut_association(qui, x) for x in PROPRES)

    def nom_membre(self, a: Institution, membre: str) -> str:
        try:
            return self.nom_fiche(a.registres, membre)
        except Irregularite:
            return EFFACEE

    def en_noms(self, a: Institution, texte: str) -> str:
        """Names in place of the codes that the engine writes."""
        genres = "|".join(re.escape(x) for x in a.registres.regles.registres)
        return re.sub(rf"\b(?:{genres})-[0-9a-f]{{12}}\b", lambda m: self.nom_membre(a, m[0]), texte)

    def fiche_membre(self, qui: str, membre: str) -> Institution:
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
        return {k: f for k, f in self.gestes_association().items() if self._permis(qui, f) and f.champs(x)}

    def agir(self, qui: str, acte: str, valeurs: dict) -> str | None:
        """Do one thing in the association, and keep it. All of it is kept, or none. Returns what to say about it."""
        f, x = ACTES[acte], self.atelier(qui)
        if f.droit is not None and f.droit not in self.etat.statuts.GESTES:
            raise Irregularite("Les règles de cette institution ne prévoient pas ce geste")
        if not self._permis(qui, f):
            raise Irregularite(
                f"Votre fonction ne permet pas {de(self.etat.statuts.GESTES[f.droit])}"
                if f.droit
                else f"L'{self.sorte()} existe déjà, ou votre rôle ne permet pas de la créer"
            )
        valeurs = verifier_saisie(f.champs(x), valeurs)
        return self._garder(x, lambda par: f.faire(x, valeurs, par))

    def _garder(self, x: Atelier, action: Callable[[str], str | None], **dit) -> str | None:
        """`dit` goes to the chain with the fingerprint: only what every member may know."""
        a, qui = x.a, x.qui
        rangs = len(a.registres.journal), len(a.comptes.entrees), len(a.vie)
        connus = set(a.registres.contenus)
        rang_decisions = len(a.actes.entrees) if a_piece(a, "formalites") else 0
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
                decisions = a.actes.entrees if a_piece(a, "formalites") else []  # an act of the institution puts a copy in place
                if len(decisions) > rang_decisions:
                    self.m.garder_journal(ACTES_TENUS, decisions[rang_decisions:], {}, set())
                    faites = (e["contenu"] for e in decisions[rang_decisions:] if e["genre"] == FORMALITE)
                    publiee = next((c["numero"] for c in faites if c["formalite"] == PUBLICATION), None)
                    dit |= {"publiee": publiee} if publiee else {}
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
                message = f"Les règles de cette {self.sorte()} ne permettent pas cette opération"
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
