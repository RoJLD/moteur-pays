"""The smallest country the world layer can link: today's debt projection, plus imports that follow activity.

Sales abroad lift activity like any other demand, through the same multiplier as public spending. No country is named here.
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

    @cached_property
    def reference(self) -> list[Annee]:
        return projeter(self.depart, self.trajectoire)

    def reglages_avec(self, exportations: tuple[float, ...]) -> Reglages:
        """The country's shock with the activity it causes: its own budget, then what it sells abroad."""
        x = self.reglages
        activite = tuple(
            (x.activite_an[i] if x.activite_an else 0.0)
            + self.multiplicateur * (self.ouverture * vendu - (x.solde_an[i] if x.solde_an else 0.0))
            for i, vendu in enumerate(exportations)
        )
        return replace(x, multiplicateur=self.multiplicateur, activite_an=activite)

    def repondre(self, recu: Recu) -> Rendu:
        annees = projeter(self.depart, self.trajectoire, self.reglages_avec(recu.exportations))
        ecarts = (a.pib / r.pib - 1 for a, r in zip(annees, self.reference, strict=True))
        return Rendu(tuple(self.elasticite * y for y in ecarts), annees)
