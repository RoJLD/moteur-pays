"""Read a scenario file, run it under every multiplier, and say what it gives."""

import tomllib
from dataclasses import dataclass, replace
from importlib import import_module
from pathlib import Path
from types import ModuleType

from modules.dette_publique.dynamique import Annee, Depart, Reglages, Trajectoire, projeter
from modules.dette_publique.parametres import ORIGINE, Parametres
from socle.comptes import AnneeAPU

RACINE = Path(__file__).parents[2]
AVOIRS = {"depots_gardes": "F2", "prets_gardes": "F4"}  # settings of [placements], and the instrument each one keeps


@dataclass(frozen=True)
class Resultat:
    nom: str
    hypothese: str
    reglages: Reglages
    reference: list[Annee]
    par_multiplicateur: dict[str, list[Annee]]


@dataclass(frozen=True)
class Marche:
    """The path with nothing changed, had the State kept borrowing at the latest rate seen on the market."""

    mois: str  # of that rate, "2026-11"
    taux: float
    des: int  # first year it replaces the assumption
    trajectoire: Trajectoire


def multiplicateurs() -> dict:
    return tomllib.loads((RACINE / "hypotheses" / "multiplicateurs.toml").read_text(encoding="utf-8"))


def charger_pack(nom: str) -> ModuleType:
    return import_module(f"packs.{nom}.pack")


def avoirs(nom_pack: str, instrument: str) -> dict[int, float]:
    """What the government holds in deposits (F2) or has lent (F4) each year, share of GDP."""
    pack = charger_pack(nom_pack)
    if hasattr(pack, "avoirs"):  # a pack without sector accounts reads it elsewhere
        return pack.avoirs(instrument)
    c = pack.charger()
    return {a: x["S13"][instrument][0] / c.apu[a].pib for a, x in c.stocks.items() if a in c.apu}


@dataclass(frozen=True)
class CheminFMI:
    """The IMF's own figures for a country, past and projected, by year and as shares of GDP."""

    dette: dict[int, float]
    deficit: dict[int, float]
    croissance: dict[int, float]

    def hors_deficit(self) -> dict[int, float]:
        """What its debt gains that neither its deficit nor its growth explains."""
        d, g = self.dette, self.croissance
        return {a: d[a] - d[a - 1] / (1 + g[a]) - self.deficit[a] for a in d if a - 1 in d and a in g and a in self.deficit}


def chemin_fmi(nom_pack: str) -> CheminFMI | None:
    """None for a pack that does not take its deficits from the IMF."""
    pack = charger_pack(nom_pack)
    p = getattr(pack, "OCDE", pack.PACK)
    if "fmi" not in p.manifeste():
        return None
    dette, solde, dollars, taux = (p._serie("fmi", MEASURE=m) for m in ("GGXWDG_NGDP", "GGXCNL_NGDP", "PPPGDP", "PPPEX"))
    pib = {a: v * taux[a] for a, v in dollars.items() if a in taux}
    return CheminFMI(
        {a: v / 100 for a, v in dette.items()},
        {a: -v / 100 for a, v in solde.items()},
        {a: v / pib[a - 1] - 1 for a, v in pib.items() if a - 1 in pib},
    )


def pour_essai(parts: dict[str, dict[int, float]]) -> dict[str, dict[int, float]]:
    """Each holding alone, then all of them at once."""
    communs = set.intersection(*(set(x) for x in parts.values()))
    return parts | {"les_deux": {a: sum(x[a] for x in parts.values()) for a in communs}}


def passe(nom_pack: str) -> dict[int, AnneeAPU]:
    """Past accounts with the balances the projection's deficits continue: the IMF's, but for France.

    They differ in the United States, where the OECD's deficit was up to a point of GDP larger until 2021. Tried on the
    OECD's, an assumption that serves the IMF's deficits would be judged on others.
    """
    pack = charger_pack(nom_pack)
    apu, fmi = pack.charger(pack.PERIMETRES[0]).apu, chemin_fmi(nom_pack)
    if fmi is None:
        return apu
    return {a: replace(x, solde=-fmi.deficit[a] * x.pib) if a in fmi.deficit else x for a, x in apu.items()}


def emprunts_du_plan(plan: dict) -> dict[int, float]:
    """What a government plans to borrow beyond its deficit each year, in millions, from the three lines it publishes.

    Its debt rises by the deficit without social security, `deficit_hors_social`, by whatever else it borrows for. The
    surplus of social security lowers the total deficit but repays no debt: it is invested. So what is borrowed beyond the
    total deficit is the rise of the debt, less the first deficit, plus that surplus, kept at its last amount.
    """

    def annuel(nom: str) -> dict[int, float]:
        return {int(a): v * 1e3 for a, v in plan[nom].items() if a.isdigit()}

    dette, deficit, social = annuel("dette"), annuel("deficit_hors_social"), annuel("excedent_social")
    return {a: dette[a] - dette[a - 1] - deficit[a] + social[max(x for x in social if x <= a)] for a in deficit if a - 1 in dette}


def pour_garder(part: float, croissance: float) -> float:
    """What must be added in a year, share of GDP, for a holding to stay `part` of a GDP that grows."""
    return part * croissance / (1 + croissance)


def base(nom_pack: str, fin: int | None = None, p: Parametres = ORIGINE) -> tuple[Depart, Trajectoire]:
    """The pack's starting point and calibration; `fin` extends the projection, its last values held.

    `p` picks the definition of debt and replaces assumptions.
    """
    pack = charger_pack(nom_pack)
    perimetre = p.perimetre_de(pack)
    c, k = pack.charger(perimetre), p.calibrage(nom_pack, pack)
    annees = tuple(range(k["projection"]["premiere_annee"], (fin or k["projection"]["derniere_annee"]) + 1))
    a = annees[0] - 1

    def serie(nom: str) -> tuple[float, ...]:
        """One value per year: the year's own, else the last one given before it, else the first one given."""
        connus = {int(x): v / 100 for x, v in k[nom].items() if x.isdigit()}
        return tuple(connus[max((c for c in connus if c <= x), default=min(connus))] for x in annees)

    def placements() -> tuple[float, ...]:
        """Amounts written year by year, plus what keeps the weight of deposits and loans in the economy (`..._gardes`, in %).

        With `plan`, the years a government's own plan covers take what it says and nothing else.
        """
        x = k.get("placements", {})
        croissance = serie("croissance_nominale")
        total = list(serie("placements")) if any(c.isdigit() for c in x) else [0.0] * len(annees)
        for cle, instrument in AVOIRS.items():
            if x.get(cle):
                connus = avoirs(nom_pack, instrument)
                part = x[cle] / 100 * connus[max(connus)]
                total = [y + pour_garder(part, g) for y, g in zip(total, croissance, strict=True)]
        if x.get("plan"):
            prevus, pib = emprunts_du_plan(pack.toml("plan_budgetaire.toml")), c.apu[a].pib
            for i, annee in enumerate(annees):
                pib *= 1 + croissance[i]
                if annee in prevus:
                    total[i] = prevus[annee] / pib
        return tuple(total) if x else ()

    indexee = k["prix_indexation"]["part_indexee"] / 100 if "prix_indexation" in k else 0.0
    vise = {int(x): v / 100 for x, v in k["deficit_vise"].items() if x.isdigit()}
    depart = Depart(
        a, c.apu[a].pib, c.apu[a].dette, c.apu[a].interets, c.apu[a - 1].dette,
        *pack.maturites(a, perimetre), k["taux_court"].get(str(a), pack.toml("calibrage.toml")["taux_court"][str(a)]) / 100, c.apu[a].recettes / c.apu[a].pib,
        indexee * k["prix_indexation"][str(a)] / 100 * c.apu[a - 1].dette if indexee else 0.0,
    )  # fmt: skip
    trajectoire = Trajectoire(
        annees,
        serie("croissance_nominale"),
        serie("taux_long"),
        serie("taux_court"),
        tuple(vise.get(x) for x in annees),
        placements(),
        tuple(indexee * x for x in serie("prix_indexation")) if indexee else (),
    )
    return depart, trajectoire


def au_taux_du_marche(nom_pack: str, fin: int | None = None, p: Parametres = ORIGINE) -> Marche | None:
    """The baseline at the latest monthly ten-year rate, for a pack whose long rate is an assumption (`marche_des`).

    Targeted deficits are met all the same: only the years after them carry the dearer borrowing. The rate comes from the
    extract, so that each refresh moves it and the reference stays.
    """
    pack = charger_pack(nom_pack)
    des = p.calibrage(nom_pack, pack)["taux_long"].get("marche_des")
    if des is None:
        return None
    dernier = max((x for x in pack.lire("taux") if x["valeur"] is not None), key=lambda x: x["periode"])
    taux = dernier["valeur"] / 100
    t = base(nom_pack, fin, p)[1]
    longs = tuple(taux if a >= des else x for a, x in zip(t.annees, t.taux_long, strict=True))
    return Marche(dernier["periode"], taux, des, replace(t, taux_long=longs))


def lire_reglages(choc: dict) -> Reglages:
    inconnus = set(choc) - {"debut", "taux", "croissance", "debut_effort", "effort", "annees"}
    if inconnus:
        raise ValueError(f"unknown settings: {', '.join(sorted(inconnus))}")
    if ({"taux", "croissance"} & set(choc)) and "debut" not in choc:
        raise ValueError("a change in rates or growth needs its first year, `debut`")
    if len({"debut_effort", "effort", "annees"} & set(choc)) not in (0, 3):
        raise ValueError("`debut_effort`, `effort` and `annees` go together")
    return Reglages(
        debut=choc.get("debut", 0),
        taux=choc.get("taux", 0.0) / 100,
        croissance=choc.get("croissance", 0.0) / 100,
        debut_effort=choc.get("debut_effort", 0),
        effort=choc.get("effort", 0.0) / 100,
        annees=choc.get("annees", 0),
    )


def lancer(chemin: Path, nom_pack: str | None = None, p: Parametres = ORIGINE) -> Resultat:
    """Run a scenario file on its own country, or on `nom_pack` to compare."""
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if not fiche.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    depart, trajectoire = base(nom_pack or fiche["pack"], p=p)
    reglages = lire_reglages(fiche.get("choc", {}))
    return Resultat(
        fiche["nom"],
        fiche["hypothese"],
        reglages,
        projeter(depart, trajectoire),
        {
            nom: projeter(depart, trajectoire, replace(reglages, multiplicateur=m["valeur"]))
            for nom, m in multiplicateurs().items()
        },
    )
