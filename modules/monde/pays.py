"""The smallest country the world layer can link: today's debt projection, plus imports that follow activity.

Sales abroad lift activity like any other demand, through the same multiplier as public spending. A rate set by a union
only changes what new borrowing costs: its effect on activity is left out. Money a union borrows for the country is spent:
it lifts activity and leaves the country's own balance alone, until its part of the interest comes. No country is named here.
"""

from dataclasses import dataclass, replace
from functools import cached_property

from modules.dette_publique.dynamique import Annee, Depart, Reglages, Trajectoire, projeter
from modules.monde.boucle import Recu, Rendu


@dataclass(frozen=True)
class PaysReduit:
    depart: Depart
    trajectoire: Trajectoire
    reglages: Reglages  # the country's own shock
    multiplicateur: float
    ouverture: float  # exports over GDP
    elasticite: float  # % of imports per % of GDP
    # The world's calendar. A country projected over more years hears nothing from abroad in the others.
    annees: tuple[int, ...]

    @cached_property
    def reference(self) -> list[Annee]:
        return projeter(self.depart, self.trajectoire)

    def seul(self) -> list[Annee]:
        """The country with its own shock and nothing from abroad."""
        zero = (0.0,) * len(self.annees)
        return self._projeter(Recu(zero, zero))

    def repondre(self, recu: Recu) -> Rendu:
        annees = self._projeter(recu)
        ecarts = {a.annee: a.pib / r.pib - 1 for a, r in zip(annees, self.reference, strict=True)}
        activite = tuple(ecarts[a] for a in self.annees)
        return Rendu(tuple(self.elasticite * y for y in activite), activite, annees)

    def _projeter(self, recu: Recu) -> list[Annee]:
        """The country's shock with what comes from abroad: the activity its sales cause, and its union's rate."""
        x = self.reglages
        zero = (0.0,) * len(self.annees)
        series = (recu.exportations, recu.taux, recu.transferts or zero, recu.contributions or zero)
        vendu, taux, verse, paye = (dict(zip(self.annees, serie, strict=True)) for serie in series)
        activite, taux_an, solde_an = [], [], []
        for i, annee in enumerate(self.trajectoire.annees):
            solde = x.solde_an[i] if x.solde_an else 0.0
            demande = self.multiplicateur * (self.ouverture * vendu.get(annee, 0.0) + verse.get(annee, 0.0) - solde)
            activite.append((x.activite_an[i] if x.activite_an else 0.0) + demande)
            taux_an.append((x.taux_an[i] if x.taux_an else 0.0) + taux.get(annee, 0.0))
            solde_an.append(solde - paye.get(annee, 0.0))
        avec = replace(
            x, multiplicateur=self.multiplicateur, activite_an=tuple(activite), taux_an=tuple(taux_an), solde_an=tuple(solde_an)
        )
        return projeter(self.depart, self.trajectoire, avec)
