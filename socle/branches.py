"""The 38 branches of activity, what they buy from each other, and what must balance.

Amounts are in millions of the national currency, at basic prices: before taxes on products, trade margins being bought
from the trade branch. Nothing here names a country.
"""

from dataclasses import dataclass

# The 38 headings of the international classification (ISIC rev. 4, NACE rev. 2), under Insee's codes.
BRANCHES = {
    "AZ": "Agriculture, sylviculture et pêche",
    "BZ": "Industries extractives",
    "CA": "Aliments, boissons et tabac",
    "CB": "Textile, habillement et cuir",
    "CC": "Bois, papier et imprimerie",
    "CD": "Cokéfaction et raffinage",
    "CE": "Chimie",
    "CF": "Pharmacie",
    "CG": "Caoutchouc, plastique, verre et ciment",
    "CH": "Métallurgie et produits métalliques",
    "CI": "Informatique, électronique et optique",
    "CJ": "Équipements électriques",
    "CK": "Machines",
    "CL": "Matériels de transport",
    "CM": "Autres industries, réparation de machines",
    "DZ": "Électricité et gaz",
    "EZ": "Eau et déchets",
    "FZ": "Construction",
    "GZ": "Commerce et réparation automobile",
    "HZ": "Transports et entreposage",
    "IZ": "Hôtels et restaurants",
    "JA": "Édition et audiovisuel",
    "JB": "Télécommunications",
    "JC": "Informatique et services d'information",
    "KZ": "Banque et assurance",
    "LZ": "Immobilier",
    "MA": "Conseil, droit, comptabilité, ingénierie",
    "MB": "Recherche et développement",
    "MC": "Publicité, design, vétérinaires",
    "NZ": "Services administratifs et de soutien",
    "OZ": "Administration publique et défense",
    "PZ": "Enseignement",
    "QA": "Santé",
    "QB": "Hébergement médico-social et action sociale",
    "RZ": "Arts, spectacles et loisirs",
    "SZ": "Autres services",
    "TZ": "Ménages employeurs",
    "UZ": "Organisations extraterritoriales",
}
HORS_BRANCHE = "XX"  # imports that no branch makes: second-hand goods, purchases abroad
USAGES = {
    "menages": "Consommation des ménages",
    "administrations": "Consommation des administrations",
    "investissement": "Investissement et stocks",
    "exportations": "Exportations",
}


@dataclass(frozen=True)
class CompteBranche:
    """What a branch's output is made of: inputs at the price paid, then value added."""

    production: float
    achats: float  # intermediate consumption at purchasers' prices, taxes on products included
    valeur_ajoutee: float
    salaires: float  # with employers' contributions


@dataclass(frozen=True)
class TableauBranches:
    """One year of a country. A product bears the code of the branch that mainly makes it."""

    annee: int
    comptes: dict[str, CompteBranche]
    ventes: dict[str, dict[str, float]]  # ventes[supplying branch][buying branch], made in the country
    # Sold but found in no customer's purchases: second-hand goods, and carriage of imports, already in the imports' price.
    autres_ventes: dict[str, float]
    achats_importes: dict[str, dict[str, float]]  # achats_importes[product][buying branch]
    demande: dict[str, dict[str, float]]  # demande[use][supplying branch], made in the country
    demande_importee: dict[str, dict[str, float]]  # demande_importee[use][product]
    demande_prix_payes: dict[str, float]  # each use at purchasers' prices, taxes on products included

    def taxes_sur_achats(self, branche: str) -> float:
        """What a branch pays minus what suppliers receive: taxes less subsidies, and second-hand goods where kept apart."""
        recu = sum(v[branche] for v in self.ventes.values()) + sum(v[branche] for v in self.achats_importes.values())
        return self.comptes[branche].achats - recu

    def taxes_sur_demande(self, usage: str) -> float:
        recu = sum(self.demande[usage].values()) + sum(self.demande_importee[usage].values())
        return self.demande_prix_payes[usage] - recu

    @property
    def valeur_ajoutee(self) -> float:
        return sum(c.valeur_ajoutee for c in self.comptes.values())


def erreurs_de_comptes(t: TableauBranches) -> dict[str, float]:
    """Output minus purchases minus value added, by branch: zero up to rounding."""
    return {b: c.production - c.achats - c.valeur_ajoutee for b, c in t.comptes.items()}


def erreurs_de_debouches(t: TableauBranches) -> dict[str, float]:
    """What a branch makes, minus what its customers buy from it."""
    vendu = {b: sum(t.ventes[b].values()) + sum(d[b] for d in t.demande.values()) + t.autres_ventes[b] for b in t.comptes}
    return {b: c.production - vendu[b] for b, c in t.comptes.items()}
