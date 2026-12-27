"""The worked examples that the tax and customs administrations publish, played by this module."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date

from modules.fiscalite.compte import Compte
from modules.fiscalite.douane import DISTANCE, DOUANE, Importation, Marchandise, liquider, lire_douane
from modules.fiscalite.impots import IMPOTS, lire_impot

BOFIP = "BOFiP, "
DOUANES = "douane.gouv.fr, « Petits colis : ce qui change pour vos achats en ligne »"


@dataclass(frozen=True)
class Epreuve:
    nom: str
    publie: float
    obtenu: float
    source: str
    precision: float = 0.5  # published figures are rounded to the euro

    @property
    def tenu(self) -> bool:
        return abs(self.publie - self.obtenu) < self.precision


def _tva_tardive() -> tuple[float, float]:
    c = Compte("exemple", {"tva": lire_impot(IMPOTS / "fr-tva.toml")})
    c.declarer(date(2026, 5, 20), "tva", "2026-01", {"ventes_20": 75000})
    c.payer(date(2026, 5, 20), "tva", "2026-01", 15000)
    s = c.situation("C-1", date(2026, 12, 31))
    return s.majorations, s.interets


def _rectification_tva() -> float:
    """Months of interest on a correction told on 15 April of the next year."""
    c = Compte("exemple", {"tva": lire_impot(IMPOTS / "fr-tva.toml")})
    c.declarer(date(2026, 4, 20), "tva", "2026-03", {"ventes_20": 1000})
    c.payer(date(2026, 4, 20), "tva", "2026-03", 200)
    c.proposer(date(2027, 4, 15), "tva", "2026-03", {"ventes_20": 51000}, "exemple", "exemple")
    code = c.recouvrer(date(2027, 6, 15), "R-1", "exemple")
    s = c.situation(code, date(2027, 6, 15))
    return s.interets / s.droits / c.impots["tva"].procedure.interet


def _rectifie(manquement: str) -> float:
    """Surcharges on a tax of 5,372 declared late, then corrected by 6,770. The page speaks of an income tax whose old scale is not
    here; the rule is the same for every tax, so sales are chosen to give a VAT of these amounts."""
    c = Compte("exemple", {"tva": lire_impot(IMPOTS / "fr-tva.toml")})
    c.declarer(date(2026, 5, 20), "tva", "2026-01", {"ventes_20": 26860})
    c.payer(date(2026, 5, 20), "tva", "2026-01", 5372)
    c.proposer(date(2027, 4, 15), "tva", "2026-01", {"ventes_20": 60710}, "exemple", "exemple", manquement)
    c.recouvrer(date(2027, 6, 15), "R-1", "exemple")
    return sum(s.majorations for s in c.situations(date(2027, 6, 15)))


def _plafond_reduit() -> float:
    impot = lire_impot(IMPOTS / "fr-impot-societes.toml")
    reponses = {"benefice": 100000, "chiffre_affaires": 1e6, "capital_personnes": True, "mois": 8.5}
    return impot.calculer(reponses, "2025", "benefice_reduit").montant


def _colis(*marchandises: tuple[str, float, int]) -> float:
    regles = lire_douane(DOUANE / "fr.toml")
    x = liquider(regles, Importation(date(2026, 12, 1), DISTANCE, tuple(Marchandise(p, "?", v, q) for p, v, q in marchandises)))
    return x.droits + sum(x.forfaits.values())


def epreuves() -> list[Epreuve]:
    majoration, interets = _tva_tardive()
    tardive = BOFIP + "BOI-CF-INF-10-30 : TVA de janvier déclarée et payée le 20 mai, 15 000 €"
    revenu = (
        BOFIP + "BOI-CF-INF-10-20-30-10 : déclaration tardive, puis 20 000 € de bénéfice rectifiés, montants rejoués sur une TVA"
    )
    chemise, jouet = ("610910", 20.0, 1), ("711790", 15.0, 1)
    essais: list[tuple[str, float, float | Callable[[], float], str]] = [
        ("Déclaration tardive, majoration", 1500, majoration, tardive),
        ("Déclaration tardive, intérêts de trois mois", 90, interets, tardive),
        ("Mois d'intérêts d'une rectification de TVA", 4, _rectification_tva, BOFIP + "BOI-CF-INF-10-10-20"),
        ("Rectification avec manquement délibéré, majorations", 3245, lambda: _rectifie("manquement délibéré"), revenu),
        ("Rectification de bonne foi, majorations", 1214, lambda: _rectifie("bonne foi"), revenu),
        ("Bénéfice au taux réduit pour 8,5 mois", 30104, _plafond_reduit, BOFIP + "BOI-IS-LIQ-20-20"),
        ("Colis, un T-shirt", 5, lambda: _colis(chemise), DOUANES),
        ("Colis, deux T-shirts identiques", 5, lambda: _colis(("610910", 40.0, 2)), DOUANES),
        ("Colis, un jouet", 5, lambda: _colis(jouet), DOUANES),
        ("Colis, un T-shirt et un jouet", 10, lambda: _colis(chemise, jouet), DOUANES),
    ]
    lus = [Epreuve(nom, publie, x() if callable(x) else x, source) for nom, publie, x, source in essais]
    return [replace(e, precision=0.01) if e.nom.startswith("Mois") else e for e in lus]
