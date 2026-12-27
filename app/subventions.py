"""The grants that follow a request: agreement, payments through the books, what it was used for, what must be given back.

A grant is kept with the request it comes from, sealed and erased the same way. What was paid stays in the books, under the
identifier of the account.
"""

import copy
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.achats import aujourdhui, geler_depense, plus_tard
from app.comptes import code, montant_exact, postes, tresorerie, un_choix
from app.gestes import Geste, verifier_saisie
from modules.achats.depense import Depense
from modules.achats.subvention import Convention, Subvention
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import DEPENSE, RECETTE
from modules.demarches.dossier import Dossier
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite

BENEFICIAIRE = "beneficiaire"  # in place of a right: what only the person who asked may do


@dataclass
class Guichet:
    """What a form works on. `s` is None until someone starts to follow the grant."""

    g: object
    comptes: Comptes
    jour: date
    dossier: Dossier
    s: Subvention | None = None

    @property
    def engagee(self) -> bool:
        return self.s is not None and self.s.depense is not None and not self.s._dernier("fin")

    def a_payer(self) -> dict[str, str]:
        factures = [self.comptes.factures[n] for n in self.s.depense.factures] if self.engagee else []
        return {f"{f.numero} {self.comptes.regles.ecrire_montant(f.reste)}": f.numero for f in factures if f.reste}


def geler(s: Subvention) -> dict:
    c = s.convention
    return {
        "objet": s.objet, "fin_exercice": s.fin_exercice, "cout": s.cout, "evenements": s.evenements, "depense": geler_depense(s.depense),
        "convention": c and {"jour": c.jour, "objet": c.objet, "versements": dict(c.versements), "proportionnelle": c.proportionnelle},
    }  # fmt: skip


def accordee(d: Dossier) -> Dossier:
    """The request with an exact amount, as the books want it."""
    exact = copy.copy(d)
    exact.evenements = [e | {"montant": Decimal(str(e["montant"]))} if e.get("montant") else e for e in d.evenements]
    return exact


def _suivi(x: Guichet) -> tuple[Champ, ...]:
    if x.s:
        return ()
    cout = Champ(
        "cout",
        "Coût prévu du projet",
        NOMBRE,
        minimum=0,
        obligatoire=False,
        raison="Vide si l'aide n'est pas pour un projet : aucun compte rendu n'est alors demandé",
    )
    return Champ("objet", "Objet"), Champ("fin", "Fin de l'exercice aidé", DATE), cout  # fmt: skip


def _suivre(x: Guichet, v: dict, par: str) -> None:
    cout = montant_exact(x.comptes, v["cout"]) if "cout" in v else None
    x.s = Subvention(x.g.etat.regles_subventions, accordee(x.dossier), v["objet"], v["fin"], cout)


def _convention(x: Guichet) -> tuple[Champ, ...]:
    if not x.s or x.s.convention or x.s.depense:
        return ()
    ligne = (Champ("jour", "Date", DATE), Champ("montant", "Montant", NOMBRE, minimum=0))
    suit = Champ("proportionnelle", "L'aide baisse si le projet coûte moins", OUI_NON)
    return Champ("objet", "Ce que l'aide permet de faire"), Champ("versements", "Versement prévu", LISTE, champs=ligne), suit


def _convenir(x: Guichet, v: dict, par: str) -> None:
    versements = defaultdict(Decimal)
    for y in v["versements"]:
        versements[y["jour"]] += montant_exact(x.comptes, y["montant"])
    x.s.convenir(x.jour, v["objet"], versements, v["proportionnelle"])


def _engagement(x: Guichet) -> tuple[Champ, ...]:
    if not x.s or x.s.depense or (x.s.convention_requise and not x.s.convention):
        return ()
    return un_choix("compte", "Compte de dépense", postes(x.comptes, DEPENSE, True))


def _ordre(x: Guichet) -> tuple[Champ, ...]:
    if not x.engagee or x.s.depense.du >= x.s.depense.promis:
        return ()
    return (Champ("montant", "Montant", NOMBRE, minimum=0),)


def _versement(x: Guichet) -> tuple[Champ, ...]:
    dus = tuple(x.a_payer()) if x.s else ()
    return (Champ("jour", "Versé le", DATE), *un_choix("numero", "Somme due", dus), *tresorerie(x.comptes)) if dus else ()


def _compte_rendu(x: Guichet) -> tuple[Champ, ...]:
    if not x.engagee or x.s.cout is None or x.s._dernier("compte rendu"):
        return ()
    autres = Champ("autres", "Autres recettes du projet", NOMBRE, minimum=0, raison="Ventes, autres aides. 0 s'il n'y en a pas")
    return Champ("depenses", "Ce que le projet a vraiment coûté", NOMBRE, minimum=0), autres


def _rendre_compte(x: Guichet, v: dict, par: str) -> str:
    du = x.s.rendre_compte(x.jour, montant_exact(x.comptes, v["depenses"]), montant_exact(x.comptes, v["autres"]))
    return f"D'après ce compte rendu, l'aide est de {x.s._dit(du)}"


def _reversement(x: Guichet) -> tuple[Champ, ...]:
    if not x.s or not x.s.a_rendre:
        return ()
    return *un_choix("compte", "Compte de recette", postes(x.comptes, RECETTE, True)), Champ("motif", "Pourquoi")


def _cloture(x: Guichet) -> tuple[Champ, ...]:
    if not x.engagee or x.a_payer() or x.s.a_rendre:
        return ()
    return (Champ("certain", "Plus rien ne sera versé", OUI_NON),)


def _clore(x: Guichet, v: dict, par: str) -> None:
    if not v["certain"]:
        raise Irregularite("Rien n'est fait tant que vous répondez non")
    x.s.terminer(x.jour, par)


GESTES_SUBVENTIONS = {
    "suivi": Geste("Suivre cette subvention", "engager", _suivi, _suivre, courante=True, depart=lambda x: {"objet": x.dossier.demarche.nom, "fin": x.jour.replace(month=12, day=31)}),
    "convention": Geste("Signer une convention", "engager", _convention, _convenir, "Les versements font en tout le montant accordé.", True, lambda x: {"objet": x.s.objet}),
    "engagement": Geste("Réserver l'argent", "engager", _engagement, lambda x, v, par: x.s.engager(x.jour, par, x.comptes, code(v["compte"])), "Selon vos règles, il faut assez de crédits au budget.", True),
    "ordre": Geste("Demander un versement", "ordonner", _ordre, lambda x, v, par: x.s.ordonner(x.jour, montant_exact(x.comptes, v["montant"]), par) and None, courante=True),
    "versement": Geste("Verser", "payer", _versement, lambda x, v, par: x.s.payer(v["jour"], code(v["numero"]), code(v["par"]), par, plus_tard(x, v)), "L'app ne déplace pas d'argent : elle garde ce qui a été versé.", True, aujourdhui),
    "compte-rendu": Geste("Rendre compte", BENEFICIAIRE, _compte_rendu, _rendre_compte, "Une seule fois : vérifiez vos chiffres.", True),
    "reversement": Geste("Réclamer ce qui n'a pas servi", "ordonner", _reversement, lambda x, v, par: x.s.reclamer(x.jour, code(v["compte"]), v["motif"], par) and None, courante=True),
    "fin": Geste("Terminer", "engager", _cloture, _clore, "Les crédits qui restent sont rendus au budget."),
}  # fmt: skip


class ActionsSubventions:
    def _guichet(self, numero: str) -> Guichet | None:
        """None when this request is not a grant: refused, not decided, without an amount, or a benefit paid each month."""
        regles = self.etat.regles_subventions
        if regles is None or self.etat.regles_comptables is None or self.etat.demandes.get(numero) is None:
            return None
        if numero in self.etat.demandes_effacees:
            return None
        d = self._dossier(numero)
        if self.suivi(numero, d) is not None:
            return None
        x = Guichet(self, self._charger_comptes(), self.m.aujourdhui(), d)
        if etapes := self._evenements_de(numero, "subvention"):
            y = etapes[-1]
            s = x.s = Subvention(regles, accordee(d), y["objet"], y["fin_exercice"], y["cout"])
            s.evenements, s.convention = y["evenements"], y["convention"] and Convention(**y["convention"])
            s.depense = Depense(x.comptes, **y["depense"]) if y["depense"] else None
            return x
        try:
            Subvention(regles, accordee(d), "", x.jour)
        except Irregularite:
            return None
        return x

    def _tient_les_subventions(self, qui: str, demandeur: str) -> bool:
        """Nobody handles the grant they asked for, nor that of an organisation they act for."""
        personne = self._par or qui
        return self.tient_les_comptes(qui) and demandeur not in {qui, personne, *self.representees(personne)}

    def subvention(self, qui: str, numero: str) -> Guichet:
        """What was granted and paid, without the answers of the request."""
        x = self._guichet(numero)
        self._exiger(qui, "lire")
        if x is None or not (qui == x.dossier.demandeur or self._tient_les_subventions(qui, x.dossier.demandeur)):
            raise Irregularite("Subvention introuvable")
        return x

    def subventions(self, qui: str) -> dict[str, Guichet]:
        """All those this person may see."""
        vues = {}
        for n, demandeur in reversed(self.etat.demandes.items()):
            if (qui == demandeur or self._tient_les_subventions(qui, demandeur)) and (x := self._guichet(n)):
                vues[n] = x
        return vues

    def _permise(self, qui: str, x: Guichet, f: Geste) -> bool:
        if f.droit == BENEFICIAIRE:
            return qui == x.dossier.demandeur
        return self.peut(qui, f.droit) and self._tient_les_subventions(qui, x.dossier.demandeur)

    def gestes_subvention(self, qui: str, x: Guichet) -> dict[str, Geste]:
        return {k: f for k, f in GESTES_SUBVENTIONS.items() if self._permise(qui, x, f) and f.champs(x)}

    def agir_subvention(self, qui: str, numero: str, acte: str, valeurs: dict) -> str | None:
        f = GESTES_SUBVENTIONS[acte]
        with self._livre_ouvert(qui):
            x = self.subvention(qui, numero)
            if not self._permise(qui, x, f):
                raise Irregularite("Votre rôle ne le permet pas")
            suite = f.faire(x, verifier_saisie(f.champs(x), valeurs), self._par or qui)
            self._sceller(qui, numero, "subvention", [geler(x.s)])
        return suite

    def subvention_finie(self, numero: str) -> bool:
        """Whether nothing keeps the request any longer. One that nobody started to follow does not."""
        x = self._guichet(numero)
        return x is None or x.s is None or (x.s._dernier("fin") is not None and not x.s.a_rendre)
