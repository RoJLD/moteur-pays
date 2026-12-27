"""Calculations from the published rules, for a business, a farm, a home, a school, care or an event of life.

Nothing typed here is kept: each answer goes from the form to the rules and back to the page. The rules are French, in `regles/`.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from functools import cache

from app.html import duree, jour
from app.saisie import lire_montant
from modules.agriculture.campagne import Aide, lire_campagne
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.demarches.droit import Examen
from modules.demarches.guichet import Guichet, au_plus_tot, lire_guichet, preparer
from modules.dette_publique.scenarios import RACINE
from modules.ecole.affectation import Voeu, affecter, lire_affectation
from modules.ecole.bourse import Bourse, lire_bourse
from modules.ecole.examen import SUR, lire_examen, noter
from modules.energie.cheque import Cheque, lire_cheque
from modules.energie.facture import facturer, lire_tarif
from modules.energie.impaye import calendrier, lire_impaye, permis
from modules.entreprises.concurrence import Partie, limite, lire_concurrence, seuils_franchis
from modules.entreprises.inspection import AMENDE, AVERTISSEMENT, Controle, Sanction, lire_inspection
from modules.entreprises.propriete import Titre, lire_propriete
from modules.entreprises.statistique import Secret, tableau
from modules.registres.champs import CHOIX, DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite
from modules.sante.arret import Arret, lire_arret
from modules.sante.remboursement import Assure, Compte, Soin, lire_remboursement
from modules.vie_civile.elections import attribuer, lire_election
from modules.vie_civile.titres import demander, lire_titres

REGLES = RACINE / "regles"
ENTREPRISES, CAMPAGNE, CHEZ_SOI, VIE, ECOLE, SANTE = (
    "Entreprises",
    "Agriculture",
    "Énergie",
    "Vie civile",
    "École",
    "Santé",
)
THEMES = (ENTREPRISES, CAMPAGNE, CHEZ_SOI, VIE, ECOLE, SANTE)
QUI = "calcul"  # who answers in a file that lives only for the time of a calculation


@dataclass
class Resultat:
    phrases: list[str] = field(default_factory=list)
    tableaux: list[tuple[str, list[str], list[list[str]]]] = field(default_factory=list)  # title, headings, lines
    a_savoir: list[str] = field(default_factory=list)
    etapes: list[tuple[str, str, str]] = field(default_factory=list)  # what, what to know of it, and the small print


@dataclass(frozen=True)
class Calcul:
    titre: str
    theme: str
    aide: str
    champs: Callable[[], tuple[Champ, ...]]
    faire: Callable[[dict, date], Resultat]
    source: Callable[[], str]
    limites: tuple[str, ...] = ()


CALCULS: dict[str, Calcul] = {}
_lu = cache(lambda lire, chemin: lire(chemin))


def _regle(lire: Callable, dossier: str, nom: str):
    """A file of rules, read once."""
    return _lu(lire, REGLES / dossier / f"{nom}.toml")


def euros(n: float) -> str:
    return f"{lire_montant(n)}\u00a0€"


def _part(x: Fraction) -> str:
    return f"{float(x):.0%}".replace("%", "\u00a0%")


def _calcul(code: str, titre: str, theme: str, aide: str, regles: Callable, champs: Callable, limites: tuple[str, ...] = ()):
    def noter_(faire: Callable[[dict, date], Resultat]):
        CALCULS[code] = Calcul(titre, theme, aide, champs, faire, lambda: regles().source, limites)
        return faire

    return noter_


def _entier(v: dict, code: str, nom: str, defaut: int = 0) -> int:
    n = v.get(code, defaut)
    if n != int(n):
        raise Irregularite(f"« {nom} » est un nombre entier")
    return int(n)


# --- One desk for an event


def _etapes(g: Guichet, reponses: dict, evenement: date) -> Resultat:
    r = Resultat(a_savoir=list(g.non_couvert))
    for x in preparer(g, reponses, evenement):
        f = x.formalite
        quand = f"À finir le {jour(x.finir)} au plus tard" if f.avant or f.apres or f.duree else "Dès que possible"
        if f.duree:
            quand += f", donc à commencer le {jour(x.commencer)}"
        prix = "" if f.cout is None else " Gratuit." if not f.cout else f" Prix : {euros(f.cout)}."
        fin = f". Valable {duree(f.valide)}" if f.valide else ""
        r.etapes.append((f.nom, f"{f.aupres}. {quand}.{prix}", f"{f.source}{fin}"))
    if not r.etapes:
        r.phrases.append("Avec ces réponses, aucune démarche de cette liste n'est à faire.")
    return r


def _guichet(code: str, titre: str, theme: str, dossier: str, nom: str, jour_: str, aide: str) -> None:
    def lire() -> Guichet:
        return _regle(lire_guichet, dossier, nom)

    @_calcul(code, titre, theme, aide, lire, lambda: (*lire().questions, Champ("jour", jour_, DATE)))
    def faire(v: dict, aujourdhui: date) -> Resultat:
        return _etapes(lire(), {k: x for k, x in v.items() if k != "jour"}, v["jour"])


def _ouvrir() -> Guichet:
    return _regle(lire_guichet, "entreprises", "fr-ouvrir")


@_calcul(
    "ouvrir",
    "Ouvrir une entreprise",
    ENTREPRISES,
    "Ce qu'il faut faire avant d'ouvrir, chez qui, et le premier jour possible.",
    _ouvrir,
    lambda: (
        *_ouvrir().questions,
        Champ("jour", "Jour d'ouverture souhaité", DATE, obligatoire=False, raison="Laissez vide pour le premier jour possible"),
    ),
    ("Les durées sont notre estimation, sauf celle de la formation.",),
)
def _faire_ouvrir(v: dict, aujourdhui: date) -> Resultat:
    reponses = {k: x for k, x in v.items() if k != "jour"}
    tot = au_plus_tot(_ouvrir(), reponses, aujourdhui)
    r = _etapes(_ouvrir(), reponses, v.get("jour", tot))
    r.phrases.insert(0, f"En commençant aujourd'hui, vous pourriez ouvrir le {jour(tot)}.")
    if v.get("jour", tot) < tot:
        r.phrases.append(f"Le {jour(v['jour'])} est trop tôt : des démarches devraient déjà être commencées.")
    return r


_guichet("naissance", "Un enfant naît", VIE, "vie_civile", "fr-naissance", "Jour de la naissance", "Qui prévenir, et jusqu'à quand.")  # fmt: skip
_guichet("demenagement", "Déménager", VIE, "vie_civile", "fr-demenagement", "Jour du déménagement", "Ce qui se fait avant, et ce qui se fait après.")  # fmt: skip
_guichet("deces", "Un proche est mort", VIE, "vie_civile", "fr-deces", "Jour du décès", "Ce qui presse, et ce qui peut attendre.")  # fmt: skip


# --- Businesses


def _concurrence():
    return _regle(lire_concurrence, "entreprises", "fr-concentrations")


@_calcul(
    "fusion",
    "Racheter ou fusionner des entreprises",
    ENTREPRISES,
    "Faut-il prévenir l'Autorité de la concurrence avant, et quand répond-elle au plus tard ?",
    _concurrence,
    lambda: (
        Champ("jour", "Jour de l'opération", DATE),
        Champ("complet", "Jour où le dossier est complet", DATE, obligatoire=False),
        Champ(
            "parties",
            "Groupes",
            LISTE,
            raison="Un groupe par ligne, au moins deux. Les ventes sont celles d'une année, hors taxes, en euros",
            champs=(
                Champ("nom", "Nom"),
                Champ("mondial", "Ventes dans le monde", NOMBRE, minimum=0),
                Champ("national", "Ventes en France", NOMBRE, minimum=0),
                Champ("detail", "Dont commerce de détail", NOMBRE, obligatoire=False, minimum=0),
            ),
        ),
    ),
)
def _fusion(v: dict, aujourdhui: date) -> Resultat:
    regles = _concurrence()
    parties = [Partie(**x) for x in v["parties"]]
    if len(parties) < 2:
        raise Irregularite("Une fusion réunit au moins deux groupes")
    r = Resultat(a_savoir=[regles.non_couvert])
    franchis = seuils_franchis(regles, v["jour"], parties)
    if not franchis:
        r.phrases.append("Cette opération n'a pas à être notifiée, d'après ces chiffres.")
        return r
    r.phrases.append(f"Cette opération doit être notifiée avant d'être faite. Franchi : {', '.join(franchis).lower()}.")
    if complet := v.get("complet"):
        lignes = [[f"Examen, étape {n}", jour(limite(regles, complet, n))] for n in range(1, len(regles.phases) + 1)]
        r.tableaux.append(("Réponse au plus tard", ["Étape", "Dernier jour"], lignes))
        r.a_savoir.append("Les jours fériés ne sont pas retirés : le vrai dernier jour peut tomber un peu plus tard")
    return r


def _propriete():
    return _regle(lire_propriete, "entreprises", "fr-propriete-industrielle")


@_calcul(
    "titre",
    "Protéger une marque ou un brevet",
    ENTREPRISES,
    "Ce que cela coûte, et combien de temps cela dure.",
    _propriete,
    lambda: (
        Champ("type", "Titre", CHOIX, choix=tuple(t.nom for t in _propriete().types.values())),
        Champ("jour", "Jour du dépôt", DATE),
        Champ("unites", "Classes de produits ou de services", NOMBRE, obligatoire=False, minimum=1, raison="Pour une marque"),
        Champ("renouvellements", "Renouvellements", NOMBRE, obligatoire=False, minimum=0, raison="Pour une marque"),
        Champ("reduit", "Tarif réduit", OUI_NON, obligatoire=False, raison=_propriete().reduction),
    ),
)
def _titre(v: dict, aujourdhui: date) -> Resultat:
    regles = _propriete()
    code = next(k for k, t in regles.types.items() if t.nom == v["type"])
    n = _entier(v, "renouvellements", "Renouvellements")
    if n > 20:
        raise Irregularite("Vingt renouvellements au plus ici")
    t = Titre(regles, code, v["jour"], _entier(v, "unites", "Classes", 1), v.get("reduit", False))
    lignes = t.a_payer(n)
    r = Resultat([f"Protégé jusqu'au {jour(t.protege_jusquau(n))}, pour {euros(sum(m for *_, m in lignes))} en tout."])
    r.tableaux.append(("À payer", ["Quoi", "Quand", "Combien"], [[quoi, jour(j), euros(m)] for j, quoi, m in lignes]))
    if t.regle.opposition:
        r.a_savoir.append(f"D'autres peuvent s'y opposer pendant {duree(t.regle.opposition)} après la publication")
    return r


def _inspection():
    return _regle(lire_inspection, "entreprises", "fr-inspection-du-travail")


@_calcul(
    "inspection",
    "Une amende de l'inspection du travail",
    ENTREPRISES,
    "Le montant le plus haut possible, et le temps pour répondre.",
    _inspection,
    lambda: (
        Champ("manquement", "Manquement", CHOIX, choix=_inspection().manquements),
        Champ("salaries", "Salariés concernés", NOMBRE, minimum=1),
        Champ("commis_le", "Jour du manquement", DATE),
        Champ("envisagee_le", "Jour où l'entreprise apprend la sanction envisagée", DATE),
        Champ("avant", "Dernière sanction pour le même manquement", CHOIX, obligatoire=False, choix=(AVERTISSEMENT, AMENDE)),
        Champ("avant_le", "Reçue le", DATE, obligatoire=False),
    ),
)
def _amende(v: dict, aujourdhui: date) -> Resultat:
    regles = _inspection()
    if ("avant" in v) != ("avant_le" in v):
        raise Irregularite("Pour une sanction déjà reçue, dites laquelle et quel jour")
    avant = [Sanction(v["avant"], v["manquement"], v["avant_le"])] if "avant" in v else []
    c = Controle(regles, "entreprise", v["manquement"], _entier(v, "salaries", "Salariés"), v["commis_le"], v["commis_le"], QUI, avant)  # fmt: skip
    fin = c.envisager(v["envisagee_le"], 0)
    return Resultat(
        [
            f"L'amende ne peut pas dépasser {euros(c.plafond)}.",
            f"L'entreprise peut répondre jusqu'au {jour(fin)}. Rien ne peut être décidé avant.",
            f"Passé le {jour(regles.prescription.fin(v['commis_le']))}, ce manquement ne peut plus être sanctionné.",
        ],
        a_savoir=["La personne qui a fait le contrôle ne décide pas de la sanction"],
    )


@dataclass(frozen=True)
class _Source:
    source: str


@_calcul(
    "statistique",
    "Publier un total sans dévoiler les ventes de quelqu'un",
    ENTREPRISES,
    "Les cases trop faciles à deviner sont cachées, et d'autres avec elles si une soustraction les rendait.",
    lambda: _Source(
        "Règle courante des instituts de statistique : trois entreprises au moins, aucune au-dessus de 85 % du total"
    ),
    lambda: (
        Champ(
            "unites",
            "Entreprises",
            LISTE,
            raison="Une entreprise par ligne, sans son nom",
            champs=(Champ("activite", "Activité"), Champ("ventes", "Ventes", NOMBRE, minimum=0)),
        ),
    ),
    ("Un seul tableau est protégé : deux tableaux tirés des mêmes entreprises peuvent encore se comparer.",),
)
def _statistique(v: dict, aujourdhui: date) -> Resultat:
    cases, total = tableau(((x["activite"], x["ventes"]) for x in v["unites"]), Secret())
    lignes = [[k, str(c.nombre), euros(c.total)] if c else [k, "secret", "secret"] for k, c in cases.items()]
    lignes.append(["Total", str(total.nombre), euros(total.total)] if total else ["Total", "secret", "secret"])
    return Resultat(tableaux=[("Tableau à publier", ["Activité", "Entreprises", "Ventes"], lignes)])


# --- What starts with a request: the answers go through its form and its dated rules, then the payments follow


def _demarche(nom: str):
    return _regle(lire_demarche, "demarches", nom)


def _accorder(nom: str, reponses: dict, depot: date) -> tuple[Dossier, Examen]:
    """A request that lives for the time of the calculation, granted with what the rules give."""
    d = Dossier(_demarche(nom), QUI, QUI)
    d.deposer(depot, reponses, [p.code for p in d.demarche.pieces if p.obligatoire])
    x = d.examiner()
    if x.ouvert and x.montant:
        for etape in d.demarche.etapes:
            d.franchir(depot, etape)
        d.decider(depot, ACCORD, "", QUI)
    return d, x


def _sans_droit(x: Examen) -> Resultat | None:
    """What to answer when the rules give nothing."""
    if x.ouvert and x.montant:
        return None
    return Resultat(["Aucun droit, d'après ces réponses.", *(f"Condition non remplie : {m}." for m in x.manque)], a_savoir=list(x.a_verifier))  # fmt: skip


def _pac():
    return _regle(lire_campagne, "agriculture", "fr-pac-2026")


@_calcul(
    "pac",
    "Aides de la PAC à la surface",
    CAMPAGNE,
    "Ce que reçoit une ferme, ce que coûte un dépôt en retard, et les jours de paiement. Campagne 2026.",
    _pac,
    lambda: (*_demarche("fr-pac-surfaces").champs, Champ("depot", "Jour du dépôt de la demande", DATE)),
    ("Aides par tête de bétail, zones de montagne et pénalités pour fausse déclaration : pas ici.",),
)
def _aide_pac(v: dict, aujourdhui: date) -> Resultat:
    c, depot = _pac(), v.pop("depot")
    perte = c.reduction(depot)
    d, x = _accorder("fr-pac-surfaces", v, depot)
    if rien := _sans_droit(x):
        return rien
    a = Aide(c, d)
    r = Resultat([f"Aide calculée : {euros(x.montant)}."], a_savoir=list(x.a_verifier))
    if perte:
        r.phrases.append(f"Dépôt après le {jour(c.limite)} : {_part(perte)} en moins, il reste {euros(a.du)}.")
    lignes = [[t.nom, jour(t.jour), euros(m)] for t in c.versements for _, _, m in a.payer(t.jour)]
    r.tableaux.append(("Paiements", ["Versement", "À partir du", "Montant"], lignes))
    r.a_savoir.append("Le jour du solde est notre hypothèse")
    return r


# --- Energy


def _tarif():
    return _regle(lire_tarif, "energie", "fr-tarif-reglemente")


@_calcul(
    "electricite",
    "Vérifier une facture d'électricité",
    CHEZ_SOI,
    "Le prix au tarif réglementé, option base, et la part des taxes.",
    _tarif,
    lambda: (
        Champ("debut", "Premier jour facturé", DATE),
        Champ("fin", "Premier jour non facturé", DATE),
        Champ("puissance", "Puissance, en kVA", CHOIX, choix=tuple(str(p) for p in _tarif().grilles[-1].kwh)),
        Champ("kwh", "Kilowattheures consommés", NOMBRE, minimum=0),
    ),
    ("Gaz, heures creuses et offres de marché : pas ici.",),
)
def _electricite(v: dict, aujourdhui: date) -> Resultat:
    f = facturer(_tarif(), v["debut"], v["fin"], int(v["puissance"]), v["kwh"])
    lignes = [["Énergie et réseau", euros(f.energie_et_reseau)], ["Accise", euros(f.accise)], ["TVA", euros(f.tva)]]
    return Resultat([f"Total : {euros(f.total)}."], [("De quoi il est fait", ["Part", "Montant"], lignes)])


def _impaye():
    return _regle(lire_impaye, "energie", "fr-impaye")


@_calcul(
    "impaye",
    "Une facture d'électricité impayée",
    CHEZ_SOI,
    "Les lettres que le fournisseur doit envoyer, et ce qu'il peut faire un jour donné.",
    _impaye,
    lambda: (
        Champ("echeance", "Dernier jour pour payer la facture", DATE),
        Champ("jour", "Jour à regarder", DATE),
        Champ("principale", "Résidence principale", OUI_NON),
        Champ("cheque", "Le foyer reçoit le chèque énergie", OUI_NON),
    ),
)
def _facture_impayee(v: dict, aujourdhui: date) -> Resultat:
    regles = _impaye()
    c = calendrier(regles, v["echeance"])
    droit = permis(regles, v["echeance"], v["jour"], v["principale"], v["cheque"])
    lignes = [["Première lettre", jour(c.premier_courrier)], ["Seconde lettre", jour(c.second_courrier)], ["Coupure ou réduction", jour(c.agir)]]  # fmt: skip
    return Resultat(
        [f"Le {jour(v['jour'])}, le plus que le fournisseur puisse faire : {droit}."],
        [("Au plus tôt", ["Quoi", "Jour"], lignes)],
        ["Une lettre partie plus tard repousse tout ce qui suit", "Un accord sur un paiement en plusieurs fois arrête tout"],
    )


def _cheque():
    return _regle(lire_cheque, "energie", "fr-cheque")


@_calcul(
    "cheque-energie",
    "Le chèque énergie",
    CHEZ_SOI,
    "Son montant, jusqu'à quand il vaut, et ce qu'il laisse à payer.",
    _cheque,
    lambda: (
        *_demarche("fr-cheque-energie").champs,
        Champ("jour", "Jour d'émission du chèque", DATE),
        Champ("facture", "Montant de la facture à payer", NOMBRE, obligatoire=False, minimum=0),
    ),
)
def _cheque_energie(v: dict, aujourdhui: date) -> Resultat:
    emis, facture = v.pop("jour"), v.pop("facture", None)
    d, x = _accorder("fr-cheque-energie", v, emis)
    if rien := _sans_droit(x):
        return rien
    c = Cheque(_cheque(), d)
    r = Resultat([f"Chèque de {euros(c.montant)}, valable jusqu'au {jour(c.valable_jusquau)}."], a_savoir=list(x.a_verifier))
    if facture:
        reste = c.regler(emis, facture)
        r.phrases.append(f"Il reste {euros(reste)} à payer sur la facture, et {euros(c.reste)} sur le chèque.")
    return r


# --- Papers and elections


def _titres():
    return _regle(lire_titres, "vie_civile", "fr-titres")


@_calcul(
    "identite",
    "Carte d'identité et passeport",
    VIE,
    "Le prix selon l'âge, et jusqu'à quand le titre vaut.",
    _titres,
    lambda: (
        Champ("type", "Titre", CHOIX, choix=tuple(t.nom for t in _titres().types.values())),
        Champ("naissance", "Jour de naissance", DATE),
        Champ("jour", "Jour de la demande", DATE),
        Champ("perdu", "Le titre précédent est perdu ou volé", OUI_NON),
    ),
)
def _identite(v: dict, aujourdhui: date) -> Resultat:
    regles = _titres()
    code = next(k for k, t in regles.types.items() if t.nom == v["type"])
    d = demander(regles, code, v["naissance"], v["jour"], v["perdu"])
    prix = f"Prix : {euros(d.prix)}" if d.prix else "Gratuit"
    return Resultat([f"{prix}, et valable jusqu'au {jour(d.valable_jusquau)} si le titre est fait ce jour-là."])


def _election():
    return _regle(lire_election, "vie_civile", "fr-elections-municipales")


@_calcul(
    "municipales",
    "Répartir les sièges d'une élection municipale",
    VIE,
    "Second tour ou non, sièges de chaque liste, et dernier jour pour s'inscrire.",
    _election,
    lambda: (
        Champ("jour", "Jour du premier tour", DATE),
        Champ("tour", "Tour compté", CHOIX, choix=("Premier", "Second")),
        Champ("sieges", "Sièges au conseil", NOMBRE, minimum=1),
        Champ(
            "voix",
            "Listes",
            LISTE,
            champs=(Champ("liste", "Nom"), Champ("n", "Voix", NOMBRE, minimum=0)),
            raison="Sans les bulletins blancs ni nuls",
        ),
    ),
    ("Paris, Lyon et Marseille ont d'autres règles.",),
)
def _municipales(v: dict, aujourdhui: date) -> Resultat:
    regles, sieges = _election(), _entier(v, "sieges", "Sièges")
    voix = {x["liste"]: _entier(x, "n", "Voix") for x in v["voix"]}
    if len(voix) != len(v["voix"]):
        raise Irregularite("La même liste figure deux fois")
    if sieges > 1000:
        raise Irregularite("Un conseil a mille sièges au plus ici")
    x = attribuer(regles, voix, sieges, 1 + (v["tour"] == "Second"))
    r = Resultat([f"Suffrages exprimés : {lire_montant(x.exprimes)}."])
    if x.sieges:
        lignes = [[k, lire_montant(n), str(x.sieges.get(k, 0))] for k, n in sorted(voix.items(), key=lambda y: -y[1])]
        r.tableaux.append(("Sièges", ["Liste", "Voix", "Sièges"], lignes))
    else:
        r.phrases.append(f"Un second tour est nécessaire, avec {', '.join(x.second_tour)}.")
    r.a_savoir += [
        f"Pour voter, il fallait s'inscrire jusqu'au {jour(regles.limite(v['jour']))}, ou jusqu'au {jour(regles.limite(v['jour'], True))} après un déménagement, une majorité ou une naturalisation"
    ]
    return r


# --- School


def _bourse():
    return _regle(lire_bourse, "ecole", "fr-bourse")


RENTREE, DEPOT_BOURSE = date(2026, 9, 1), date(2026, 9, 21)  # the only school year whose rules are known here


@_calcul(
    "bourse",
    "Bourse de collège ou de lycée",
    ECOLE,
    "Le montant et les jours de paiement. Année 2026-2027.",
    _bourse,
    lambda: (
        Champ("niveau", "Établissement", CHOIX, choix=("Collège", "Lycée")),
        *_demarche("fr-bourse-college").champs,
        Champ("absences", "Jours d'absence injustifiée", NOMBRE, obligatoire=False, minimum=0),
    ),
)
def _bourse_scolaire(v: dict, aujourdhui: date) -> Resultat:
    regles, absences = _bourse(), _entier(v, "absences", "Jours d'absence injustifiée")
    v.pop("absences", None)
    niveau = "college" if v.pop("niveau") == "Collège" else "lycee"
    d, x = _accorder(f"fr-bourse-{niveau}", v, DEPOT_BOURSE)
    if rien := _sans_droit(x):
        return rien
    b = Bourse(regles, d, RENTREE, "public")
    r = Resultat([f"Bourse : {euros(b.accorde)} pour l'année."], a_savoir=list(x.a_verifier))
    if absences > regles.absences:
        perte = b.retenir(DEPOT_BOURSE, absences, "Absences", QUI)
        r.phrases.append(f"Pour ces absences, l'établissement peut retenir jusqu'à {euros(perte)}. Une personne en décide.")
    lignes = [[f"Part {rang}", jour(j), euros(m)] for j in b.jours for _, rang, m in b.payer(j)]
    r.tableaux.append(("Paiements", ["Part", "Jour", "Montant"], lignes))
    return r


def _brevet():
    return _regle(lire_examen, "ecole", "fr-brevet")


MATIERES = {
    "francais": "Français",
    "mathematiques": "Mathématiques",
    "histoire_geographie": "Histoire et géographie",
    "enseignement_moral": "Enseignement moral et civique",
    "sciences": "Sciences",
    "oral": "Oral",
}


@_calcul(
    "brevet",
    "Résultat du brevet",
    ECOLE,
    "Admis ou non, et la mention, à partir des notes.",
    _brevet,
    lambda: (
        *(Champ(k, f"{MATIERES[k]}, épreuve", NOMBRE, minimum=0, raison=f"Note sur {SUR}") for k in _brevet().epreuves),
        Champ(
            "annee",
            "Moyennes de l'année",
            LISTE,
            obligatoire=False,
            champs=(Champ("matiere", "Matière"), Champ("note", "Moyenne", NOMBRE, minimum=0)),
            raison="Toutes les matières comptent autant. Aucune pour un candidat individuel",
        ),
    ),
)
def _resultat_brevet(v: dict, aujourdhui: date) -> Resultat:
    annee = v.pop("annee", None)
    notes = {x["matiere"]: x["note"] for x in annee or ()}
    if len(notes) != len(annee or ()):
        raise Irregularite("La même matière figure deux fois")
    x = noter(_brevet(), v, notes or None)
    moyenne = f"{float(x.moyenne):.2f}".replace(".", ",")
    phrases = [f"{'Admis' if x.admis else 'Non admis'}, avec {moyenne} sur {SUR}."]
    return Resultat(phrases + ([f"Mention {x.mention}."] if x.mention else []))


def _affectation():
    return _regle(lire_affectation, "ecole", "exemple-affectation")


@_calcul(
    "affectation",
    "Répartir les places entre des élèves",
    ECOLE,
    "Chaque famille peut refaire le calcul, et mettre son vrai premier choix en tête ne coûte jamais rien.",
    _affectation,
    lambda: (
        Champ("graine", "Nombre tiré en public", raison="Il départage les égalités, et se tire une fois les vœux clos"),
        Champ("places", "Établissements", LISTE, champs=(Champ("ecole", "Nom"), Champ("n", "Places", NOMBRE, minimum=0))),
        Champ(
            "voeux",
            "Vœux",
            LISTE,
            raison="Un vœu par ligne. Pour un même élève, le préféré d'abord. Un numéro suffit, sans le nom",
            champs=(
                Champ("eleve", "Élève"),
                Champ("ecole", "Établissement demandé"),
                *(Champ(c.code, f"{c.nom} ({c.points} points)", OUI_NON, obligatoire=False) for c in _affectation().criteres),
            ),
        ),
    ),
    ("Les critères et les points sont inventés, à remplacer par ceux que l'académie publie.",),
)
def _repartir(v: dict, aujourdhui: date) -> Resultat:
    voeux = defaultdict(list)
    for x in v["voeux"]:
        voeux[x["eleve"]].append(Voeu(x["ecole"], tuple(c.code for c in _affectation().criteres if x.get(c.code))))
    places = {x["ecole"]: _entier(x, "n", "Places") for x in v["places"]}
    if len(places) != len(v["places"]):
        raise Irregularite("Le même établissement figure deux fois")
    a = affecter(_affectation(), voeux, places, v["graine"])
    refus = {k: f"Vœux refusés. {'. '.join(x)}" if x else "" for k, x in a.explications.items()}
    return Resultat(etapes=[(f"Élève {k}", x or "Aucune place, à proposer ailleurs", refus[k]) for k, x in a.obtenu.items()])


# --- Care


def _soins():
    return _regle(lire_remboursement, "sante", "fr-remboursement")


@_calcul(
    "soins",
    "Remboursement de soins",
    SANTE,
    "Ce que rend l'assurance maladie, et ce qui reste à payer.",
    _soins,
    lambda: (
        Champ("naissance", "Jour de naissance", DATE, raison="Rien n'est retenu avant 18 ans"),
        Champ(
            "integral",
            "Soins pris en charge à 100 %",
            OUI_NON,
            raison="Pour une longue maladie, par exemple. Ne dites pas laquelle",
        ),
        Champ("dispense", "Dispense de participations et de franchises", OUI_NON, raison="Faibles revenus, fin de grossesse"),
        Champ(
            "soins",
            "Soins",
            LISTE,
            raison="Dans l'ordre des jours",
            champs=(
                Champ("jour", "Jour", DATE),
                Champ("acte", "Soin", CHOIX, choix=tuple(a.nom for a in _soins().actes.values())),
                Champ("base", "Tarif officiel", NOMBRE, minimum=0, raison="Pour toutes les boîtes ou tous les actes"),
                Champ("paye", "Prix payé", NOMBRE, minimum=0),
                Champ("nombre", "Boîtes ou actes", NOMBRE, obligatoire=False, minimum=1, raison="1 si vous laissez vide"),
                Champ("parcours", "Hors du parcours de soins", OUI_NON, obligatoire=False),
            ),
        ),
    ),
)
def _rembourser(v: dict, aujourdhui: date) -> Resultat:
    regles = _soins()
    c = Compte(regles, Assure(v["naissance"], v["integral"], v["dispense"]))
    codes = {a.nom: k for k, a in regles.actes.items()}
    lignes = []
    for x in v["soins"]:
        n = _entier(x, "nombre", "Boîtes ou actes", 1)
        y = c.rembourser(Soin(x["jour"], codes[x["acte"]], x["base"], x["paye"], "", not x.get("parcours", False), n))
        lignes.append([x["acte"], jour(x["jour"]), _part(y.taux), euros(y.retenue), euros(y.verse), euros(y.reste)])  # fmt: skip
    r = Resultat([f"Remboursé : {euros(sum(y.verse for y in c.lignes))}. Reste à payer : {euros(sum(y.reste for y in c.lignes))}."])  # fmt: skip
    r.tableaux.append(("Soin par soin", ["Soin", "Jour", "Taux", "Retenu", "Remboursé", "Reste"], lignes))
    r.a_savoir = [
        "Les soins d'un même jour sont comptés comme faits par le même professionnel",
        "Les plafonds de l'année ne comptent que les soins de cette liste",
        *(f"Pas compté : {x[0].lower()}{x[1:]}" for x in regles.non_couvert),
    ]
    return r


def _arret():
    return _regle(lire_arret, "sante", "fr-arret")


@_calcul(
    "arret",
    "Arrêt maladie d'un salarié",
    SANTE,
    "Ce que verse l'assurance maladie, et pour quels jours.",
    _arret,
    lambda: _demarche("fr-arret-maladie").champs,
    ("Ce que l'employeur ajoute n'est pas compté.",),
)
def _arret_maladie(v: dict, aujourdhui: date) -> Resultat:
    depot = max(v["debut"], min(v["fin"], v["debut"] + timedelta(days=2)))
    d, x = _accorder("fr-arret-maladie", v, depot)
    if rien := _sans_droit(x):
        return rien
    a = Arret(_arret(), d)
    lignes = [[f"Du {jour(de)} au {jour(fin)}", euros(m)] for _, de, fin, m in a.payer(v["fin"] + timedelta(days=1))]
    r = Resultat([f"{euros(a.par_jour)} par jour, avant prélèvements."], a_savoir=list(x.a_verifier))
    r.phrases.append(f"Les {_arret().carence} premiers jours ne sont pas payés." if lignes else "Cet arrêt est trop court pour être payé.")  # fmt: skip
    if lignes:
        r.tableaux.append(("Paiements", ["Jours", "Montant"], lignes))
    return r


def calculer(code: str, valeurs: dict, aujourdhui: date) -> Resultat:
    """`valeurs` already fits the form. What the rules cannot answer comes back as a sentence."""
    try:
        return CALCULS[code].faire(dict(valeurs), aujourdhui)
    except OverflowError as e:  # a day after the year 9999
        raise Irregularite("Ces dates sont trop lointaines pour un calcul") from e
