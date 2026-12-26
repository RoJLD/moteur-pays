"""What the books say, ready to read: the budget carried out, the accounts of the year, and the same money as flows.

Everything is computed from the register. Amounts are in the smallest unit of the currency, except in the shared ledger.
"""

import tomllib
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.comptabilite.budget import ajouter, total
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import ACTIF, CHARGE, DEPENSE, PASSIF, PIED, PRODUIT, RECETTE, prefixe
from socle.grand_livre import NON_PUBLIE, Ecriture, Jeu

RACINE = Path(__file__).parent.parent.parent
MOTS = {DEPENSE: "Dépenses", RECETTE: "Recettes"}


@dataclass(frozen=True)
class LigneBudget:
    section: str
    sens: str
    chapitre: str
    nom: str
    prevu: int  # commitments carried over included
    execute: int
    engage: int
    execute_ici: bool = True  # False when voted but never paid: a transfer, or a result carried over

    @property
    def reste(self) -> int:
        return self.prevu - self.execute - self.engage


def execution(comptes: Comptes, annee: int) -> list[LigneBudget]:
    """What was voted beside what was done, by section and chapter."""
    x, r, lignes = comptes.exercice(annee), comptes.regles, []
    prevu = ajouter(x.credits, x.restes)
    engage = {s: comptes._engages(x, s) for s in (DEPENSE, RECETTE)}
    for section in r.sections:
        for sens in (DEPENSE, RECETTE):
            for code, c in r.chapitres.items():
                if c.section != section:
                    continue
                montants = [total(t, sens, {code}) for t in (prevu, x.execute, engage[sens])]
                if any(montants):
                    lignes.append(LigneBudget(section, sens, code, c.nom, *montants, c.execute))
    return lignes


def alertes(comptes: Comptes, annee: int) -> list[str]:
    """Chapters spent beyond what was voted, where the rules allow it. Money set aside for a project is not spent."""
    de_cote = tuple(d.mise_de_cote for d in comptes.regles.dedies)
    execute, lues = comptes.exercice(annee).execute, []
    for x in execution(comptes, annee):
        exces = -x.reste - (total(execute, DEPENSE, {x.chapitre}, de_cote) if de_cote else 0)
        if x.sens == DEPENSE and exces > 0:
            lues.append(f"{x.nom} : {comptes.regles.ecrire_montant(exces)} de plus que prévu")
    return lues


def echeances(comptes: Comptes, jour: date) -> list[str]:
    """What the law wants done by a date, and is not done yet: a budget to vote, accounts to approve."""
    a_faire = []
    for x in comptes.exercices.values():
        if x.limite_vote and not x.vote and not x.clos and x.debut <= jour:
            a_faire.append((x.limite_vote, f"voter le budget {x.nom}"))
        if comptes.regles.limite_comptes and not x.clos and x.fin < jour:
            a_faire.append((date(x.fin.year + 1, *comptes.regles.limite_comptes), f"approuver et clore les comptes {x.nom}"))
    return [
        f"{'En retard, à faire' if limite < jour else 'À faire'} avant le {limite:%d/%m/%Y} : {quoi}"
        for limite, quoi in sorted(a_faire)
    ]


def balance(comptes: Comptes, annee: int) -> dict[str, tuple[int, int]]:
    """Debits and credits of every account during the year, before it is closed. Both columns add up to the same."""
    totaux: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for (a, compte, _), (d, c) in comptes.mouvements.items():
        if a == annee:
            totaux[compte][0] += d
            totaux[compte][1] += c
    return {k: tuple(v) for k, v in sorted(totaux.items())}


def compte_de_resultat(comptes: Comptes, annee: int) -> dict[str, dict[str, int]]:
    """Expenses and income of the year by group of accounts, and below them what was given without money."""
    r = comptes.regles
    groupes: dict[str, dict[str, int]] = {CHARGE: defaultdict(int), PRODUIT: defaultdict(int), PIED: defaultdict(int)}
    for compte, (d, c) in balance(comptes, annee).items():
        if (nature := r.nature(compte)) in groupes and d != c:
            groupes[nature][r.groupe(compte)] += c - d if nature == PRODUIT else d - c
    return {nature: dict(sorted(lignes.items())) for nature, lignes in groupes.items()}


def bilan(comptes: Comptes, annee: int) -> dict[str, dict[str, int]]:
    """What the body owns and owes at the end of a year. The result of a year still open has its own line, "" ."""
    r, soldes = comptes.regles, defaultdict(int)
    for table in (comptes.mouvements, comptes.clotures):
        for (a, compte, _), (d, c) in table.items():
            if a <= annee and r.nature(compte) not in (CHARGE, PRODUIT, PIED):
                soldes[compte] += d - c
    cotes: dict[str, dict[str, int]] = {ACTIF: defaultdict(int), PASSIF: defaultdict(int)}
    for compte, solde in soldes.items():
        # An account with others is an asset or a debt depending on its balance; the rest keeps its side, even negative.
        nature = r.nature(compte)
        cote = nature if nature in cotes else ACTIF if solde > 0 else PASSIF
        if solde:
            cotes[cote][r.groupe(compte)] += solde if cote == ACTIF else -solde
    if en_attente := sum(comptes.resultat(a) for a, x in comptes.exercices.items() if a <= annee and not x.clos):
        cotes[PASSIF][""] = en_attente
    return {cote: dict(sorted(lignes.items())) for cote, lignes in cotes.items()}


def en_flux(comptes: Comptes, annee: int, vote: bool = False) -> Jeu:
    """The year as flows of the shared ledger, in millions, so that this body can be read beside the others.

    `vote` gives the budget instead of what was done. Entries that move no money are left out.
    """
    r, x = comptes.regles, comptes.exercice(annee)
    if not r.flux:
        raise ValueError(f"{r.nom}: no table to read these accounts as flows (`flux`)")
    table = tomllib.loads((RACINE / r.flux).read_text(encoding="utf-8"))
    qui = comptes.institution.partition("/")[2] or comptes.institution
    sommes: dict[tuple, int] = defaultdict(int)
    for (sens, chapitre, compte), m in (x.credits if vote else x.execute).items():
        c = r.chapitres[chapitre]
        if c.ordre or not c.execute or prefixe(compte, table["hors_flux"]):
            continue
        if (p := prefixe(compte, table["comptes"])) is None:
            raise ValueError(f"{r.flux}: nothing says how to read account {compte}")
        regle = table["comptes"][p]
        autre = regle.get("autre", NON_PUBLIE)
        de, vers = (qui, autre) if sens == DEPENSE else (autre, qui)
        sommes[de, vers, regle["operation"], regle["nom"]] += m
    unite = 10 ** (r.decimales + 6)
    ecritures = [Ecriture(annee, de, vers, op, m / unite, detail=nom) for (de, vers, op, nom), m in sorted(sommes.items()) if m]
    return Jeu(f"{comptes.institution}, {x.nom}", "Registre comptable de l'institution", "vote" if vote else "execute", ecritures)


def _table(titres: list[str], lignes: list[list[str]]) -> str:
    droite = "|".join(["---", *["---:"] * (len(titres) - 1)])
    return "\n".join([f"| {' | '.join(titres)} |", f"|{droite}|", *(f"| {' | '.join(x)} |" for x in lignes)])


def rediger(comptes: Comptes, annee: int) -> str:
    """The accounts of a year on one page, in Markdown, to hand to the assembly."""
    x, r = comptes.exercice(annee), comptes.regles
    dit, nom = r.ecrire_montant, r.nom_compte
    page = [f"# Comptes {x.nom}, {comptes.institution}"]
    page.append(f"Clos le {x.clos:%d/%m/%Y}." if x.clos else "Exercice encore ouvert : ces chiffres peuvent changer.")
    page.append("## Budget prévu et réalisé" if x.vote else "## Réalisé, sans budget voté")
    lignes = execution(comptes, annee)
    for section, s in r.sections.items():
        for sens in (DEPENSE, RECETTE):
            if a_dire := [y for y in lignes if (y.section, y.sens) == (section, sens)]:
                corps = [
                    [
                        f"{y.chapitre} {y.nom}",
                        dit(y.prevu),
                        *([dit(y.execute), dit(y.engage)] if y.execute_ici else ["voté seulement", ""]),
                    ]
                    for y in a_dire
                ]
                somme = [sum(getattr(y, c) for y in a_dire) for c in ("prevu", "execute", "engage")]
                corps.append(["**Total**", *(dit(m) for m in somme)])
                page.append(_table([f"{s.nom}, {MOTS[sens].lower()}", "Prévu", "Réalisé", "Engagé, pas encore facturé"], corps))
    if a := alertes(comptes, annee):
        page.append("Dépassements :\n\n" + "\n".join(f"- {y}" for y in a))
    groupes = compte_de_resultat(comptes, annee)
    page.append("## Compte de résultat")
    for nature, titre in ((PRODUIT, "Produits"), (CHARGE, "Charges")):
        corps = [[f"{c} {nom(c)}", dit(m)] for c, m in groupes[nature].items()]
        page.append(_table([titre, "Montant"], [*corps, ["**Total**", dit(sum(groupes[nature].values()))]]))
    resultat = comptes.resultat(annee)
    page.append(f"{'Déficit' if resultat < 0 else 'Excédent'} de l'exercice : **{dit(abs(resultat))}**.")
    if groupes[PIED]:
        corps = [[f"{c} {nom(c)}", dit(abs(m))] for c, m in groupes[PIED].items()]
        page.append(_table(["Apports sans argent, pour mémoire", "Valeur"], corps))
    page.append(f"## Bilan au {x.fin:%d/%m/%Y}")
    for cote, titre in ((ACTIF, "Ce que l'institution possède"), (PASSIF, "D'où vient l'argent")):
        contenu = bilan(comptes, annee)[cote]
        corps = [[f"{c} {nom(c)}" if c else "Résultat de l'exercice ouvert", dit(m)] for c, m in contenu.items()]
        page.append(_table([titre, "Montant"], [*corps, ["**Total**", dit(sum(contenu.values()))]]))
    page.append(f"Empreinte du registre : `{comptes.tete}`")
    return "\n\n".join(page) + "\n"
