"""Several communes that do some things together: who sits, what they hand over, and the money that follows.

A decision of the grouping that needs its communes goes out for consultation. Each commune answers with an act of its own
register, so an answer cannot be made up here. What silence means, how many must agree and who has the last word are rules.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from modules.agents.journal import Journal
from modules.collectivites.sieges import ReglesSieges, Seuils, accord, repartir
from modules.deliberation.actes import Acte, Registre, lire_regles_actes
from modules.deliberation.assemblees import Assemblee, Convocation, Point, Seance, lire_assemblee
from modules.deliberation.textes import Texte
from modules.deliberation.votes import Regle, lire_regle
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part

REGLES = Path(__file__).parent.parent.parent / "regles"
TRANSFERT, CHARGES = "transfert", "charges"
FAVORABLE, SANS_AVIS = "favorable", "sans_avis"
EN_COURS, ACCEPTEE, REFUSEE = "en cours", "acceptée", "refusée"


@dataclass(frozen=True)
class ReglesConsultation:
    nom: str
    delai: Delai
    silence: str
    majorites: tuple[Seuils, ...]
    accord_plus_peuplee: Fraction | None = None
    arrete: bool = False  # the State's representative makes the order that gives it effect

    def __post_init__(self):
        if isinstance(self.delai, dict):
            object.__setattr__(self, "delai", lire_delai(self.delai, "delai"))
        lus = tuple(construire(Seuils, m, "majorites") if isinstance(m, dict) else m for m in self.majorites)
        object.__setattr__(self, "majorites", lus)
        if self.accord_plus_peuplee is not None:
            object.__setattr__(self, "accord_plus_peuplee", lire_part(self.accord_plus_peuplee))
        if self.silence not in (FAVORABLE, SANS_AVIS):
            raise ValueError(f"silence: {FAVORABLE} or {SANS_AVIS}")


@dataclass(frozen=True)
class ReglesGroupement:
    nom: str
    source: str
    organe: str
    assemblee: str  # from here to `actes`, names of files
    vote: str
    actes: str
    type_acte: str
    sieges: ReglesSieges
    consultations: dict[str, ReglesConsultation]

    def __post_init__(self):
        if isinstance(self.sieges, dict):
            object.__setattr__(self, "sieges", construire(ReglesSieges, self.sieges, "sieges"))
        lues = {
            k: construire(ReglesConsultation, v, f"consultations.{k}") if isinstance(v, dict) else v
            for k, v in self.consultations.items()
        }
        object.__setattr__(self, "consultations", lues)
        if set(lues) != {TRANSFERT, CHARGES}:
            raise ValueError(f"consultations: give {TRANSFERT} and {CHARGES}")

    @cached_property
    def regles_assemblee(self) -> Assemblee:
        return lire_assemblee(REGLES / "assemblees" / f"{self.assemblee}.toml")

    @cached_property
    def regle_vote(self) -> Regle:
        return lire_regle(REGLES / "votes" / f"{self.vote}.toml")


def lire_regles_groupement(nom: str) -> ReglesGroupement:
    chemin = REGLES / "groupements" / f"{nom}.toml"
    return construire(ReglesGroupement, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Membre:
    """A commune of the grouping. `institution` is the name on its register of acts; `apport` the taxes it handed over."""

    nom: str
    institution: str
    habitants: int
    conseillers: int
    apport: int = 0


@dataclass
class Consultation:
    genre: str
    competence: str
    numero: str  # the act of the grouping that asks
    montants: dict[str, int] = field(default_factory=dict)  # for charges: what each commune no longer pays
    limite: date | None = None  # last day to answer, once the communes were told
    avis: dict[str, dict] = field(default_factory=dict)  # commune to its act, the day of it, and whether it agrees
    effet: date | None = None


@dataclass
class _Etat:
    membres: dict[str, Membre] = field(default_factory=dict)
    sieges: dict[str, int] = field(default_factory=dict)
    delegues: dict[str, list[str]] = field(default_factory=dict)
    consultations: dict[str, Consultation] = field(default_factory=dict)
    competences: dict[str, date] = field(default_factory=dict)
    charges: dict[str, dict[str, int]] = field(default_factory=dict)  # competence to what each commune no longer pays


class Groupement(Journal):
    GESTES: ClassVar[dict[str, str]] = {"tenir": "tenir le groupement"}

    def __init__(self, regles: ReglesGroupement, institution: str, autorise=None):
        super().__init__(autorise)
        self.regles, self.institution, self.etat = regles, institution, _Etat()
        self.actes = Registre(lire_regles_actes(REGLES / "actes" / f"{regles.actes}.toml"), institution)

    # --- Who sits

    def creer(self, jour: date, membres: Mapping[str, Membre], auteur: str) -> dict[str, int]:
        """Start the grouping, and return the seats of each commune."""
        if self.etat.membres:
            raise Irregularite("Le groupement existe déjà")
        if len(membres) < 2:
            raise Irregularite("Un groupement réunit au moins deux communes")
        if len({m.institution for m in membres.values()}) != len(membres):
            raise Irregularite("Deux communes ne peuvent pas tenir le même registre")
        self._noter("tenir", "creation", "groupement", jour, auteur, membres={k: vars(m) for k, m in membres.items()})
        return dict(self.etat.sieges)

    def _a_creation(self, code: str, c: dict, jour: date) -> None:
        self.etat.membres = {k: Membre(**m) for k, m in c["membres"].items()}
        habitants = {k: m.habitants for k, m in self.etat.membres.items()}
        conseillers = {k: m.conseillers for k, m in self.etat.membres.items()}
        self.etat.sieges = repartir(self.regles.sieges, habitants, conseillers)

    def designer(self, jour: date, commune: str, delegues: list[str], auteur: str) -> None:
        self._membre(commune)
        if len(set(delegues)) != self.etat.sieges[commune] or len(delegues) != len(set(delegues)):
            raise Irregularite(f"{self.etat.membres[commune].nom} a {self.etat.sieges[commune]} siège(s) : donner autant de noms")
        autres = {p for c, ps in self.etat.delegues.items() if c != commune for p in ps}
        if doubles := autres & set(delegues):
            raise Irregularite(f"Siègent déjà pour une autre commune : {', '.join(sorted(doubles))}")
        self._noter("tenir", "designation", commune, jour, auteur, delegues=list(delegues))

    def _a_designation(self, code: str, c: dict, jour: date) -> None:
        self.etat.delegues[code] = c["delegues"]

    def conseil(self) -> list[str]:
        return [p for c in self.etat.membres for p in self.etat.delegues.get(c, [])]

    def _membre(self, commune: str) -> Membre:
        if commune not in self.etat.membres:
            raise Irregularite(f"Commune qui n'est pas du groupement : {commune}")
        return self.etat.membres[commune]

    # --- What it decides

    def texte(self, genre: str, competence: str, montants: Mapping[str, int] | None = None) -> Texte:
        """The words put to the vote, written from the figures, so that what is voted is what will be carried out."""
        if genre == TRANSFERT:
            if competence in self.etat.competences:
                raise Irregularite(f"Le groupement a déjà la compétence « {competence} »")
            return Texte(
                f"Transfert de la compétence « {competence} »",
                {"1": (f"Le transfert de « {competence} » est proposé aux communes.",)},
            )
        if genre != CHARGES:
            raise ValueError(f"unknown kind of consultation: {genre}")
        if set(montants or {}) != set(self.etat.membres):
            raise Irregularite("Les charges sont évaluées pour chaque commune")
        if any(type(m) is not int or m < 0 for m in montants.values()):
            raise Irregularite("Une charge est un montant entier, positif ou nul")
        lignes = [f"{self.etat.membres[c].nom} : {m} euros par an" for c, m in montants.items()]
        return Texte(
            f"Charges transférées avec « {competence} »", {"1": ("Les charges transférées sont évaluées ainsi :", *lignes)}
        )

    def ouvrir_seance(self, seance: date, envoyee: date, textes: Mapping[str, Texte], president: str) -> Seance:
        if manquent := [m.nom for c, m in self.etat.membres.items() if c not in self.etat.delegues]:
            raise Irregularite(f"N'ont pas désigné leurs délégués : {', '.join(manquent)}")
        points = [Point(k, t.titre, self.regles.regle_vote, texte=t.empreinte) for k, t in textes.items()]
        convocation = Convocation(self.institution, self.regles.organe, seance, envoyee, points)
        return Seance(self.regles.regles_assemblee, convocation, self.conseil(), president)

    def consulter(
        self, jour: date, genre: str, competence: str, pv: dict, point: str, signataire: str, auteur: str,
        montants: Mapping[str, int] | None = None,
    ) -> str:  # fmt: skip
        """Enter what the council adopted, to be put to the communes. The register refuses a text that was not the one voted."""
        texte = self.texte(genre, competence, montants)
        if any(
            x.genre == genre and x.competence == competence and self._ouverte(x, jour) for x in self.etat.consultations.values()
        ):
            raise Irregularite(f"Une consultation est déjà ouverte sur « {competence} »")
        seance = date.fromisoformat(pv["seance"])
        acte = Acte(
            self.institution, self.regles.organe, self.regles.type_acte, texte.titre, seance, signataire, "Président", texte
        )
        numero = self.actes.enregistrer(acte, jour, pv, point)
        self._noter(
            "tenir", "consultation", numero, jour, auteur, quoi=genre, competence=competence, montants=dict(montants or {})
        )
        return numero

    def _a_consultation(self, code: str, c: dict, jour: date) -> None:
        self.etat.consultations[code] = Consultation(c["quoi"], c["competence"], code, c["montants"])

    def _ouverte(self, x: Consultation, jour: date) -> bool:
        return x.effet is None and self.issue(x.numero, jour) != REFUSEE

    def _consultation(self, numero: str) -> Consultation:
        if numero not in self.etat.consultations:
            raise Irregularite(f"Consultation introuvable : {numero}")
        return self.etat.consultations[numero]

    def notifier(self, jour: date, numero: str, auteur: str) -> date:
        """Tell the communes. Returns the last day to answer."""
        x = self._consultation(numero)
        if x.limite:
            raise Irregularite("Les communes sont déjà prévenues")
        depuis = self.actes.en_vigueur_le(numero)
        if depuis is None or depuis > jour:
            raise Irregularite(f"{numero} n'est pas encore exécutoire")
        self._noter("tenir", "notification", numero, jour, auteur)
        return self._consultation(numero).limite

    def _a_notification(self, code: str, c: dict, jour: date) -> None:
        x = self.etat.consultations[code]
        x.limite = self.regles.consultations[x.genre].delai.fin(jour)

    def repondre(
        self, jour: date, numero: str, commune: str, registre: Registre, acte: str, favorable: bool, auteur: str
    ) -> None:
        """Record what a commune's council decided, from its own register. A council that voted a refusal says so in an act too."""
        x, m = self._consultation(numero), self._membre(commune)
        if x.limite is None:
            raise Irregularite("Les communes ne sont pas encore prévenues")
        if registre.institution != m.institution:
            raise Irregularite(f"Ce registre n'est pas celui de {m.nom}")
        if registre.verifier():
            raise Irregularite(f"Le registre de {m.nom} a été modifié")
        if commune in x.avis:
            raise Irregularite(f"{m.nom} a déjà répondu")
        a = registre.actes().get(acte)
        if a is None or registre.en_vigueur_le(acte) is None or registre.en_vigueur_le(acte) > jour:
            raise Irregularite(f"{acte} n'est pas un acte exécutoire de {m.nom}")
        decide = date.fromisoformat(a["decide_le"])
        if decide > x.limite:
            raise Irregularite(f"{m.nom} a décidé après le {x.limite:%d/%m/%Y}")
        self._noter(
            "tenir", "avis", numero, jour, auteur, commune=commune, acte=acte, empreinte=a["empreinte_texte"], favorable=favorable
        )

    def _a_avis(self, code: str, c: dict, jour: date) -> None:
        self.etat.consultations[code].avis[c["commune"]] = {"acte": c["acte"], "favorable": c["favorable"]}

    def favorables(self, numero: str, jour: date) -> list[str]:
        """Who agrees that day, silence included once the time to answer is over, if the rules read it so."""
        x = self._consultation(numero)
        tacites = x.limite and jour > x.limite and self.regles.consultations[x.genre].silence == FAVORABLE
        return [c for c in self.etat.membres if (x.avis[c]["favorable"] if c in x.avis else tacites)]

    def issue(self, numero: str, jour: date) -> str:
        """Accepted as soon as enough communes agree; refused once those that may still agree would not be enough."""
        x = self._consultation(numero)
        r, habitants = self.regles.consultations[x.genre], {c: m.habitants for c, m in self.etat.membres.items()}
        if accord(r.majorites, habitants, self.favorables(numero, jour), r.accord_plus_peuplee):
            return ACCEPTEE
        attendus = [] if x.limite and jour > x.limite else [c for c in self.etat.membres if c not in x.avis]
        possibles = [*self.favorables(numero, jour), *attendus]
        return EN_COURS if accord(r.majorites, habitants, possibles, r.accord_plus_peuplee) else REFUSEE

    def appliquer(self, jour: date, numero: str, auteur: str, arrete: str | None = None) -> None:
        """Give effect to what the communes accepted. `arrete` names the order of the State's representative, when one is needed."""
        x = self._consultation(numero)
        if x.effet:
            raise Irregularite("C'est déjà appliqué")
        if (issue := self.issue(numero, jour)) != ACCEPTEE:
            raise Irregularite(f"La consultation est {issue}")
        if self.regles.consultations[x.genre].arrete and not (arrete or "").strip():
            raise Irregularite("Il faut l'arrêté du représentant de l'État")
        if x.genre == CHARGES and x.competence not in self.etat.competences:
            raise Irregularite(f"« {x.competence} » n'est pas encore transférée")
        self._noter("tenir", "effet", numero, jour, auteur, arrete=arrete, favorables=self.favorables(numero, jour))

    def _a_effet(self, code: str, c: dict, jour: date) -> None:
        x = self.etat.consultations[code]
        x.effet = jour
        if x.genre == TRANSFERT:
            self.etat.competences[x.competence] = jour
        else:
            self.etat.charges[x.competence] = x.montants

    # --- The money

    def compensations(self) -> dict[str, int]:
        """What the grouping pays each commune a year: the taxes it handed over less the charges it no longer bears.

        Below zero, the commune pays the grouping.
        """
        return {c: m.apport - sum(x[c] for x in self.etat.charges.values()) for c, m in self.etat.membres.items()}

    def a_faire(self, jour: date) -> list[tuple[date | None, str]]:
        """What waits, with its last day when there is one."""
        taches = []
        for x in self.etat.consultations.values():
            if x.effet:
                continue
            issue, nom = self.issue(x.numero, jour), self.regles.consultations[x.genre].nom
            if x.limite is None:
                taches.append((None, f"{x.numero} : prévenir les communes"))
            elif issue == ACCEPTEE:
                taches.append((None, f"{x.numero}, {nom} : accepté, à appliquer"))
            elif issue == EN_COURS:
                manquent = [self.etat.membres[c].nom for c in self.etat.membres if c not in x.avis]
                taches.append((x.limite, f"{x.numero}, {nom} : réponse attendue de {', '.join(manquent)}"))
        evaluees = {x.competence for x in self.etat.consultations.values() if x.genre == CHARGES and x.effet}
        taches += [(None, f"Évaluer les charges de « {k} »") for k in self.etat.competences if k not in evaluees]
        return sorted(taches, key=lambda t: t[0] or jour)
