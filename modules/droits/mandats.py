"""Who may do what in a body, and since when.

A role gives rights, and a mandate gives a role to a person for a time. A mandate is never erased, only ended, so that one can
always tell who was entitled on the day of a decision. A person is an opaque identifier: names are kept elsewhere.

Two ways to act for someone else, both dated. A delegation lends a right one holds, for signing or publishing in one's place.
A representation lets a person act for an organisation, which is a member of its own.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from socle.periode import Periode

ORGANISER = "organiser"
DROITS = {
    "lire": "lire les débats et les votes",
    "proposer": "déposer une proposition",
    "amender": "déposer un amendement",
    "debattre": "publier un argument",
    "participer": "lancer et signer une pétition, répondre aux consultations, proposer et choisir les projets d'un budget",
    "voter": "siéger et voter",
    "presider": "convoquer, ouvrir et présider une séance",
    "signer": "signer une décision adoptée",
    "publier": "publier une décision signée",
    "archiver": "verser des documents, les geler et les éliminer",
    "correspondre": "lire le courrier adressé au groupe et y répondre",
    "tenir": "tenir les registres",
    "instruire": "instruire les demandes faites au groupe, et y répondre",
    "budgeter": "inscrire au livre un budget voté",
    "engager": "engager une dépense",
    "ordonner": "ordonner une dépense ou une recette",
    "payer": "payer ou encaisser",
    "ecrire": "passer une écriture dans les comptes",
    "cloturer": "ouvrir ou clore un exercice",
    ORGANISER: "inviter, donner et retirer des rôles",
}
# A person answers for these in their own name: an organisation cannot hold them.
PERSONNELS = {
    "presider", "signer", "publier", "archiver", "correspondre", "tenir", "instruire",
    "budgeter", "engager", "ordonner", "payer", "ecrire", "cloturer", ORGANISER,
}  # fmt: skip
# A vote is lent by a proxy for one sitting, and the power to give rights must stay with whoever the group chose.
JAMAIS_DELEGUES = {"voter", ORGANISER}


@dataclass(frozen=True)
class ReglesDroits:
    nom: str
    source: str
    roles: dict[str, dict]  # code to {nom, droits}
    fondateur: tuple[str, ...]  # roles of whoever creates the group
    delegables: tuple[str, ...] = ()  # rights that their holder may lend
    delegation_max: Delai | None = None  # the longest a delegation may last

    def __post_init__(self):
        object.__setattr__(self, "fondateur", tuple(self.fondateur))
        object.__setattr__(self, "delegables", tuple(self.delegables))
        if isinstance(self.delegation_max, dict):
            object.__setattr__(self, "delegation_max", lire_delai(self.delegation_max, "delegation_max"))
        if refuses := set(self.delegables) - set(DROITS) | set(self.delegables) & JAMAIS_DELEGUES:
            raise ValueError(f"these rights cannot be delegated: {', '.join(sorted(refuses))}")
        for code, r in self.roles.items():
            if set(r) != {"nom", "droits"}:
                raise ValueError(f"role {code}: `nom` and `droits` are needed, and nothing else")
            if inconnus := set(r["droits"]) - set(DROITS):
                raise ValueError(f"role {code}: unknown rights {', '.join(sorted(inconnus))}")
        if inconnus := set(self.fondateur) - set(self.roles):
            raise ValueError(f"unknown roles for the founder: {', '.join(sorted(inconnus))}")
        if not any(self.donne(r, ORGANISER) for r in self.fondateur):
            raise ValueError("the founder must be able to organise, or nobody ever could")

    def donne(self, role: str, droit: str) -> bool:
        return droit in self.roles[role]["droits"]


def lire_droits(chemin: Path) -> ReglesDroits:
    return construire(ReglesDroits, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Mandat:
    code: str
    personne: str
    role: str
    debut: date
    fin: date | None = None  # the first day without it

    def actif(self, jour: date) -> bool:
        # Given and withdrawn on the same day: it never counted.
        return self.fin != self.debut and Periode(self.debut, self.fin).contient(jour)


@dataclass(frozen=True)
class Delegation:
    """`de` lends some rights to `a`. It holds only while `de` still has them."""

    code: str
    de: str
    a: str
    droits: tuple[str, ...]
    debut: date
    fin: date

    def actif(self, jour: date) -> bool:
        return self.debut <= jour < self.fin


@dataclass(frozen=True)
class Representation:
    """`personne` acts for `organisation`, with every right the organisation has."""

    code: str
    organisation: str
    personne: str
    debut: date
    fin: date | None = None

    def actif(self, jour: date) -> bool:
        return self.debut <= jour and (self.fin is None or jour < self.fin)


@dataclass
class Mandats:
    regles: ReglesDroits
    liste: list[Mandat] = field(default_factory=list)
    organisations: set[str] = field(default_factory=set)
    delegations: list[Delegation] = field(default_factory=list)
    representations: list[Representation] = field(default_factory=list)

    def detient(self, personne: str, droit: str, jour: date) -> bool:
        """Whether a role of their own gives the right."""
        if droit not in DROITS:
            raise ValueError(f"unknown right: {droit}")
        return any(m.personne == personne and m.actif(jour) and self.regles.donne(m.role, droit) for m in self.liste)

    def delegant(self, personne: str, droit: str, jour: date) -> str | None:
        """Who lent them this right, if they do not hold it themselves."""
        if self.detient(personne, droit, jour):
            return None
        possibles = (d.de for d in self.delegations if d.a == personne and droit in d.droits and d.actif(jour))
        return next((de for de in possibles if self.detient(de, droit, jour)), None)

    def peut(self, personne: str, droit: str, jour: date) -> bool:
        return self.detient(personne, droit, jour) or self.delegant(personne, droit, jour) is not None

    def exiger(self, personne: str, droit: str, jour: date) -> None:
        if not self.peut(personne, droit, jour):
            raise Irregularite(f"Votre rôle ne permet pas de {DROITS[droit]}")

    def titulaires(self, droit: str, jour: date) -> list[str]:
        """Who holds a right that day, in the order they first got it."""
        return list(dict.fromkeys(m.personne for m in self.liste if m.actif(jour) and self.regles.donne(m.role, droit)))

    def de(self, personne: str, jour: date | None = None) -> list[Mandat]:
        return [m for m in self.liste if m.personne == personne and (jour is None or m.actif(jour))]

    def donner(self, mandat: Mandat) -> None:
        if mandat.role not in self.regles.roles:
            raise Irregularite(f"Rôle inconnu : {mandat.role}")
        if mandat.fin is not None and mandat.fin <= mandat.debut:
            raise Irregularite("Un mandat finit après avoir commencé")
        if mandat.personne in self.organisations and PERSONNELS & set(self.regles.roles[mandat.role]["droits"]):
            raise Irregularite("Ce rôle revient à une personne, pas à une organisation")
        if any(m.code == mandat.code for m in self.liste):
            raise ValueError(f"mandate {mandat.code} already exists")
        periode = Periode(mandat.debut, mandat.fin)
        for m in self.de(mandat.personne):
            if m.role == mandat.role and m.fin != m.debut and Periode(m.debut, m.fin).chevauche(periode):
                raise Irregularite("Cette personne a déjà ce rôle sur cette période")
        self.liste.append(mandat)

    def clore(self, codes: Iterable[str], jour: date) -> None:
        """End mandates, all or none. Someone must be left to organise, with no end in sight."""
        codes = set(codes)
        if inconnus := codes - {m.code for m in self.liste}:
            raise Irregularite(f"Mandats introuvables : {', '.join(sorted(inconnus))}")
        suite = [
            replace(m, fin=max(jour, m.debut)) if m.code in codes and (m.fin is None or m.fin > jour) else m for m in self.liste
        ]
        if not any(m.fin is None and m.debut <= jour and self.regles.donne(m.role, ORGANISER) for m in suite):
            raise Irregularite("Le groupe doit garder au moins une personne pour l'organiser, sans date de fin")
        self.liste = suite

    # --- Acting for someone else

    def deleguer(self, d: Delegation) -> None:
        if d.a == d.de or d.a in self.organisations:
            raise Irregularite("Une délégation se donne à une autre personne du groupe")
        if not d.droits:
            raise Irregularite("Choisissez ce que vous déléguez")
        for droit in d.droits:
            if droit not in self.regles.delegables:
                raise Irregularite(f"Les règles du groupe ne permettent pas de déléguer : {DROITS.get(droit, droit)}")
            if not self.detient(d.de, droit, d.debut):
                raise Irregularite(f"On ne délègue que ce que son propre rôle permet, pas : {DROITS[droit]}")
        if d.fin <= d.debut:
            raise Irregularite("Une délégation finit après avoir commencé")
        if (limite := self.regles.delegation_max) and d.fin > limite.fin(d.debut):
            raise Irregularite(f"Une délégation commencée ce jour-là dure au plus jusqu'au {limite.fin(d.debut):%d/%m/%Y}")
        for x in self.delegations:
            if (x.de, x.a) == (d.de, d.a) and set(x.droits) & set(d.droits) and x.debut < d.fin and d.debut < x.fin:
                raise Irregularite("Cette personne a déjà cette délégation sur cette période")
        self.delegations.append(d)

    def representer(self, r: Representation) -> None:
        if r.organisation not in self.organisations or r.personne in self.organisations:
            raise Irregularite("Une personne représente une organisation, et rien d'autre")
        if r.fin is not None and r.fin <= r.debut:
            raise Irregularite("Une représentation finit après avoir commencé")
        for x in self.representations:
            memes = (x.organisation, x.personne) == (r.organisation, r.personne)
            if memes and x.debut < (r.fin or date.max) and r.debut < (x.fin or date.max):
                raise Irregularite("Cette personne représente déjà cette organisation sur cette période")
        self.representations.append(r)

    def representees(self, personne: str, jour: date) -> list[str]:
        """The organisations this person may act for that day."""
        return [r.organisation for r in self.representations if r.personne == personne and r.actif(jour)]

    def cesser(self, codes: Iterable[str], jour: date) -> None:
        """End delegations or representations, from that day on."""
        codes = set(codes)
        if inconnus := codes - {x.code for x in (*self.delegations, *self.representations)}:
            raise Irregularite(f"Délégation introuvable : {', '.join(sorted(inconnus))}")

        def clos(x):
            return replace(x, fin=max(jour, x.debut)) if x.code in codes and (x.fin is None or x.fin > jour) else x

        self.delegations = [clos(x) for x in self.delegations]
        self.representations = [clos(x) for x in self.representations]
