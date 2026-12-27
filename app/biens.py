"""What the group owns, in the app: the list, the checks to make, the inventory, and the value lost each year, written in the books.

The rules are in `modules/agents/patrimoine`. Every member may read the list.
"""

from dataclasses import dataclass
from datetime import date

from app.chiffrage import Fiche
from app.comptes import montant_exact
from app.gestes import Geste, verifier_saisie
from modules.agents.patrimoine import REGLES, Patrimoine, ReglesPatrimoine, lire_regles_patrimoine
from modules.comptabilite.livre import Comptes
from modules.registres.champs import DATE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite, construire, lire_fiche

INVENTORIER, ECRIRE = "tenir", "ecrire"


class EtatBiens:
    def __init__(self):
        super().__init__()
        self.regles_biens: ReglesPatrimoine | None = None

    def _biens_ouverts(self, c, auteur, jour) -> None:
        self.regles_biens = construire(ReglesPatrimoine, lire_fiche(Fiche("patrimoine.toml", c["texte"])), "patrimoine")


@dataclass
class Reserve:
    """What a form works on: everything the group owns, or one good."""

    p: Patrimoine
    comptes: Comptes
    jour: date
    objet: str = ""

    @property
    def bien(self):
        return self.p.biens.get(self.objet)

    @property
    def present(self) -> bool:
        return self.bien is not None and self.bien.sorti is None

    @property
    def controles(self) -> tuple[str, ...]:
        return tuple(c["nom"] for c in self.p.regles.categories[self.bien.categorie].controles) if self.present else ()


def _entree(x: Reserve) -> tuple[Champ, ...]:
    return (
        Champ("nom", "Nom"),
        Champ("categorie", "Catégorie", "choix", choix=tuple(c.nom for c in x.p.regles.categories.values())),
        Champ("lieu", "Où il se trouve"),
        Champ("valeur", "Prix payé", NOMBRE, minimum=0),
        Champ("depuis", "En service depuis le", DATE),
        Champ("duree", "Durée d'usage, en années", NOMBRE, obligatoire=False, minimum=1, raison="Sans réponse, la durée usuelle de sa catégorie"),
    )  # fmt: skip


def _entrer(x: Reserve, v: dict, par: str) -> str:
    categorie = next(k for k, c in x.p.regles.categories.items() if c.nom == v["categorie"])
    if (duree := v.get("duree")) and duree != int(duree):
        raise Irregularite("Durée d'usage : un nombre entier")
    if v["depuis"] > x.jour:
        raise Irregularite("Un bien s'inscrit une fois en service")
    code = x.p.entrer(x.jour, x.comptes, v["nom"], categorie, v["lieu"], montant_exact(x.comptes, v["valeur"]), par, v["depuis"], duree and int(duree))  # fmt: skip
    return f"« {v['nom']} » est inscrit sous le numéro {code}. Si son achat n'est pas dans les comptes, enregistrez sa facture"


def _inventaire(x: Reserve) -> tuple[Champ, ...]:
    return tuple(Champ(b.code, f"{b.nom}, {b.lieu}", OUI_NON) for b in x.p.presents(x.jour))


def _inventorier(x: Reserve, v: dict, par: str) -> str:
    absents = [x.p.biens[k].nom for k in x.p.inventorier(x.jour, [k for k, vu in v.items() if vu], par)]
    return f"L'inventaire est fait. Introuvables : {', '.join(absents)}" if absents else "L'inventaire est fait, rien ne manque"


def _a_amortir(x: Reserve) -> bool:
    try:
        fin = x.comptes.exercice(x.comptes.annee(x.jour)).fin
    except Irregularite:
        return False
    return any(b.perdu(fin) > x.p.amortis.get(b.code, 0) for b in x.p.biens.values())


def _amortir(x: Reserve, v: dict, par: str) -> str:
    if not v["certain"]:
        raise Irregularite("Rien n'est fait tant que vous répondez non")
    return f"La perte de valeur de l'année est dans les comptes, écriture {x.p.amortir(x.comptes, x.jour, par)}"


GESTES_BIENS = {
    "entree": Geste("Inscrire un bien", INVENTORIER, _entree, _entrer, courante=True, depart=lambda x: {"depuis": x.jour}),
    "inventaire": Geste("Faire l'inventaire", INVENTORIER, _inventaire, _inventorier, "Répondez oui pour chaque bien que vous avez vu aujourd'hui.", True),
    "amortissement": Geste("Compter la perte de valeur de l'année", ECRIRE, lambda x: (Champ("certain", "Passer l'écriture dans les comptes", OUI_NON),) if _a_amortir(x) else (), _amortir),
}  # fmt: skip
GESTES_BIEN = {
    "controle": Geste("Noter un contrôle", INVENTORIER, lambda x: (Champ("controle", "Contrôle", "choix", choix=x.controles), Champ("resultat", "Résultat")) if x.controles else (), lambda x, v, par: x.p.controler(x.jour, x.objet, v["controle"], v["resultat"], par), courante=True),
    "lieu": Geste("Changer de lieu", INVENTORIER, lambda x: (Champ("lieu", "Où il se trouve"),) if x.present else (), lambda x, v, par: x.p.deplacer(x.jour, x.objet, v["lieu"], par), courante=True),
    "sortie": Geste("Sortir ce bien", ECRIRE, lambda x: (Champ("motif", "Vendu, volé, cassé"),) if x.present and x.p.regles.sortie else (), lambda x, v, par: x.p.sortir(x.jour, x.comptes, x.objet, v["motif"], par), "Ce qu'il valait encore devient une dépense dans les comptes. Le prix d'une vente s'enregistre à part."),
}  # fmt: skip


class ActionsBiens:
    def biens_possibles(self) -> dict[str, str]:
        """The rules that go with the books of this group. Chosen once: the list then depends on them."""
        if self.etat.regles_biens is not None or self.etat.regles_comptables is None:
            return {}
        return {f.stem: r.nom for f in sorted(REGLES.glob("*.toml")) if self._vont_ensemble(r := lire_regles_patrimoine(f))}

    def _vont_ensemble(self, r: ReglesPatrimoine) -> bool:
        chapitres = set(r.chapitres.values()) <= set(self.etat.regles_comptables.chapitres)
        comptes = [
            r.dotation,
            r.sortie or r.dotation,
            *(c for k in r.categories.values() for c in (k.compte, k.amortissement) if c),
        ]
        return chapitres and all(self._compte_existe(c) for c in comptes)

    def ouvrir_biens(self, qui: str, code: str) -> None:
        self._exiger(qui, "organiser")
        if code not in self.biens_possibles():
            raise Irregularite("Choisissez des règles dans la liste")
        self._noter(qui, "biens.ouverts", code=code, texte=(REGLES / f"{code}.toml").read_text(encoding="utf-8"))

    def _patrimoine(self) -> Patrimoine:
        if self.etat.regles_biens is None:
            raise Irregularite("Ce groupe ne tient pas la liste de ses biens")
        return self._relire_journal("biens", Patrimoine(self.etat.regles_biens))

    def biens(self, qui: str, objet: str = "", comptes: Comptes | None = None) -> Reserve:
        self._exiger(qui, "lire")
        x = Reserve(self._patrimoine(), comptes or self._charger_comptes(), self.m.aujourdhui(), objet)
        if objet and x.bien is None:
            raise Irregularite("Bien introuvable")
        return x

    def gestes_biens(self, qui: str, x: Reserve) -> dict[str, Geste]:
        gestes = GESTES_BIEN if x.objet else GESTES_BIENS
        return {k: f for k, f in gestes.items() if self.peut(qui, f.droit) and f.champs(x)}

    def agir_biens(self, qui: str, objet: str, acte: str, valeurs: dict) -> str | None:
        with self._livre_ouvert(qui) as comptes:
            x = self.biens(qui, objet, comptes)
            with self._journal_ouvert(qui, "biens", x.p):
                f = self.gestes_biens(qui, x).get(acte)
                if f is None:
                    raise Irregularite("Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant")
                return f.faire(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)

    def attentes_biens(self, personne: str) -> list[tuple[str, str, date | None]]:
        if self.etat.regles_biens is None or not self.peut(personne, INVENTORIER):
            return []
        return [(quoi, "/biens", quand) for quand, quoi in self._patrimoine().a_faire(self.m.aujourdhui())]
