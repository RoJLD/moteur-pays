"""What a reader of the register should ask about. Each finding is a question with its rule and date, never an accusation:
a missing line can be an oversight, a mistake in the register, or an exception these rules do not know.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import groupby

from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai
from modules.transparence.registre import GENRES, SIENNE, Action, Decision, Interet, Registre, Rencontre
from modules.transparence.regles import ReglesTransparence

RETARD, ABSENCE, CONFLIT, DISCORDANCE, SANS_AVIS = "retard", "absence", "conflit possible", "discordance", "avis manquant"
MARGE = 3  # days that two accounts of one meeting may differ by


@dataclass(frozen=True)
class Signalement:
    genre: str
    qui: str  # code of a person or a body
    quoi: str
    jour: date  # when it became due, or happened


def _mois_avant(jour: date, mois: int) -> date:
    rang = jour.year * 12 + jour.month - 1 - mois
    fin_du_mois = (date(rang // 12 + (rang % 12 == 11), (rang + 1) % 12 + 1, 1) - timedelta(days=1)).day
    return date(rang // 12, rang % 12 + 1, min(jour.day, fin_du_mois))


class Controle:
    """One register, read under one set of rules, as it stood at the end of a day."""

    def __init__(self, registre: Registre, regles: ReglesTransparence, jour: date, calendrier: Calendrier = CALENDRIER_ORDINAIRE):
        self.r, self.regles, self.jour, self.calendrier = registre, regles, jour, calendrier

    def _delai(self, delai: Delai | None, depart: date, fait_le: date | None, qui: str, quoi: str) -> list[Signalement]:
        """Late, still missing after the last day, or nothing to say. What was done later than `jour` is not known yet."""
        if delai is None or depart > self.jour:
            return []
        limite = delai.fin(depart, self.calendrier)
        if fait_le is not None and fait_le <= self.jour:
            return (
                [Signalement(RETARD, qui, f"{quoi}, {(fait_le - limite).days} jours après la limite", limite)]
                if fait_le > limite
                else []
            )
        return [Signalement(ABSENCE, qui, quoi, limite)] if self.jour > limite else []

    # --- Those who decide

    def declarations(self) -> list[Signalement]:
        sortie = []
        for code, p in self.r.responsables.items():
            jours = sorted(x.jour for x in self.r.declarations if x.responsable == code)
            entree = next((j for j in jours if p.fin is None or j < p.fin), None)
            sortie += self._delai(self.regles.depot, p.debut, entree, code, "Déclaration d'intérêts à l'entrée en fonctions")
            if p.fin:
                sortie_ = next((j for j in jours if j >= p.fin), None)
                sortie += self._delai(self.regles.fin_de_fonctions, p.fin, sortie_, code, "Déclaration à la fin des fonctions")
        for i in self.r.interets:
            p = self.r.responsables[i.responsable]
            if p.fin and i.debut >= p.fin:
                continue  # nothing to declare about what starts after leaving
            if i.fin and i.fin <= _mois_avant(p.debut, self.regles.interets_passes_mois):
                continue  # ended too long before
            nom = f"{GENRES[i.genre].capitalize()}, {self.r.organismes[i.organisme].nom}"
            if i.debut <= p.debut:
                sortie += self._delai(self.regles.depot, p.debut, i.declare_le, i.responsable, nom)
            else:
                sortie += self._delai(self.regles.modification, i.debut, i.declare_le, i.responsable, nom)
        for c in self.r.cadeaux:
            if self.regles.cadeau_seuil is not None and c.valeur >= self.regles.cadeau_seuil:
                quoi = f"Cadeau de {self.r.organismes[c.organisme].nom} : {c.objet}"
                sortie += self._delai(self.regles.cadeau, c.jour, c.declare_le, c.responsable, quoi)
        return sortie

    def reconversions(self) -> list[Signalement]:
        sortie = []
        for x in self.r.reconversions:
            fin = self.r.responsables[x.responsable].fin
            if fin is None or not fin <= x.jour <= self.jour or x.jour >= Delai(mois=self.regles.apres_fonctions_mois).fin(fin):
                continue
            if x.avis_le is None or x.avis_le > x.jour:
                quoi = f"Emploi chez {self.r.organismes[x.organisme].nom} commencé sans avis préalable"
                sortie.append(Signalement(SANS_AVIS, x.responsable, quoi, x.jour))
        return sortie

    # --- Conflicts

    def _vise(self, d: Decision, organisme: str) -> str | None:
        """How a decision bears on a body: by name, or through its whole sector."""
        if organisme in d.organismes:
            return "visé par le texte"
        return "de son secteur" if self.r.organismes[organisme].secteur in d.secteurs else None

    def interets_en_cause(self, d: Decision, personne: str) -> list[tuple[Interet, str]]:
        """The interests, held or recent, that the decision touches, whether declared or not."""
        depuis = _mois_avant(d.jour, self.regles.interets_passes_mois)
        return [
            (i, lien)
            for i in self.r.interets
            if i.responsable == personne and i.debut <= d.jour and (i.fin is None or i.fin > depuis)
            if (lien := self._vise(d, i.organisme))
        ]

    def a_deporter(self, code: str, personnes: list[str] | None = None) -> list[str]:
        """Who should ask whether to step aside, among those named or everyone in office that day."""
        d = self.r.decisions[code]
        if personnes is None:
            personnes = [c for c, p in self.r.responsables.items() if p.debut <= d.jour and (p.fin is None or d.jour < p.fin)]
        return [p for p in personnes if self.interets_en_cause(d, p)]

    def conflits(self) -> list[Signalement]:
        sortie = []
        for d in self.r.decisions.values():
            if d.jour > self.jour:
                continue
            for p in d.participants:
                for i, lien in self.interets_en_cause(d, p):
                    etat = "" if i.fin is None or i.fin > d.jour else f", terminé le {i.fin:%d/%m/%Y}"
                    cache = "" if i.declare_le and i.declare_le <= d.jour else ", non déclaré ce jour-là"
                    quoi = f"A pris part à « {d.titre} ». {GENRES[i.genre].capitalize()}, {self.r.organismes[i.organisme].nom}, {lien}{etat}{cache}"
                    sortie.append(Signalement(CONFLIT, p, quoi, d.jour))
        return sortie

    # --- Those who come to influence

    def _siennes(self, organisme: str) -> list[Action]:
        return sorted(
            (a for a in self.r.actions if a.organisme == organisme and a.initiative == SIENNE and a.jour <= self.jour),
            key=lambda a: a.jour,
        )

    def doit_s_inscrire_le(self, organisme: str) -> date | None:
        """The day of the contact that made registration compulsory."""
        n, jours = self.regles.seuil_actions, [a.jour for a in self._siennes(organisme)]
        if n is None:
            return None
        return next(
            (fin for debut, fin in zip(jours, jours[n - 1 :], strict=False) if debut > _mois_avant(fin, self.regles.seuil_mois)),
            None,
        )

    def _fin_de_periode(self, jour: date) -> date:
        mois = (jour.month - 1) // self.regles.bilan_mois * self.regles.bilan_mois + self.regles.bilan_mois
        return date(jour.year + mois // 12, mois % 12 + 1, 1) - timedelta(days=1)

    def representants(self) -> list[Signalement]:
        sortie = []
        for code in sorted({a.organisme for a in self.r.actions}):
            if (depart := self.doit_s_inscrire_le(code)) is None:
                continue
            inscrit = self.r.representant(code).inscrit_le
            quoi = "Inscription au répertoire des représentants d'intérêts"
            sortie += self._delai(self.regles.inscription, depart, inscrit, code, quoi)
            for fin, groupe in groupby(self._siennes(code), key=lambda a: self._fin_de_periode(a.jour)):
                actions = list(groupe)
                if fin < depart:
                    continue  # a period that ended before anyone had to register
                manque = [a for a in actions if a.declaree_le is None or a.declaree_le > self.jour]
                declarees = [a.declaree_le for a in actions if a not in manque]
                fait = None if manque else max(declarees)
                reste = f", {len(manque)} contacts sur {len(actions)} non déclarés" if manque else ""
                quoi = f"Bilan de la période finie le {fin:%d/%m/%Y}{reste}"
                sortie += self._delai(self.regles.bilan, fin, fait, code, quoi)
        return sortie

    def rencontres(self) -> list[Signalement]:
        sortie = []
        for x in self.r.rencontres:
            if x.jour > self.jour:
                continue
            nom = self.r.organismes[x.organisme].nom
            quoi = f"Publication de la rencontre du {x.jour:%d/%m/%Y} avec {nom}"
            sortie += self._delai(self.regles.publication_rencontre, x.jour, x.publiee_le, x.responsable, quoi)
            if self.regles.inscription_requise and not self.r.representant(x.organisme).inscrit(x.jour):
                sortie.append(Signalement(ABSENCE, x.responsable, f"A reçu {nom}, absent du répertoire ce jour-là", x.jour))
        return sortie

    def _public(self, x: Rencontre | Action) -> bool:
        jour = x.publiee_le if isinstance(x, Rencontre) else x.declaree_le
        return jour is not None and jour <= self.jour

    def apparier(self, tout: bool = False) -> tuple[list[tuple[Rencontre, Action]], list[Rencontre], list[Action]]:
        """Meetings told by both sides, by the diary alone, by the visitor alone. Closest dates are paired first.

        With `tout`, those the register knows of although neither side made them public are in too.
        """
        rencontres = [x for x in self.r.rencontres if x.jour <= self.jour and (tout or self._public(x))]
        actions = [x for x in self.r.actions if x.jour <= self.jour and (tout or self._public(x))]
        proches = sorted(
            (abs((x.jour - a.jour).days), i, j)
            for i, x in enumerate(rencontres)
            for j, a in enumerate(actions)
            if (x.responsable, x.organisme) == (a.responsable, a.organisme) and abs((x.jour - a.jour).days) <= MARGE
        )
        paires: dict[int, int] = {}
        for _, i, j in proches:
            if i not in paires and j not in paires.values():
                paires[i] = j
        return (
            [(rencontres[i], actions[j]) for i, j in sorted(paires.items())],
            [x for i, x in enumerate(rencontres) if i not in paires],
            [a for j, a in enumerate(actions) if j not in paires.values()],
        )

    def discordances(self) -> list[Signalement]:
        """What one side tells and the other does not, once the other had to."""
        sortie, (_, agenda_seul, visiteur_seul) = [], self.apparier()
        for x in agenda_seul:
            if self.regles.bilan is None or (depart := self.doit_s_inscrire_le(x.organisme)) is None:
                continue
            fin = self._fin_de_periode(x.jour)
            if fin >= depart and self.jour > self.regles.bilan.fin(fin, self.calendrier):
                nom = self.r.responsables[x.responsable].nom
                sortie.append(
                    Signalement(
                        DISCORDANCE, x.organisme, f"Rencontre avec {nom} dans l'agenda public, pas dans son bilan", x.jour
                    )
                )
        for a in visiteur_seul:
            delai = self.regles.publication_rencontre
            if delai is not None and self.jour > delai.fin(a.jour, self.calendrier):
                nom = self.r.organismes[a.organisme].nom
                sortie.append(
                    Signalement(DISCORDANCE, a.responsable, f"Contact déclaré par {nom}, absent de l'agenda public", a.jour)
                )
        return sortie

    # --- Everything

    def tout(self) -> list[Signalement]:
        lus = (
            self.declarations()
            + self.reconversions()
            + self.conflits()
            + self.representants()
            + self.rencontres()
            + self.discordances()
        )
        return sorted(dict.fromkeys(lus), key=lambda s: (s.jour, s.qui, s.quoi))


@dataclass(frozen=True)
class Empreinte:
    """Who was heard about a text before it was decided, counted once when both sides report it."""

    contacts: tuple[tuple[date, str, str, str, bool], ...]  # day, body, person met, what it was about, made public or not
    par_organisme: Counter
    concernes_absents: tuple[str, ...]  # named by the text and never heard

    @property
    def caches(self) -> int:
        return sum(not public for *_, public in self.contacts)


def empreinte(c: Controle, code: str) -> Empreinte:
    d = c.r.decisions[code]
    paires, agenda, visiteurs = c.apparier(tout=True)
    # One side may name the text and the other not: a pair counts as soon as one does.
    lus = [(x, c._public(x) or c._public(a)) for x, a in paires if code in (x.texte, a.texte)]
    lus += [(x, c._public(x)) for x in (*agenda, *visiteurs) if x.texte == code]
    contacts = sorted((x.jour, x.organisme, x.responsable, x.objet, public) for x, public in lus if x.jour <= d.jour)
    par_organisme = Counter(x[1] for x in contacts)
    return Empreinte(tuple(contacts), par_organisme, tuple(o for o in d.organismes if o not in par_organisme))


def publier(r: Registre, regles: ReglesTransparence, jour: date) -> list[dict]:
    """The declared interests as anyone may read them: what the rules protect is replaced, so that its absence is seen."""
    sortie = []
    for i in r.interets:
        if i.declare_le is None or i.declare_le > jour:
            continue
        ligne = {
            "responsable": r.responsables[i.responsable].nom, "organisme": r.organismes[i.organisme].nom, "genre": GENRES[i.genre],
            "debut": i.debut, "fin": i.fin, "montant": i.montant, "detail": i.detail, "tiers": i.tiers, "adresse": i.adresse,
            "declare_le": i.declare_le,
        }  # fmt: skip
        if inconnus := set(regles.masquer) - set(ligne):
            raise ValueError(f"unknown fields to hide: {', '.join(sorted(inconnus))}")
        sortie.append({k: "non publié" if k in regles.masquer and v else v for k, v in ligne.items() if v not in (None, "")})
    return sortie
