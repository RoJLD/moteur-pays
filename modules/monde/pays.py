"""The smallest country the world layer can link: today's debt projection, plus imports that follow activity.

Sales abroad lift activity like any other demand, through the same multiplier as public spending. A rate set by a union, or
caught from another country, changes what new borrowing costs and, when the country is given a brake, takes off its GDP
what a published model finds, year after year; that loss is the model's whole effect and goes through no multiplier. Money a union borrows for the country is spent:
it lifts activity and leaves the country's own balance alone, until its part of the interest comes. What prices make
the country buy abroad instead of at home is demand lost, through the same multiplier; consumer prices that leave their
path are inflation, the year they move. No country is named here.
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
    importations: float = 0.0  # imports over GDP; only needed when currencies move
    # What a point of rate takes off GDP, in %, one, two... years after it rose, the last value holding afterwards:
    # for the short rate, then for the long rate. Empty when rates do nothing to activity.
    frein_court: tuple[float, ...] = ()
    frein_long: tuple[float, ...] = ()

    @cached_property
    def reference(self) -> list[Annee]:
        return projeter(self.depart, self.trajectoire)

    def seul(self) -> list[Annee]:
        """The country with its own shock and nothing from abroad."""
        zero = (0.0,) * len(self.annees)
        return self._projeter(Recu(zero, zero))

    def repondre(self, recu: Recu) -> Rendu:
        annees = self._projeter(recu)
        # GDP is in money: prices that left their path are taken off, so that activity is a volume.
        prix = dict(zip(self.annees, recu.prix or (0.0,) * len(self.annees), strict=True))
        ecarts = {a.annee: a.pib / r.pib / (1 + prix.get(a.annee, 0.0)) - 1 for a, r in zip(annees, self.reference, strict=True)}
        activite = tuple(ecarts[a] for a in self.annees)
        return Rendu(tuple(self.elasticite * y for y in activite), activite, annees)

    def _projeter(self, recu: Recu) -> list[Annee]:
        """The country's shock with what comes from abroad: the activity its sales cause, and its union's rate."""
        x = self.reglages
        zero = (0.0,) * len(self.annees)
        series = (recu.exportations, recu.taux, recu.transferts or zero, recu.contributions or zero, recu.achats or zero)
        vendu, taux, verse, paye, achete = (dict(zip(self.annees, serie, strict=True)) for serie in series)
        # Prices come as a level; the projection takes the inflation of each year.
        niveaux = recu.prix or zero
        hausse = dict(
            zip(self.annees, ((1 + b) / (1 + a) - 1 for a, b in zip((0.0, *niveaux), niveaux, strict=False)), strict=True)
        )
        longs = dict(zip(self.annees, recu.taux_long or zero, strict=True))
        activite, taux_an, solde_an, prix_an, long_an = [], [], [], [], []
        # Rates away from their path, each projected year: the short one, then what the long one has beyond it.
        courts = [(x.taux_an[i] if x.taux_an else 0.0) + taux.get(a, 0.0) for i, a in enumerate(self.trajectoire.annees)]
        en_plus = [
            (x.taux_long_an[i] if x.taux_long_an else 0.0) + longs.get(a, 0.0) for i, a in enumerate(self.trajectoire.annees)
        ]
        frein = [
            _frein(courts, self.frein_court, i)
            + _frein([c + p for c, p in zip(courts, en_plus, strict=True)], self.frein_long, i)
            for i in range(len(courts))
        ]
        for i, annee in enumerate(self.trajectoire.annees):
            solde = x.solde_an[i] if x.solde_an else 0.0
            commerce = self.ouverture * vendu.get(annee, 0.0) - self.importations * achete.get(annee, 0.0)
            demande = self.multiplicateur * (commerce + verse.get(annee, 0.0) - solde)
            activite.append((x.activite_an[i] if x.activite_an else 0.0) + demande - frein[i])
            taux_an.append((x.taux_an[i] if x.taux_an else 0.0) + taux.get(annee, 0.0))
            solde_an.append(solde - paye.get(annee, 0.0))
            prix_an.append((x.prix_an[i] if x.prix_an else 0.0) + hausse.get(annee, 0.0))
            long_an.append((x.taux_long_an[i] if x.taux_long_an else 0.0) + longs.get(annee, 0.0))
        avec = replace(
            x,
            multiplicateur=self.multiplicateur,
            activite_an=tuple(activite),
            taux_an=tuple(taux_an),
            solde_an=tuple(solde_an),
            prix_an=tuple(prix_an) if recu.prix else x.prix_an,
            taux_long_an=tuple(long_an) if recu.taux_long else x.taux_long_an,
        )
        return projeter(self.depart, self.trajectoire, avec)


def _frein(taux: list[float], profil: tuple[float, ...], fin: int) -> float:
    """GDP lost in year `fin`, as a fraction, to every rise of the rate up to then, each by its age."""
    if not profil:
        return 0.0
    hausses = (b - a for a, b in zip([0.0, *taux], taux, strict=False))
    return sum(h * profil[min(fin - debut, len(profil) - 1)] for debut, h in enumerate(hausses) if debut <= fin)
