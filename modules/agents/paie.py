"""From a gross wage to what each one receives: the person, the social funds, the tax office. Nothing here names a country.

The figures are dated rules (`modules/regles`), one set for the whole repository. A file of `regles/paie/` says which of them make
a payslip, line by line. Every base is worked out on the year so far, less what earlier months already counted: a bonus or an
absence is then corrected by itself, as ceilings and reductions counted by the year require.

Amounts are whole numbers of the smallest unit once rounded, line by line, half up.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from functools import cached_property
from pathlib import Path

from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.legislation import Legislation, lire_legislation

RACINE = Path(__file__).parent.parent.parent
TRENTIEME, OUVRES, OUVRABLES = "trentieme", "ouvres", "ouvrables"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


@dataclass(frozen=True)
class Gain:
    """Something paid. `montant` names the rule or the data that gives it for one month."""

    nom: str
    montant: str
    compte: str
    soumis: bool = True  # False: a refund of costs, out of the gross wage


@dataclass(frozen=True)
class LignePaie:
    """One contribution: a rate on a base, or an amount that a rule gives for the year so far."""

    nom: str
    rubrique: str
    organisme: str
    base: str | None = None
    agent: str | None = None  # names of figures or rules
    employeur: str | None = None
    montant_agent: str | None = None
    montant_employeur: str | None = None
    si: str | None = None  # the line exists only when this rule holds
    deductible: bool = True  # whether the person's share lowers taxable pay
    employeur_imposable: bool = False  # whether the employer's share counts as taxable pay
    compte: str | None = None  # for the employer's share, when it is not the usual one

    def __post_init__(self):
        if bool(self.base) != bool(self.agent or self.employeur):
            raise ValueError("a rate needs a `base`, and a base needs a rate")
        if bool(self.base) == bool(self.montant_agent or self.montant_employeur):
            raise ValueError("give a base with its rates, or amounts")


@dataclass(frozen=True)
class Organisme:
    nom: str
    compte: str
    jour: int = 15  # of the next month: last day to pay

    def __post_init__(self):
        if not 1 <= self.jour <= 28:
            raise ValueError("`jour` goes from 1 to 28")


@dataclass(frozen=True)
class Impot:
    """Tax held back on the wage. Without a rate for the person, the default scale: one rate on the whole."""

    nom: str
    organisme: str
    source: str
    debut: date
    tranches: tuple[tuple[int, str], ...]  # from this monthly amount, this rate

    def __post_init__(self):
        object.__setattr__(self, "tranches", tuple((s, t) for s, t in self.tranches))
        if [s for s, _ in self.tranches] != sorted({0, *(s for s, _ in self.tranches)}):
            raise ValueError("thresholds start at 0 and rise")
        for _, t in self.tranches:
            lire_part(t)

    def taux(self, imposable: Decimal) -> Decimal:
        part = lire_part(next(t for s, t in reversed(self.tranches) if s <= max(imposable, 0)))
        return Decimal(part.numerator) / Decimal(part.denominator)


@dataclass(frozen=True)
class Annuelle:
    """A tax on the whole payroll of a calendar year. `montant` is a rule of the entity that groups persons."""

    nom: str
    source: str
    montant: str
    entite: str
    compte: str
    organisme: str


@dataclass(frozen=True)
class Conges:
    source: str
    debut: tuple[int, int]  # month and day when a year of leave starts
    jours: str  # how days are counted: every day but the weekly rest, or the days worked
    par_mois: str | None = None  # days earned by month worked, such as "5/2"
    semaines: int | None = None  # or a number of weeks for the whole year, known from its start
    arrondi: str = "1"  # rounded up to a whole day, or to "1/2"
    report: Delai = field(default_factory=Delai)  # after the year they were earned in

    def __post_init__(self):
        date(2001, *self.debut)
        object.__setattr__(self, "debut", tuple(self.debut))
        if isinstance(self.report, dict):
            object.__setattr__(self, "report", lire_delai(self.report, "report"))
        if self.jours not in (OUVRES, OUVRABLES):
            raise ValueError(f"`jours` is {OUVRES} or {OUVRABLES}")
        if bool(self.par_mois) == bool(self.semaines) or self.arrondi not in ("1", "1/2"):
            raise ValueError("give `par_mois` or `semaines`, and round to 1 or 1/2")


@dataclass(frozen=True)
class ReglesPaie:
    nom: str
    source: str
    valable: tuple[date, date]  # first and last day for which the figures were read
    legislation: tuple[str, ...]  # files, from the root of the repository
    personne: str  # the entity a payslip is about
    gains: dict[str, Gain]
    lignes: tuple[LignePaie, ...]
    organismes: dict[str, Organisme]
    comptes: dict[str, str]  # `net`: what is owed to staff; `employeur`: the employer's contributions
    prorata: str  # an incomplete month: by thirtieths, or by days worked
    conservation: Delai  # after the end of the contract
    impot: Impot | None = None
    annuelles: tuple[Annuelle, ...] = ()
    conges: Conges | None = None
    cumuls: tuple[str, ...] = ()  # data given for one month, that formulas read for the year so far
    minimum: str | None = None  # a rule: the least gross wage for the month
    conditions: tuple[dict, ...] = ()  # {regle, message}: what this file does not cover is refused
    postes: bool = False  # nobody is hired without a vacant post that the assembly created
    mentions: tuple[str, ...] = ()  # printed at the foot of the payslip
    decimales: int = 2
    monnaie: str = "€"

    def __post_init__(self):
        for x, classe in (("gains", Gain), ("organismes", Organisme)):
            object.__setattr__(self, x, {k: construire(classe, v, f"{x}.{k}") for k, v in getattr(self, x).items()})
        for x, classe in (("lignes", LignePaie), ("annuelles", Annuelle)):
            object.__setattr__(self, x, tuple(construire(classe, v, f"{x}, {v.get('nom')}") for v in getattr(self, x)))
        for x, classe in (("impot", Impot), ("conges", Conges)):
            if isinstance(v := getattr(self, x), dict):
                object.__setattr__(self, x, construire(classe, v, x))
        object.__setattr__(self, "conservation", lire_delai(self.conservation, "conservation"))
        for x in ("valable", "legislation", "cumuls", "conditions", "mentions"):
            object.__setattr__(self, x, tuple(getattr(self, x)))
        self._verifier()

    def _verifier(self) -> None:
        if self.prorata not in (TRENTIEME, OUVRES):
            raise ValueError(f"`prorata` is {TRENTIEME} or {OUVRES}")
        if not self.gains or not next(iter(self.gains.values())).soumis:
            raise ValueError("the first item paid is the wage itself")
        if set(self.comptes) != {"net", "employeur"}:
            raise ValueError("comptes: give `net` and `employeur`")
        if len(self.valable) != 2 or self.valable[0] > self.valable[1]:
            raise ValueError("`valable` is a first and a last day")
        cites = {x.organisme for x in (*self.lignes, *self.annuelles)} | ({self.impot.organisme} if self.impot else set())
        if inconnus := cites - set(self.organismes):
            raise ValueError(f"unknown bodies: {', '.join(sorted(inconnus))}")
        noms = [g.montant for g in self.gains.values()] + [c["regle"] for c in self.conditions]
        noms += [n for x in self.lignes for n in (x.base, x.agent, x.employeur, x.montant_agent, x.montant_employeur, x.si) if n]
        noms += [self.minimum] if self.minimum else []
        for n in (*noms, *self.cumuls):
            if n not in self.loi.parametres and self.loi.entite_de(n) != self.personne:
                raise ValueError(f"`{n}` is neither a figure nor known for {self.personne}")
        for a in self.annuelles:
            if self.loi.entite_de(a.montant) != a.entite:
                raise ValueError(f"`{a.montant}` is not known for {a.entite}")

    @cached_property
    def loi(self) -> Legislation:
        return lire_legislation(*(RACINE / f for f in self.legislation))

    # --- Amounts

    def unites(self, valeur: float | Decimal) -> int:
        # A binary number written back as people read it: 0.1 is one tenth here.
        return int(Decimal(str(valeur)).scaleb(self.decimales).quantize(Decimal(1), ROUND_HALF_UP))

    def decimal(self, unites: int) -> Decimal:
        return Decimal(unites).scaleb(-self.decimales)

    def ecrire(self, unites: int) -> str:
        texte = f"{abs(self.decimal(unites)):,.{self.decimales}f}".replace(",", " ").replace(".", ",")
        return ("−" if unites < 0 else "") + texte

    def verifier_mois(self, mois: date) -> None:
        if not self.valable[0] <= mois <= self.valable[1]:
            raise Irregularite(
                f"{self.nom} : les taux lus vont du {self.valable[0]:%d/%m/%Y} au {self.valable[1]:%d/%m/%Y}. "
                "Inscrire d'abord ceux de la période demandée"
            )

    def verifier_donnees(self, donnees: Mapping[str, float]) -> None:
        reserves = {"salaire_brut", "presence", "mois_payes", "part_du_mois", *(f"brut_{g}" for g in self.gains)}
        for k, v in donnees.items():
            if k in reserves or k not in self.loi.donnees or self.loi.donnees[k].entite != self.personne:
                raise Irregularite(f"Information inconnue pour cette paie : {k}")
            if type(v) not in (int, float, bool):
                raise Irregularite(f"{k} : un nombre est attendu, ou vrai ou faux")


def lire_regles_paie(chemin: Path | str) -> ReglesPaie:
    """Rules from a file, or from the name of one of `regles/paie`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else RACINE / "regles" / "paie" / f"{chemin}.toml"
    return construire(ReglesPaie, lire_fiche(chemin), chemin.name)


def _valeur(calcul: Calcul, nom: str) -> float:
    if nom in calcul.loi.parametres:
        if (v := calcul.loi.parametres[nom].au(calcul.jour)) is None:
            raise ValueError(f"parametres.{nom}: nothing in force on {calcul.jour}")
        return v.contenu
    return calcul.valeur(nom, "p")


def _calcul(r: ReglesPaie, donnees: Mapping[str, float], jour: date) -> Calcul:
    connues = {k: v for k, v in donnees.items() if k in r.loi.donnees}
    return Calcul(r.loi, lire_situation(r.loi, {r.personne: {"p": connues}}), jour)


def bulletin(
    r: ReglesPaie,
    mois: date,
    donnees: Mapping[str, float],
    part_du_mois: float = 1,
    cumuls: Mapping[str, float] | None = None,
    taux: str | None = None,
) -> dict:
    """The payslip of a month, as plain data. `cumuls` is what the last one of the same year gave back.

    `taux` is the person's own tax rate, in percent, as the tax office sends it. It says something of their family: keep it apart.
    """
    r.verifier_mois(mois)
    r.verifier_donnees(donnees)
    avant = dict(cumuls or {})
    du_mois = _calcul(r, {**donnees, "part_du_mois": part_du_mois}, mois)
    for c in r.conditions:
        if not _valeur(du_mois, c["regle"]):
            raise Irregularite(c["message"])

    gains = {k: r.unites(_valeur(du_mois, g.montant)) for k, g in r.gains.items()}
    brut = sum(m for k, m in gains.items() if r.gains[k].soumis)
    if brut < 0:
        raise Irregularite("Le salaire brut est négatif : étaler la retenue sur plusieurs mois")
    if r.minimum and brut < (plancher := r.unites(_valeur(du_mois, r.minimum))):
        raise Irregularite(f"{r.ecrire(brut)} {r.monnaie} brut : le minimum est de {r.ecrire(plancher)} {r.monnaie} pour ce mois")

    cumul = {"presence": part_du_mois * donnees.get("temps", 1), "mois_payes": part_du_mois, "brut": brut}
    cumul |= {f"brut_{k}": m for k, m in gains.items()}
    cumul |= {f"donnee:{k}": _valeur(du_mois, k) for k in r.cumuls}
    cumul = {k: v + avant.get(k, 0) for k, v in cumul.items()}
    annee = {k.removeprefix("donnee:"): float(r.decimal(v)) if k.startswith("brut") else v for k, v in cumul.items()}
    annee["salaire_brut"] = annee.pop("brut")
    calcul = _calcul(r, {**donnees, **annee, "part_du_mois": part_du_mois}, mois)

    lignes, agent, employeur, imposable = [], 0, 0, brut
    for x in r.lignes:
        if x.si and not _valeur(calcul, x.si):
            continue
        ligne = {"nom": x.nom, "rubrique": x.rubrique, "organisme": x.organisme, "base": None}
        if x.base:
            total = r.unites(_valeur(calcul, x.base))
            ligne["base"] = total - avant.get(f"base:{x.base}", 0)
            cumul[f"base:{x.base}"] = total
        for part, nom in (("agent", x.agent), ("employeur", x.employeur)):
            montant, t = 0, None
            if nom:
                t = Decimal(str(_valeur(calcul, nom)))
                montant = r.unites(r.decimal(ligne["base"]) * t)
            elif nom := getattr(x, f"montant_{part}"):
                total = r.unites(_valeur(calcul, nom))
                montant = total - avant.get(f"montant:{nom}", 0)
                cumul[f"montant:{nom}"] = total
            ligne |= {part: montant, f"taux_{part}": None if t is None else str((t * 100).normalize() + 0)}
        ligne["compte"] = x.compte or r.comptes["employeur"]
        if not (ligne["agent"] or ligne["employeur"]):
            continue
        lignes.append(ligne)
        agent, employeur = agent + ligne["agent"], employeur + ligne["employeur"]
        imposable += (ligne["employeur"] if x.employeur_imposable else 0) - (ligne["agent"] if x.deductible else 0)

    rembourse = sum(m for k, m in gains.items() if not r.gains[k].soumis)
    impot, personnel = 0, taux is not None
    if r.impot:
        if personnel:
            t = Decimal(taux) / 100
            if not 0 <= t < 1:
                raise Irregularite("Un taux d'impôt va de 0 à 100 %")
        elif mois < r.impot.debut:
            raise Irregularite(
                f"Taux d'impôt à indiquer : le barème par défaut n'est connu qu'à partir du {r.impot.debut:%d/%m/%Y}"
            )
        else:
            t = r.impot.taux(r.decimal(imposable))
        impot = r.unites(r.decimal(max(imposable, 0)) * t)
        taux = str((t * 100).normalize() + 0)
    cumul["imposable"] = avant.get("imposable", 0) + imposable
    cumul["impot"] = avant.get("impot", 0) + impot
    return {
        "mois": mois.isoformat(),
        "gains": [{"code": k, "nom": r.gains[k].nom, "montant": m, "compte": r.gains[k].compte} for k, m in gains.items() if m],
        "brut": brut,
        "lignes": lignes,
        "retenues": agent,
        "charges": employeur,
        "net_social": brut - agent,
        "net_avant_impot": brut - agent + rembourse,
        "imposable": imposable,
        "taux_impot": taux,
        "taux_personnel": personnel,
        "impot": impot,
        "net": brut - agent + rembourse - impot,
        "cout": brut + employeur + rembourse,
        "cumuls": cumul,
    }  # fmt: skip


def en_markdown(r: ReglesPaie, b: Mapping, employeur: str, personne: str, emploi: str) -> str:
    """The payslip as one reads it."""
    mois, e = date.fromisoformat(b["mois"]), r.ecrire

    def taux(t: str | None) -> str:
        return "" if t is None else t.replace(".", ",") + " %"

    texte = [
        f"# Bulletin de paie, {MOIS[mois.month - 1]} {mois.year}", "", f"{employeur}", "", f"{personne}, {emploi}", "",
        f"| {r.monnaie} | Base | Taux | À déduire ou à payer | Taux employeur | Part employeur |", "|---|---:|---:|---:|---:|---:|",
    ]  # fmt: skip
    soumis = {k for k, g in r.gains.items() if g.soumis}
    texte += [f"| {g['nom']} | | | {e(g['montant'])} | | |" for g in b["gains"] if g["code"] in soumis]
    texte.append(f"| **Salaire brut** | | | **{e(b['brut'])}** | | |")
    for rubrique in dict.fromkeys(x["rubrique"] for x in b["lignes"]):
        texte.append(f"| *{rubrique}* | | | | | |")
        for x in (x for x in b["lignes"] if x["rubrique"] == rubrique):
            base = "" if x["base"] is None else e(x["base"])
            parts = [e(-x["agent"]) if x["agent"] else "", e(x["employeur"]) if x["employeur"] else ""]
            texte.append(
                f"| {x['nom']} | {base} | {taux(x['taux_agent'])} | {parts[0]} | {taux(x['taux_employeur'])} | {parts[1]} |"
            )
    texte.append(f"| **Total des cotisations** | | | **{e(-b['retenues'])}** | | **{e(b['charges'])}** |")
    texte += [f"| {g['nom']} | | | {e(g['montant'])} | | |" for g in b["gains"] if g["code"] not in soumis]
    texte += ["", f"- Montant net social : {e(b['net_social'])} {r.monnaie}"]
    texte.append(f"- Net à payer avant impôt : {e(b['net_avant_impot'])} {r.monnaie}")
    if r.impot:
        origine = "taux personnel" if b["taux_personnel"] else "taux par défaut"
        texte.append(f"- {r.impot.nom} : {e(b['impot'])} {r.monnaie}, {taux(b['taux_impot'])} ({origine})")
    texte.append(f"- **Net à payer : {e(b['net'])} {r.monnaie}**")
    cumuls = f"net imposable {e(b['cumuls']['imposable'])} {r.monnaie}, impôt {e(b['cumuls']['impot'])} {r.monnaie}"
    texte.append(f"- Net imposable du mois : {e(b['imposable'])} {r.monnaie}. Depuis janvier : {cumuls}")
    texte.append(f"- Total versé par l'employeur : {e(b['cout'])} {r.monnaie}")
    return "\n".join([*texte, *(f"\n{m}" for m in r.mentions)]) + "\n"


def annuelle(r: ReglesPaie, a: Annuelle, annee: int, salaires: list[Mapping[str, float]]) -> int:
    """A tax on the payroll: `salaires` holds the data of each contract over the year."""
    membres = {f"p{i}": dict(s) for i, s in enumerate(salaires)}
    fiche = {r.personne: membres, a.entite: {"tous": {"membres": tuple(membres)}}}
    calcul = Calcul(r.loi, lire_situation(r.loi, fiche), min(date(annee, 12, 31), r.valable[1]))
    return r.unites(calcul.valeur(a.montant, "tous"))


def plafonner(jours: Decimal, arrondi: str) -> Decimal:
    """Days of leave rounded up."""
    pas = Decimal(1) if arrondi == "1" else Decimal("0.5")
    return (jours / pas).quantize(Decimal(1), ROUND_CEILING) * pas
