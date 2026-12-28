"""Type in what was written on paper while the machines were down.

Each slip has a number, a day and a kind. They are replayed in the order of the days on the municipality as the box gives it back,
with the same rules and the same rights as on any other day. All go in, or none: a slip refused is corrected, then all are
replayed. Nothing is ever typed over a machine's own later entries.
"""

import copy
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from modules.commune.commune import Commune
from modules.continuite.regles import GENRES, ReglesContinuite
from modules.deliberation.textes import empreinte
from modules.reglement import Irregularite, construire


@dataclass(frozen=True)
class Fiche:
    numero: int
    genre: str
    jour: date
    auteur: str
    contenu: dict

    def __post_init__(self):
        if self.genre not in GENRES:
            raise ValueError(f"fiche {self.numero}: unknown genre {self.genre}, choose among {', '.join(GENRES)}")
        if type(self.numero) is not int or self.numero < 1 or type(self.jour) is not date:
            raise ValueError(f"fiche {self.numero}: it needs a number from 1, and a day")


@dataclass(frozen=True)
class Cahier:
    code: str  # the same notebook never goes in twice
    fiches: tuple[Fiche, ...]

    def __post_init__(self):
        lues = tuple(x if isinstance(x, Fiche) else construire(Fiche, {"contenu": {}, **x}, "fiches") for x in self.fiches)
        object.__setattr__(self, "fiches", tuple(sorted(lues, key=lambda f: (f.jour, f.numero))))

    @property
    def empreinte(self) -> str:
        return empreinte([[f.numero, f.genre, f.jour.isoformat(), f.auteur, _simple(f.contenu)] for f in self.fiches])

    def defauts(self) -> list[str]:
        """What shows, before anything is tried, that a slip is missing or written twice."""
        numeros = sorted(f.numero for f in self.fiches)
        doubles = sorted({n for n in numeros if numeros.count(n) > 1})
        manquants = sorted(set(range(1, (numeros or [0])[-1] + 1)) - set(numeros))
        return [f"Fiche {n} : ce numéro sert deux fois" for n in doubles] + [
            f"Fiche {n} : elle manque. La retrouver, ou l'inscrire comme « annulee »" for n in manquants
        ]


def _simple(x):
    if isinstance(x, dict):
        return {k: _simple(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_simple(v) for v in x]
    return x if isinstance(x, str | int | bool | None) else str(x)


def lire_cahier(chemin: Path) -> Cahier:
    """A TOML file: `code`, then one `[[fiches]]` for each slip."""
    try:
        return construire(Cahier, tomllib.loads(chemin.read_text(encoding="utf-8"), parse_float=Decimal), chemin.name)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{chemin.name}: {e}") from e


@dataclass(frozen=True)
class Fait:
    dit: str
    suites: tuple[str, ...] = ()  # what someone still has to do, that nothing else will recall


@dataclass(frozen=True)
class Reprise:
    commune: Commune | None  # None when a slip was refused: nothing was typed in
    faites: tuple[str, ...]
    refus: tuple[str, ...]
    suites: tuple[str, ...] = ()


def ressaisir(commune: Commune, cahier: Cahier, regles: ReglesContinuite, jour: date, auteur: str) -> Reprise:
    """Replay a notebook on a copy of the municipality. `commune` itself does not change."""
    essai, faites, suites, refus = copy.deepcopy(commune), [], [], cahier.defauts()
    if cahier.fiches and cahier.fiches[-1].jour > jour:
        refus.append(f"Fiche {cahier.fiches[-1].numero} : elle est datée après la reprise")
    for f in cahier.fiches:
        avant = copy.deepcopy(essai)
        try:
            fait = _passer(essai, f, regles)
            faites.append(f"Fiche {f.numero}, {f.jour:%d/%m/%Y} : {fait.dit}")
            suites += fait.suites
        except (Irregularite, ValueError, TypeError) as e:
            essai = avant  # go on, to say everything that is wrong at once
            refus.append(f"Fiche {f.numero}, {f.jour:%d/%m/%Y} : {e}")
    if not refus:
        try:
            essai.reprendre_cahier(jour, cahier.code, cahier.empreinte, len(cahier.fiches), auteur)
        except Irregularite as e:
            refus.append(str(e))
    return Reprise(None if refus else essai, tuple(faites), tuple(refus), tuple(suites))


def _passer(c: Commune, f: Fiche, regles: ReglesContinuite) -> Fait:
    requis, permis = GENRES[f.genre]
    if manquants := set(requis) - set(f.contenu):
        raise Irregularite(f"il manque {', '.join(sorted(manquants))}")
    if inconnus := set(f.contenu) - {*requis, *permis}:
        raise Irregularite(f"champs inconnus, {', '.join(sorted(inconnus))}")
    fait = PASSER[f.genre](c, f, regles, **f.contenu)
    return fait if isinstance(fait, Fait) else Fait(fait)


def _verifier_numero(donne: str | None, attendu: str) -> None:
    if donne is not None and donne != attendu:
        raise Irregularite(
            f"le papier porte le numéro {donne}, la suite est {attendu}. Il manque un acte, ou l'un d'eux est de trop"
        )


def _passer_acte(c: Commune, f: Fiche, _, registre: str, numero: str, valeurs: dict, jugement: str | None = None) -> str:
    fait = c.etat_civil.dresser(f.jour, registre, valeurs, f.auteur, jugement)
    _verifier_numero(numero, fait)
    return f"acte {fait}"


def _passer_presences(c: Commune, f: Fiche, _, service: str, presents: Sequence[str]) -> str:
    return f"{c.services.pointer(f.jour, service, presents, f.auteur)} présence(s), {service}"


def _passer_inscription(c: Commune, f: Fiche, _, service: str, personne: str, famille: str) -> str:
    c.services.inscrire(f.jour, service, personne, famille, f.auteur)
    return f"{personne} s'inscrit à {service}"


def _passer_decision(
    c: Commune, f: Fiche, _, objet: str, articles: Sequence[str], numero: str | None = None, delegation: str | None = None,
    montant=None,
) -> str:  # fmt: skip
    fait = c.decider(f.jour, objet, articles, f.auteur, delegation, montant)
    _verifier_numero(numero, fait)
    return f"{fait}, à publier et à transmettre si ce n'est pas noté"


def _passer_courrier(c: Commune, f: Fiche, _, correspondant: str, objet: str, service: str) -> str:
    return f"courrier {c.courrier.recevoir(f.jour, correspondant, objet, service, f.auteur)}"


def _passer_facture(c: Commune, f: Fiche, _, sens: str, compte: str, montant, tiers: str, objet: str, piece: str) -> str:
    return f"pièce {c.comptes.ordonner(f.jour, sens, compte, montant, tiers, objet, piece, f.auteur)}"


def _passer_annulee(c: Commune, f: Fiche, _, motif: str = "") -> str:
    return "annulée"


def _passer_paie(c: Commune, f: Fiche, regles: ReglesContinuite, mois: date, verses: dict, paye_par: str, compte: str) -> Fait:
    """The real payslips, set against what was paid on account. Too little stays due; too much waits in an account of its own."""
    attendus = c.personnel.a_payer(mois)
    if set(verses) != set(attendus):
        raise Irregularite(f"donner ce qui a été versé à chacun, 0 compris : {', '.join(attendus)}")
    r = c.comptes.regles
    lus = {k: r.lire_montant(v) for k, v in verses.items()}
    if any(m < 0 for m in lus.values()):
        raise Irregularite("un versement n'est pas négatif")
    numeros = c.payer_agents(f.jour, mois, f.auteur)
    nets = {k: c.personnel.dossiers[k].bulletins[mois.replace(day=1)]["net"] for k in lus}
    # Bills of net pay, one for each kind of contract: what was paid settles them one after the other.
    reste, piece = sum(min(lus[k], nets[k]) for k in lus), f"Avance sur la paie, fiche {f.numero}"
    for n in numeros:
        facture = c.comptes.factures[n]
        if facture.tiers == "personnel" and (part := min(reste, facture.reste)):
            c.comptes.regler(f.jour, n, compte, paye_par, _exact(part, r.decimales), piece)
            reste -= part
    trop = {k: lus[k] - nets[k] for k in lus if lus[k] > nets[k]}
    dus = {k: nets[k] - lus[k] for k in lus if lus[k] < nets[k]}
    dit = f"paie de {len(lus)} agent(s), {r.ecrire_montant(sum(lus.values()))} versés"
    suites = [f"{k} : il reste {r.ecrire_montant(m)} à lui verser" for k, m in dus.items()]
    suites += [
        f"{k} : {r.ecrire_montant(m)} versés en trop, à reprendre. Le comptable doit encore les inscrire au compte {regles.attente}"
        for k, m in trop.items()
    ]
    return Fait(dit, tuple(suites))


def _exact(unites: int, decimales: int) -> Decimal:
    return Decimal(unites).scaleb(-decimales)


PASSER = {
    "acte": _passer_acte,
    "presences": _passer_presences,
    "inscription": _passer_inscription,
    "decision": _passer_decision,
    "courrier": _passer_courrier,
    "facture": _passer_facture,
    "paie": _passer_paie,
    "annulee": _passer_annulee,
}
