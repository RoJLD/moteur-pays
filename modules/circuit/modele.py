"""The five sectors as one circuit: what one pays, another receives. Activity comes out of it, it is not typed in.

Everything is a departure from the country's baseline. Volumes, prices and employment are in %, amounts in points of the
baseline's GDP. Demand leads at first; wages and prices then catch up, and foreign trade brings activity back.
There is no central bank here: interest rates do not move, as for one country among others in a monetary union.
"""

from dataclasses import dataclass, field, replace

PRECISION = 1e-9
ESSAIS = 5000
AMORTI = 0.5  # each round moves activity half way, so that the year settles
ACHATS = ("consommation", "logements neufs")
SUIVIS = ("pib", "emploi", "consommation", "investissement", "salaires", "prix", "exportations")
SECTEURS = {"S1M": "ménages", "S11": "entreprises", "S12": "banques", "S13": "administrations", "RDM": "reste du monde"}
MESURES = {
    "fonctionnement": "Fonctionnement des services publics",
    "investissement": "Investissement public",
    "prestations": "Prestations aux ménages",
    "impot_menages": "Baisse d'impôt des ménages",
    "cotisations_employeurs": "Baisse de cotisations des employeurs",
    "tva": "Baisse de TVA",
    "impot_societes": "Baisse d'impôt sur les sociétés",
}


def nommer(mesure: str, montant: float) -> str:
    """The measure as it is done: money taken back turns a cut into a rise."""
    nom = MESURES[mesure]
    if montant >= 0:
        return nom
    return nom.replace("Baisse", "Hausse") if nom.startswith("Baisse") else f"{nom}, en moins"


@dataclass(frozen=True)
class Comportements:
    """How each one reacts. Long-run responses come from published studies, speeds are fitted: see hypotheses/circuit.toml."""

    # Long-run responses
    revenu_consommation: float
    chomage_consommation: float  # consumption lost, in %, per point of unemployment when it rises
    activite_investissement: float
    accelerateur: float  # extra investment, in %, when activity grows by 1 % in the year
    cout_investissement: float  # investment lost, in %, when capital costs firms 1 % more
    substitution: float  # jobs lost, in %, when labour costs firms 1 % more
    chomage_salaires: float  # real wage lost, in %, per point of unemployment
    impot_salaires: float  # gross wage given up in the end, in %, when tax on what households earn is 1 point of GDP lower
    prix_exportations: float
    prix_importations: float
    productivite_prix: float  # share of a passing gain in productivity that firms give back in their prices
    prix_etranger: float  # share of export prices set by foreign competitors
    retour_au_travail: float  # share of new jobs that lowers unemployment, the rest being people who were not looking
    # Share of the way covered in a year
    vitesse_consommation: float
    vitesse_investissement: float
    vitesse_emploi: float
    vitesse_salaires: float
    vitesse_indexation: float  # share of the gap between consumer and producer prices that wages stop following
    vitesse_impot: float  # wages, towards what a change in the tax on them brings
    vitesse_prix: float
    vitesse_tva: float  # share of a VAT change found in prices the first year; the rest follows costs
    vitesse_commerce: float
    # Only the quarterly circuit sets these two: within a year, homes and firms do not move at the same pace.
    vitesse_logement: float | None = None  # homes follow vitesse_investissement when it is left out
    part_accelerateur: float = 1.0  # share of the accelerator's orders still waiting that is spent in the period


@dataclass(frozen=True)
class Economie:
    """The baseline, in shares of GDP. A use's `importe` and `taxe` are what it contains of imports and of taxes on products."""

    pays: str
    annee: int
    uses: dict[str, float]  # menages, logement, entreprises, administrations, equipement (public investment), exportations
    importe: dict[str, float]
    taxe: dict[str, float]
    remunerations: float  # paid by employers, contributions included
    cotisations_employeurs: float
    prelevements_menages: float  # income tax and employees' contributions
    impot_societes: float
    prestations: float  # cash benefits
    revenu_menages: float  # disposable
    indemnisation: float  # unemployment benefits, points of GDP per point of unemployment

    @property
    def importations(self) -> float:
        return sum(self.importe[u] * v for u, v in self.uses.items())

    @property
    def taxes_produits(self) -> float:
        return sum(self.taxe[u] * v for u, v in self.uses.items())

    @property
    def salaires_bruts(self) -> float:
        return self.remunerations - self.cotisations_employeurs

    @property
    def autres_revenus(self) -> float:
        """What households earn besides wages and benefits: self-employment, rents, dividends."""
        return self.revenu_menages + self.prelevements_menages - self.prestations - self.salaires_bruts

    @property
    def taux_menages(self) -> float:
        return self.prelevements_menages / (self.salaires_bruts + self.autres_revenus)

    @property
    def profits(self) -> float:
        """Before corporate tax, once wages, taxes on products and what goes to households are paid."""
        return 1 - self.taxes_produits - self.remunerations - self.autres_revenus


@dataclass(frozen=True)
class Rencherissement:
    """Energy that costs more, in points of GDP before any reaction: see energie.py. Quantities do not answer its price."""

    usages: dict[str, float]  # what each use pays more once sellers have passed it on, VAT included
    facture: float = 0.0  # paid abroad for the same imports
    taxe: float = 0.0  # paid to government on emissions
    tva: float = 0.0


@dataclass(frozen=True)
class Etat:
    """One year, as departures from the baseline."""

    pib: float = 0.0  # volume, %
    emploi: float = 0.0
    chomage: float = 0.0  # points
    consommation: float = 0.0
    investissement: float = 0.0  # firms'
    logement: float = 0.0
    exportations: float = 0.0
    importations: float = 0.0
    salaires: float = 0.0
    prix: float = 0.0  # of what is made in the country
    prix_consommation: float = 0.0
    indexation: float = 0.0  # gap between consumer and producer prices that wages still follow
    salaires_impot: float = 0.0  # part of `salaires` that follows the tax households pay on them
    prix_tva: float = 0.0  # part of a VAT change already in prices
    energie_repercutee: float = 0.0  # share of dearer energy already in prices
    competitivite: float = 0.0  # export prices, as buyers abroad have come to feel them
    substitution_importations: float = 0.0
    commandes: float = 0.0  # investment that past growth called for and that is not spent yet, in %
    pib_valeur: float = 0.0
    soldes: dict[str, float] = field(default_factory=lambda: dict.fromkeys(SECTEURS, 0.0))
    patrimoine: dict[str, float] = field(default_factory=lambda: dict.fromkeys(SECTEURS, 0.0))
    interets: dict[str, float] = field(default_factory=lambda: dict.fromkeys(SECTEURS, 0.0))
    flux: tuple[tuple[str, str, str, float], ...] = ()  # (payer, receiver, what, points of GDP)

    @property
    def solde_public(self) -> float:
        """Before the interest on what is borrowed or repaid."""
        return self.soldes["S13"] - self.interets["S13"]


REPOS = Etat()


def _vers(depuis: float, cible: float, vitesse: float) -> float:
    return depuis + vitesse * (cible - depuis)


def annee_suivante(
    eco: Economie,
    c: Comportements,
    avant: Etat,
    m: dict[str, float],
    taux: float = 0.0,
    energie: Rencherissement | None = None,
) -> Etat:
    """`m`: the measures in force, in points of GDP before any reaction. A positive one costs the public purse."""
    tva = _vers(avant.prix_tva, -m["tva"] / eco.uses["menages"], c.vitesse_tva)
    # Sellers pay dearer energy at once and pass it on at the pace of VAT: until then their profits bear it.
    repercutee = _vers(avant.energie_repercutee, 1.0, c.vitesse_tva) if energie else 0.0
    hausse = {u: repercutee * x for u, x in energie.usages.items()} if energie else {}
    cotisations = -m["cotisations_employeurs"] / eco.remunerations  # % of labour cost
    capital = -m["impot_societes"] / eco.profits  # % of what capital earns before tax
    # Employees bargain over what is left after tax: a cut is slowly shared with employers.
    impot = _vers(avant.salaires_impot, -c.impot_salaires * m["impot_menages"], c.vitesse_impot)
    e = avant
    for _ in range(ESSAIS):
        chomage = -c.retour_au_travail * e.emploi
        productivite = e.pib - e.emploi
        # A rise in consumer prices alone, VAT for one, lifts wages at first; in the end they follow what firms sell.
        nouvel_ecart = (e.prix_consommation - e.prix) - (avant.prix_consommation - avant.prix)
        indexation = (1 - c.vitesse_indexation) * (avant.indexation + nouvel_ecart)
        cible = e.prix + indexation + productivite - c.chomage_salaires * chomage
        salaires = _vers(avant.salaires - avant.salaires_impot, cible, c.vitesse_salaires) + impot
        cout = salaires + cotisations
        prix = _vers(avant.prix, cout - c.productivite_prix * productivite, c.vitesse_prix)
        prix_uses = {u: (1 - eco.importe[u]) * prix for u in eco.uses}  # only the price of imported energy moves
        for u, x in hausse.items():
            prix_uses[u] += x / eco.uses[u]
        prix_uses["menages"] += tva
        prix_uses["exportations"] *= 1 - c.prix_etranger
        emploi = _vers(avant.emploi, e.pib - c.substitution * (cout - prix), c.vitesse_emploi)

        flux = _flux(eco, m, e, emploi, chomage, salaires, prix, prix_uses, energie, repercutee)
        revenu = sum(x if vers == "S1M" else -x for de, vers, quoi, x in flux if "S1M" in (de, vers) and quoi not in ACHATS)
        reel = revenu / eco.revenu_menages - prix_uses["menages"]
        consommation = _vers(avant.consommation, c.revenu_consommation * reel, c.vitesse_consommation)
        consommation -= c.chomage_consommation * (chomage - avant.chomage)
        logement = _vers(avant.logement, reel, c.vitesse_investissement if c.vitesse_logement is None else c.vitesse_logement)
        cible = c.activite_investissement * e.pib - c.cout_investissement * capital
        commandes = avant.commandes + c.accelerateur * (e.pib - avant.pib)
        investissement = _vers(avant.investissement, cible, c.vitesse_investissement) + c.part_accelerateur * commandes
        competitivite = _vers(avant.competitivite, prix_uses["exportations"], c.vitesse_commerce)
        substitution = _vers(avant.substitution_importations, c.prix_importations * prix, c.vitesse_commerce)
        e2 = replace(
            e,
            emploi=emploi,
            chomage=chomage,
            consommation=consommation,
            investissement=investissement,
            logement=logement,
            exportations=-c.prix_exportations * competitivite,
            salaires=salaires,
            prix=prix,
            prix_consommation=prix_uses["menages"],
            indexation=indexation,
            salaires_impot=impot,
            prix_tva=tva,
            energie_repercutee=repercutee,
            competitivite=competitivite,
            substitution_importations=substitution,
            commandes=(1 - c.part_accelerateur) * commandes,
            flux=flux,
        )
        volumes = _volumes(eco, m, e2)
        importe = sum(eco.importe[u] * v for u, v in volumes.items()) + eco.importations * substitution
        pib = sum(volumes.values()) - importe
        e2 = replace(e2, pib=e.pib + AMORTI * (pib - e.pib), importations=importe / eco.importations)
        ecart = max(abs(getattr(e, x) - getattr(e2, x)) for x in SUIVIS)
        e = e2
        if ecart < PRECISION:
            break
    else:
        raise RuntimeError("the year does not settle: the behaviours amplify each other")
    interets = {s: taux * p for s, p in avant.patrimoine.items()}
    par_banques = tuple(("S12", s, "intérêts", x) for s, x in interets.items() if s != "S12")
    flux = _flux(eco, m, e, e.emploi, e.chomage, e.salaires, e.prix, prix_uses, energie, repercutee) + par_banques
    soldes = {s: sum(x for _, v, _, x in flux if v == s) - sum(x for d, _, _, x in flux if d == s) for s in avant.soldes}
    return replace(
        e,
        flux=flux,
        soldes=soldes,
        interets=interets,
        patrimoine={s: avant.patrimoine[s] + x for s, x in soldes.items()},
        pib_valeur=sum(_volumes(eco, m, e)[u] + eco.uses[u] * prix_uses[u] for u in eco.uses)
        - eco.importations * e.importations
        - (energie.facture if energie else 0.0),
    )


def _volumes(eco: Economie, m: dict[str, float], e: Etat) -> dict[str, float]:
    """What each use buys more of, in points of GDP."""
    return {
        "menages": eco.uses["menages"] * e.consommation,
        "logement": eco.uses["logement"] * e.logement,
        "entreprises": eco.uses["entreprises"] * e.investissement,
        "administrations": m["fonctionnement"],
        "equipement": m["investissement"],
        "exportations": eco.uses["exportations"] * e.exportations,
    }


def _flux(
    eco, m, e: Etat, emploi, chomage, salaires, prix, prix_uses, energie=None, repercutee=0.0
) -> tuple[tuple[str, str, str, float], ...]:
    """Who pays what to whom. Producers sell everything, public services included, and pay wages, taxes and imports.

    What firms invest is bought from other firms, so it leaves no flow of its own. Its imports and wages are in the others.
    """
    volumes = _volumes(eco, m, e)
    valeur = {u: volumes[u] + eco.uses[u] * prix_uses[u] for u in eco.uses}
    importe = sum(eco.importe[u] * v for u, v in volumes.items()) + eco.importations * e.substitution_importations
    en = energie or Rencherissement({})
    importe += en.facture
    masse, activite = salaires + emploi, e.pib + prix
    taxes = sum(eco.taxe[u] * v for u, v in valeur.items()) - m["tva"]
    # A duty is so much a litre: on dearer energy, only VAT rises, and it is counted apart.
    taxes += repercutee * (en.tva - sum(eco.taxe[u] * x for u, x in en.usages.items()))
    bruts, autres = eco.salaires_bruts * masse, eco.autres_revenus * activite
    cotisations = eco.cotisations_employeurs * masse - m["cotisations_employeurs"]
    profits = sum(valeur.values()) - importe - taxes - en.taxe - bruts - cotisations - autres
    taxe = (("S11", "S13", "taxe carbone", en.taxe),) if en.taxe else ()
    return (
        ("S1M", "S11", "consommation", valeur["menages"]),
        ("S1M", "S11", "logements neufs", valeur["logement"]),
        ("S13", "S11", "services publics", valeur["administrations"]),
        ("S13", "S11", "investissement public", valeur["equipement"]),
        ("RDM", "S11", "exportations", valeur["exportations"]),
        ("S11", "RDM", "importations", importe),
        ("S11", "S13", "taxes sur les produits", taxes),
        ("S11", "S1M", "salaires bruts", bruts),
        ("S11", "S13", "cotisations des employeurs", cotisations),
        ("S11", "S1M", "autres revenus", autres),
        ("S11", "S13", "impôt sur les sociétés", eco.impot_societes / eco.profits * profits - m["impot_societes"]),
        ("S13", "S1M", "prestations", eco.prestations * prix_uses["menages"] + eco.indemnisation * chomage + m["prestations"]),
        ("S1M", "S13", "impôts et cotisations des ménages", eco.taux_menages * (bruts + autres) - m["impot_menages"]),
        *taxe,
    )


def simuler(
    eco: Economie,
    c: Comportements,
    mesures: dict[str, tuple[float, ...]],
    annees: int,
    taux: float = 0.0,
    energie: Rencherissement | None = None,
) -> list[Etat]:
    """`mesures`: points of GDP each year, cumulated; the last value holds. `energie` costs more from the first year, for good."""
    if inconnues := set(mesures) - set(MESURES):
        raise ValueError(f"unknown measures: {', '.join(sorted(inconnues))}, choose among {', '.join(MESURES)}")
    etat, sortie = REPOS, []
    for i in range(annees):
        etat = annee_suivante(eco, c, etat, {k: _an(mesures.get(k, ()), i) for k in MESURES}, taux, energie)
        sortie.append(etat)
    return sortie


def _an(serie: tuple[float, ...], i: int) -> float:
    return serie[min(i, len(serie) - 1)] if serie else 0.0
