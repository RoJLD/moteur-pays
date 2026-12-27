"""The books of the group: its budget, its bills and its cash. The rules and the arithmetic are in `modules/comptabilite`.

The books have a register of their own, chained, which never forgets: names of people do not belong in it. The chain of the group
holds the fingerprint of its head after each writing, so that cutting its end shows.
"""

from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal

from app.gestes import verifier_saisie
from modules.comptabilite.budget import situer
from modules.comptabilite.livre import GESTES, Comptes, Ligne
from modules.comptabilite.regles import ACTIF, CHARGE, DEPENSE, PASSIF, PIED, PRODUIT, RECETTE, ReglesComptables
from modules.registres.champs import CHOIX, DATE, LISTE, NOMBRE, Champ
from modules.reglement import Irregularite, construire, lire_fiche

PERSONNE = "Le livre ne s'efface pas : pour une personne, un code plutôt que son nom"
PIECE = "Le numéro du justificatif, comme D3 s'il est dans Documents"
ACTE = "Le numéro de la décision du groupe"


def lire_regles_comptables(chemin) -> ReglesComptables:
    return construire(ReglesComptables, lire_fiche(chemin), chemin.name)


class EtatComptes:
    def __init__(self):
        super().__init__()
        self.regles_comptables: ReglesComptables | None = None  # none for a group founded before
        self.tete_comptes: str | None = None

    def _comptes_ecrits(self, c, auteur, jour) -> None:
        self.tete_comptes = c["empreinte"]


# --- What each form asks. A choice starts with its code: "512 Banque".


def code(choix: str) -> str:
    return choix.partition(" ")[0]


def _comptes(c: Comptes, garder: Callable[[str], bool]) -> tuple[str, ...]:
    return tuple(f"{x} {nom}" for x, nom in sorted(c.regles.comptes.items()) if garder(x))


def postes(c: Comptes, sens: str, facture: bool = False) -> tuple[str, ...]:
    """The accounts of the chart that a budget line may name, on one side."""

    def convient(x: str) -> bool:
        try:
            situer(c.regles, sens, x)
            return not facture or bool(c.regles.contrepartie(sens, x))
        except ValueError:
            return False

    return _comptes(c, convient)


def exercices(c: Comptes, garder: Callable) -> tuple[str, ...]:
    return tuple(x.nom for a, x in c.exercices.items() if garder(a, x))


def annee_de(c: Comptes, nom: str) -> int:
    return next(a for a, x in c.exercices.items() if x.nom == nom)


def montant_exact(c: Comptes, valeur: float) -> Decimal:
    exact = Decimal(str(valeur))
    if exact != round(exact, c.regles.decimales):
        raise Irregularite(f"{valeur} : ce montant a trop de décimales")
    return exact


def un_choix(nom: str, titre: str, choix: tuple[str, ...], **plus) -> tuple[Champ, ...]:
    return (Champ(nom, titre, CHOIX, choix=choix, **plus),) if choix else ()


JOUR = Champ("jour", "Date de l'opération", DATE)
MONTANT = Champ("montant", "Montant", NOMBRE, minimum=0)
LIBELLE = Champ("libelle", "Libellé", raison=PERSONNE)
JUSTIFICATIF = Champ("piece", "Justificatif", raison=PIECE)
PROJET = Champ("projet", "Projet", obligatoire=False, raison="Un mot, toujours le même, pour suivre l'argent reçu pour lui")
MOTIF = Champ("motif", "Pourquoi")
DECISION = Champ("acte", "Décision", raison=ACTE)


def tresorerie(c: Comptes) -> tuple[Champ, ...]:
    return un_choix("par", "Par", _comptes(c, c.regles.de_tresorerie))


def _comptant(sens: str) -> Callable:
    def champs(c: Comptes) -> tuple[Champ, ...]:
        if c.regles.separation or not c.exercices:
            return ()
        return (JOUR, *un_choix("compte", "Compte", postes(c, sens)), MONTANT, LIBELLE, JUSTIFICATIF, *tresorerie(c), PROJET)

    return champs


def _facture(sens: str) -> Callable:
    def champs(c: Comptes) -> tuple[Champ, ...]:
        ouverts = tuple(
            f"{g.numero} {g.objet}, {c.regles.ecrire_montant(g.reste)}"
            for g in c.engagements.values()
            if g.reste and g.poste[0] == sens
        )
        if not c.exercices:
            return ()
        return (
            JOUR, *un_choix("compte", "Compte", postes(c, sens, True)), MONTANT,
            Champ("tiers", "À qui" if sens == DEPENSE else "De qui", raison=PERSONNE), LIBELLE, JUSTIFICATIF,
            Champ("echeance", "À payer avant le" if sens == DEPENSE else "Attendu avant le", DATE, obligatoire=False), PROJET,
            *un_choix("engagement", "Engagement déjà pris", ouverts, obligatoire=False),
        )  # fmt: skip

    return champs


def _engagement(sens: str) -> Callable:
    def champs(c: Comptes) -> tuple[Champ, ...]:
        if not c.exercices:
            return ()
        tiers = Champ("tiers", "Envers qui" if sens == DEPENSE else "De qui", raison=PERSONNE)
        return (JOUR, *un_choix("compte", "Compte", postes(c, sens)), MONTANT, tiers, Champ("objet", "Objet"), PROJET)

    return champs


def _reglement(c: Comptes) -> tuple[Champ, ...]:
    dues = tuple(f"{f.numero} {f.libelle}, {c.regles.ecrire_montant(f.reste)}" for f in c.factures.values() if f.reste)
    if not dues:
        return ()
    reste = Champ("montant", "Montant", NOMBRE, minimum=0, obligatoire=False, raison="Laissez vide pour tout régler")
    return (*un_choix("numero", "Facture ou somme attendue", dues), JOUR, reste, *tresorerie(c), JUSTIFICATIF)


def _degagement(c: Comptes) -> tuple[Champ, ...]:
    ouverts = tuple(f"{g.numero} {g.objet}, {c.regles.ecrire_montant(g.reste)}" for g in c.engagements.values() if g.reste)
    return (*un_choix("numero", "Engagement", ouverts), JOUR, MOTIF) if ouverts else ()


def _annulation(c: Comptes) -> tuple[Champ, ...]:
    pieces = tuple(
        f"{n} {e['contenu']['libelle']}"
        for n, e in reversed(c.pieces.items())
        if n not in c.annulees and not c.exercices[e["contenu"]["annee"]].clos
    )
    return (*un_choix("numero", "Écriture à annuler", pieces), JOUR, MOTIF) if pieces else ()


def _ecriture(c: Comptes) -> tuple[Champ, ...]:
    if not c.exercices:
        return ()
    ligne = (
        *un_choix("compte", "Compte", _comptes(c, c.regles.connait)),
        Champ("debit", "Débit", NOMBRE, minimum=0, obligatoire=False),
        Champ("credit", "Crédit", NOMBRE, minimum=0, obligatoire=False),
        PROJET,
    )
    return (JOUR, LIBELLE, JUSTIFICATIF, Champ("lignes", "Lignes", LISTE, champs=ligne, raison="Autant au débit qu'au crédit"))


def _ligne_montant(comptes: tuple[str, ...], signe: bool = False) -> tuple[Champ, ...]:
    return (*un_choix("compte", "Compte", comptes), Champ("montant", "Montant", NOMBRE, minimum=None if signe else 0))


def _exercice(c: Comptes) -> tuple[Champ, ...]:
    return Champ("debut", "Premier jour", DATE), Champ("fin", "Dernier jour", DATE)


def _soldes(c: Comptes) -> tuple[Champ, ...]:
    if c.pieces or not c.exercices:
        return ()
    bilan = {x for x in c.regles.comptes if c.regles.connait(x) and c.regles.nature(x) not in (CHARGE, PRODUIT, PIED)}
    avoirs = _comptes(c, lambda x: x in bilan and c.regles.nature(x) != PASSIF)
    dettes = _comptes(c, lambda x: x in bilan and c.regles.nature(x) != ACTIF)
    return (
        JOUR,
        Champ("avoirs", "Ce que le groupe possède, ou qu'on lui doit", LISTE, champs=_ligne_montant(avoirs)),
        Champ("dettes", "D'où vient cet argent, et ce que le groupe doit", LISTE, champs=_ligne_montant(dettes),
              raison="Les deux côtés doivent s'égaler"),
        JUSTIFICATIF,
    )  # fmt: skip


def _budget(c: Comptes) -> tuple[Champ, ...]:
    a_voter = exercices(c, lambda a, x: not x.vote and not x.clos)
    if not a_voter:
        return ()
    delegation = Champ("delegation", "Part que l'exécutif peut déplacer seul, en %", NOMBRE, minimum=0, obligatoire=False)
    return (*un_choix("exercice", "Exercice", a_voter), Champ("jour", "Jour du vote", DATE), DECISION, *postes_budget(c),
            *((delegation,) if c.regles.virements else ()))  # fmt: skip


def postes_budget(c: Comptes, signe: bool = False) -> tuple[Champ, ...]:
    # A line of its own, such as the result carried over, has no account in the chart.
    seuls = {k: x for k, x in c.regles.chapitres.items() if not x.execute}

    def choix(sens: str) -> tuple[str, ...]:
        return postes(c, sens) + tuple(f"{k} {x.nom}" for k, x in seuls.items() if x.sens in (sens, "deux"))

    return (
        Champ("recettes", "Recettes", LISTE, champs=_ligne_montant(choix(RECETTE), signe), obligatoire=not signe),
        Champ("depenses", "Dépenses", LISTE, champs=_ligne_montant(choix(DEPENSE), signe), obligatoire=not signe),
    )


def _modification(c: Comptes) -> tuple[Champ, ...]:
    votes = exercices(c, lambda a, x: x.vote and not x.clos)
    return (
        (*un_choix("exercice", "Exercice", votes), Champ("jour", "Jour du vote", DATE), DECISION, *postes_budget(c, True))
        if votes
        else ()
    )


def _virement(c: Comptes) -> tuple[Champ, ...]:
    votes, comptes = exercices(c, lambda a, x: x.vote and not x.clos), postes(c, DEPENSE)
    if not votes:
        return ()
    return (
        *un_choix("exercice", "Exercice", votes),
        JOUR,
        *un_choix("de", "Prendre sur", comptes),
        *un_choix("vers", "Ajouter à", comptes),
        MONTANT,
    )


def _autorisation(c: Comptes) -> tuple[Champ, ...]:
    sections = tuple(f"{k} {c.regles.sections[k].nom}" for k, x in c.regles.avant_vote.items() if x.autorisation)
    a_voter = exercices(c, lambda a, x: not x.vote and not x.clos)
    if not sections or not a_voter:
        return ()
    part = Champ("part", "Part des crédits de l'année précédente, en %", NOMBRE, minimum=0)
    return *un_choix("exercice", "Exercice", a_voter), JOUR, *un_choix("section", "Section", sections), part, DECISION


def _fonds(c: Comptes) -> tuple[Champ, ...]:
    ouverts = exercices(c, lambda a, x: not x.clos)
    return un_choix("exercice", "Exercice", ouverts) if c.regles.dedies else ()


def _cloture(c: Comptes) -> tuple[Champ, ...]:
    ouverts = exercices(c, lambda a, x: not x.clos and c.suivant(a) is not None)
    return (*un_choix("exercice", "Exercice", ouverts), DECISION) if ouverts else ()


def _affectation(c: Comptes) -> tuple[Champ, ...]:
    faites = {e["contenu"].get("affectation") for n, e in c.pieces.items() if n not in c.annulees}
    clos = exercices(c, lambda a, x: x.clos and a not in faites and c.resultat(a))
    if not clos:
        return ()
    comptes = _comptes(c, lambda x: c.regles.connait(x) and c.regles.nature(x) == PASSIF and x not in c.regles.resultat.values())
    parts = Champ("parts", "Répartition", LISTE, champs=_ligne_montant(comptes), raison="En tout, le montant du résultat")
    return *un_choix("exercice", "Exercice", clos), JOUR, DECISION, parts


# --- What each form does. `v` holds valid answers, `j` the day it is written, `par` who writes it.


def lignes_budget(c: Comptes, v: dict) -> list[tuple]:
    return [
        (sens, code(x["compte"]), montant_exact(c, x["montant"]))
        for sens, champ in ((RECETTE, "recettes"), (DEPENSE, "depenses"))
        for x in v.get(champ, ())
    ]


def _part(v: float) -> str:
    return str(Decimal(str(v)) / 100)


def _payer_comptant(sens: str) -> Callable:
    return lambda c, v, j, par: c.comptant(
        v["jour"], sens, code(v["compte"]), montant_exact(c, v["montant"]), v["libelle"], v["piece"], code(v["par"]), par, v.get("projet"), j
    )  # fmt: skip


def _ordonner(sens: str) -> Callable:
    def faire(c, v, j, par):
        engagement = code(v["engagement"]) if v.get("engagement") else None
        return c.ordonner(
            v["jour"], sens, code(v["compte"]), montant_exact(c, v["montant"]), v["tiers"], v["libelle"], v["piece"], par,
            engagement, echeance=v.get("echeance"), projet=v.get("projet"), inscrit_le=j,
        )  # fmt: skip

    return faire


def _engager(sens: str) -> Callable:
    return lambda c, v, j, par: c.engager(
        v["jour"], sens, code(v["compte"]), montant_exact(c, v["montant"]), v["tiers"], v["objet"], par, v.get("projet"), j
    )


def _regler(c, v, j, par):
    montant = montant_exact(c, v["montant"]) if "montant" in v else None
    return c.regler(v["jour"], code(v["numero"]), code(v["par"]), par, montant, v["piece"], j)


def _ecrire(c, v, j, par):
    lignes = [
        Ligne(code(x["compte"]), montant_exact(c, x.get("debit", 0)), montant_exact(c, x.get("credit", 0)), x.get("projet"))
        for x in v["lignes"]
    ]
    return c.ecrire(v["jour"], v["libelle"], lignes, v["piece"], par, j)


def _reprendre(c, v, j, par):
    soldes = defaultdict(Decimal)
    for champ, signe in (("avoirs", 1), ("dettes", -1)):
        for x in v[champ]:
            soldes[code(x["compte"])] += signe * montant_exact(c, x["montant"])
    return c.reprendre(v["jour"], soldes, v["piece"], par, j)


def _voter(c, v, j, par):
    delegation = _part(v["delegation"]) if v.get("delegation") else None
    c.voter(annee_de(c, v["exercice"]), v["jour"], lignes_budget(c, v), v["acte"], par, delegation, j)


def _modifier(c, v, j, par):
    if not (lignes := lignes_budget(c, v)):
        raise Irregularite("Indiquez au moins un montant à changer")
    c.modifier(annee_de(c, v["exercice"]), v["jour"], lignes, v["acte"], par, j)


def _affecter(c, v, j, par):
    annee, parts = annee_de(c, v["exercice"]), defaultdict(Decimal)
    for x in v["parts"]:
        parts[code(x["compte"])] += montant_exact(c, x["montant"]) * (1 if c.resultat(annee) > 0 else -1)
    return c.affecter(annee, v["jour"], parts, v["acte"], par, j)


@dataclass(frozen=True)
class Forme:
    """One thing to do in the books. `champs` is empty when there is nothing to do it on."""

    titre: str
    geste: str  # one of GESTES, which is also the right it takes
    champs: Callable[[Comptes], tuple[Champ, ...]]
    faire: Callable
    aide: str = ""
    courante: bool = False
    dates: tuple[str, ...] = field(default=("jour",))  # filled in with today


FORMES = {
    "depense": Forme("Dépense déjà payée", "payer", _comptant(DEPENSE), _payer_comptant(DEPENSE), courante=True),
    "recette": Forme("Recette déjà reçue", "payer", _comptant(RECETTE), _payer_comptant(RECETTE), courante=True),
    "facture": Forme("Facture à payer", "ordonner", _facture(DEPENSE), _ordonner(DEPENSE), "Le service est fait, et rien n'est encore payé.", True),
    "somme-attendue": Forme("Somme à recevoir", "ordonner", _facture(RECETTE), _ordonner(RECETTE), "Elle est due au groupe, et n'est pas encore arrivée.", True),
    "reglement": Forme("Régler ou encaisser", "payer", _reglement, _regler, courante=True),
    "commande": Forme("Commande ou contrat", "engager", _engagement(DEPENSE), _engager(DEPENSE), "L'argent est réservé jusqu'à la facture."),
    "promesse": Forme("Recette promise", "engager", _engagement(RECETTE), _engager(RECETTE)),
    "degagement": Forme("Abandonner un engagement", "engager", _degagement, lambda c, v, j, par: c.degager(v["jour"], code(v["numero"]), v["motif"], par, j)),
    "annulation": Forme("Annuler une écriture", "ecrire", _annulation, lambda c, v, j, par: c.contrepasser(v["jour"], code(v["numero"]), v["motif"], par, j), "L'écriture reste au livre, et son contraire s'y ajoute."),
    "ecriture": Forme("Autre écriture", "ecrire", _ecriture, _ecrire, "Pour qui connaît la comptabilité : amortissement, bénévolat, virement entre comptes."),
    "soldes": Forme("Soldes de départ", "ecrire", _soldes, _reprendre, "Ce que le groupe possédait et devait avant ce livre. À faire avant toute écriture."),
    "exercice": Forme("Ouvrir un exercice", "cloturer", _exercice, lambda c, v, j, par: c.ouvrir(v["debut"], v["fin"], par, inscrit_le=j), dates=()),
    "budget": Forme("Inscrire le budget voté", "budgeter", _budget, _voter),
    "modification": Forme("Modifier le budget", "budgeter", _modification, _modifier, "Des écarts : 200 ajoute, −200 retire."),
    "virement": Forme("Déplacer des crédits", "budgeter", _virement, lambda c, v, j, par: c.virer(annee_de(c, v["exercice"]), v["jour"], code(v["de"]), code(v["vers"]), montant_exact(c, v["montant"]), par, j)),
    "autorisation": Forme("Dépenser avant le vote du budget", "budgeter", _autorisation, lambda c, v, j, par: c.autoriser(annee_de(c, v["exercice"]), v["jour"], code(v["section"]), _part(v["part"]), v["acte"], par, j)),
    "fonds": Forme("Mettre de côté l'argent des projets", "ecrire", _fonds, lambda c, v, j, par: c.mettre_de_cote(annee_de(c, v["exercice"]), par, j), "En fin d'année, une fois toutes les dépenses inscrites : ce qui reste de l'argent donné pour un projet l'attend."),
    "cloture": Forme("Clore un exercice", "cloturer", _cloture, lambda c, v, j, par: c.cloturer(annee_de(c, v["exercice"]), j, v["acte"], par), "Pour de bon, une fois les comptes approuvés. L'exercice suivant doit être ouvert."),
    "affectation": Forme("Affecter le résultat", "ecrire", _affectation, _affecter),
}  # fmt: skip


class ActionsComptes:
    _comptes: Comptes | None = None

    def comptes(self, qui: str) -> Comptes:
        """To read. Every member sees the budget, the result and the cash; who is owed what is for those who keep the books."""
        self._exiger(qui, "lire")
        return self._charger_comptes()

    def tient_les_comptes(self, qui: str) -> bool:
        return any(self.peut(qui, g) for g in GESTES)

    def _relire_comptes(self) -> Comptes:
        c = Comptes(self.etat.regles_comptables, self.etat.institution)
        c.entrees = self.m.ecritures_comptables()
        return c

    def _charger_comptes(self) -> Comptes:
        if self.etat.regles_comptables is None:
            raise Irregularite("Ce groupe a été créé avant les comptes : ses règles ne les prévoient pas")
        if self._comptes is None:
            c = self._relire_comptes()
            if fautes := self.controler_comptes():
                raise Irregularite(fautes[0])
            for e in c.entrees:
                c._appliquer(e)
            self._comptes = c
        return self._comptes

    def controler_comptes(self) -> list[str]:
        if self.etat.regles_comptables is None:
            return []
        c = self._relire_comptes()
        fautes = c.verifier()
        if self.etat.tete_comptes not in (None, c.tete):
            fautes.append("la fin du livre manque")
        return [f"Les comptes ont été modifiés hors de l'app. {x}" for x in fautes]

    def formes(self, qui: str) -> dict[str, Forme]:
        """What this person may do now."""
        c = self.comptes(qui)
        return {k: f for k, f in FORMES.items() if self.peut(qui, f.geste) and f.champs(c)}

    def ecrire_comptes(self, qui: str, forme: str, valeurs: dict) -> None:
        """Do one thing in the books, and keep it. All of it is kept, or none."""
        f, jour = FORMES[forme], self.m.aujourdhui()
        self._exiger(qui, f.geste)
        valeurs = verifier_saisie(f.champs(self.comptes(qui)), valeurs)
        with self._livre_ouvert(qui) as c:
            rang = len(c.entrees)
            f.faire(c, valeurs, jour, self._par or qui)
            if len(c.entrees) == rang:
                raise Irregularite("Il n'y a rien à inscrire")

    @contextmanager
    def _livre_ouvert(self, qui: str) -> Iterator[Comptes]:
        """The books, to write in along with something else. All of it is kept, or none."""
        c = self._charger_comptes()
        rang = len(c.entrees)
        try:
            with self.m.ecriture():
                yield c
                if len(c.entrees) > rang:
                    self.m.garder_comptes(c.entrees[rang:])
                    self._noter(qui, "comptes.ecrits", rang=len(c.entrees), empreinte=c.tete)
        except BaseException as e:
            self._comptes = None  # what was refused may have half changed them: read them again
            if isinstance(e, ValueError) and not isinstance(e, Irregularite):
                raise Irregularite("Les règles de ce groupe ne permettent pas cette opération") from e
            raise
