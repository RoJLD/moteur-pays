"""Public debt year by year: d(t) = d(t-1) (1+r)/(1+g) - sp + af, with the average rate r built from new borrowing.

Debt issued for a year or less follows the short rate at once. Longer debt keeps its old coupons until it falls due, so
a higher market rate only reaches what is refinanced or added that year. No country is named here.
Rates and ratios are fractions (0.03 for 3 %).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Reglages:
    """What a scenario changes, compared with the pack's calibration."""

    debut: int = 0  # first year of the change in rates and growth
    taux: float = 0.0
    croissance: float = 0.0
    debut_effort: int = 0
    effort: float = 0.0  # primary effort added each year, share of GDP
    annees: int = 0  # number of years the effort grows
    multiplicateur: float = 0.0
    # The same changes year by year, added to those above. One value per projected year, or empty.
    solde_an: tuple[float, ...] = ()  # primary balance before any effect on activity, share of GDP, cumulated
    activite_an: tuple[float, ...] = ()  # GDP away from its path, as a fraction: -0.02 is 2 % lower
    croissance_an: tuple[float, ...] = ()
    prix_an: tuple[float, ...] = ()  # inflation beyond the calibration's
    taux_an: tuple[float, ...] = ()
    taux_long_an: tuple[float, ...] = ()  # added to the long rate alone: what is borrowed for more than a year
    emprunts_an: tuple[float, ...] = ()  # borrowed beyond the deficit; negative when cash reserves are spent
    reaction_taux: float = 0.0  # long rate added on new borrowing per unit of debt ratio above the starting year's
    part_indexee: float = 0.0  # share of the debt whose principal follows prices
    repercussion_prix: float = 1.0  # share of the extra inflation that new borrowing rates take up


@dataclass(frozen=True)
class Depart:
    annee: int
    pib: float
    dette: float
    interets: float
    dette_precedente: float
    part_courte: float  # share of the debt issued for a year or less
    part_refinancee: float  # share of the longer debt falling due within a year
    taux_court: float  # short rate of the last observed year
    recettes: float  # public revenue, share of GDP
    indexation: float = 0.0  # part of `interets` that prices added to indexed debt: it does not come back by itself


@dataclass(frozen=True)
class Trajectoire:
    """The pack's calibration, one value per projected year."""

    annees: tuple[int, ...]
    croissance: tuple[float, ...]
    taux_long: tuple[float, ...]
    taux_court: tuple[float, ...]
    deficit_vise: tuple[float | None, ...]
    # Borrowed beyond the deficit each year to hold assets, share of GDP: a surplus put in a pension fund repays no debt.
    placements: tuple[float, ...] = ()
    # What prices add each year to indexed debt, as a share of the whole debt at the start of the year.
    indexation: tuple[float, ...] = ()


@dataclass(frozen=True)
class Annee:
    annee: int
    pib: float
    dette: float
    interets: float
    solde_primaire: float
    croissance: float
    taux_moyen: float  # interest over last year's debt
    taux_long: float  # on new borrowing

    @property
    def ratio(self) -> float:
        return self.dette / self.pib

    @property
    def deficit(self) -> float:
        return (self.interets - self.solde_primaire) / self.pib


def ratio_suivant(d: float, r: float, g: float, sp: float, af: float) -> float:
    return d * (1 + r) / (1 + g) - sp + af


SANS_CHANGEMENT = Reglages()


def projeter(depart: Depart, t: Trajectoire, x: Reglages = SANS_CHANGEMENT) -> list[Annee]:
    """Project the debt. Without a target deficit, the primary balance stays at the last targeted year's share of GDP."""
    primaires = _soldes_primaires(depart, t)
    dette, coupons = depart.dette, _coupons_initiaux(depart)
    pib_reference, pib, sortie = depart.pib, depart.pib, []
    ratio_depart = depart.dette / depart.pib
    for i, annee in enumerate(t.annees):
        touche = annee >= x.debut
        prix = _an(x.prix_an, i)
        # Lenders look at last year's debt. The studies measure this on long rates, so short ones do not move.
        prime = x.reaction_taux * (dette / pib - ratio_depart)
        choc_taux = (x.taux if touche else 0.0) + _an(x.taux_an, i) + x.repercussion_prix * prix
        cumul = x.effort * min(max(annee - x.debut_effort + 1, 0), x.annees)

        pib_reference *= (1 + t.croissance[i] + (x.croissance if touche else 0.0) + _an(x.croissance_an, i)) * (1 + prix)
        pib_avant, pib = pib, pib_reference * (1 - x.multiplicateur * cumul + _an(x.activite_an, i))
        # Revenue follows GDP while spending is set in euros: lost activity costs its share of revenue.
        effort = cumul + _an(x.solde_an, i)
        primaire = (primaires[i] + effort) * pib_reference - depart.recettes * (pib_reference - pib)
        long, court = t.taux_long[i] + choc_taux + prime + _an(x.taux_long_an, i), t.taux_court[i] + choc_taux
        fixe, par_euro = _interets(depart, dette, coupons, long, court)
        # The principal of indexed debt rises with prices, which national accounts count as interest.
        fixe += (_an(t.indexation, i) + x.part_indexee * prix) * dette
        place = (_placements(t, i) + _an(x.emprunts_an, i)) * pib_reference
        hausse = (fixe - primaire + place) / (1 - par_euro)  # new debt pays interest, and interest adds to new debt
        interets = fixe + par_euro * hausse
        sortie.append(Annee(annee, pib, dette + hausse, interets, primaire, pib / pib_avant - 1, interets / dette, long))
        coupons = _coupons_fin(depart, dette, coupons, long, hausse)
        dette += hausse
    return sortie


def _an(serie: tuple[float, ...], i: int) -> float:
    return serie[i] if serie else 0.0


def _placements(t: Trajectoire, i: int) -> float:
    return t.placements[i] if t.placements else 0.0


def _coupons_initiaux(d: Depart) -> float:
    """Yearly interest carried by the closing long debt, once the short debt's interest and indexation are set apart."""
    moyenne = (d.dette + d.dette_precedente) / 2
    return (d.interets - d.indexation - d.taux_court * d.part_courte * moyenne) / moyenne * d.dette


def _coupons_fin(d: Depart, dette: float, coupons: float, long: float, hausse: float) -> float:
    emis = (1 - d.part_courte) * (d.part_refinancee * dette + hausse)
    return coupons * (1 - d.part_refinancee) + long * emis


def _interets(d: Depart, dette: float, coupons: float, long: float, court: float) -> tuple[float, float]:
    """The year's interest as (a, b): a + b x new debt. Borrowing is spread over the year, hence the halves."""
    fixe = court * d.part_courte * dette + (coupons + _coupons_fin(d, dette, coupons, long, 0.0)) / 2
    return fixe, (court * d.part_courte + long * (1 - d.part_courte)) / 2


def _soldes_primaires(depart: Depart, t: Trajectoire) -> list[float]:
    """Primary balances (share of GDP) that give the targeted deficits when nothing is changed."""
    dette, coupons, pib, sortie = depart.dette, _coupons_initiaux(depart), depart.pib, []
    for i, vise in enumerate(t.deficit_vise):
        pib *= 1 + t.croissance[i]
        if vise is None:
            sortie.append(sortie[-1])
            continue
        fixe, par_euro = _interets(depart, dette, coupons, t.taux_long[i], t.taux_court[i])
        fixe += _an(t.indexation, i) * dette
        hausse = (vise + _placements(t, i)) * pib
        sortie.append((fixe + par_euro * hausse) / pib - vise)
        coupons = _coupons_fin(depart, dette, coupons, t.taux_long[i], hausse)
        dette += hausse
    return sortie
