"""A general meeting written down afterwards: who came, who voted for whom, and what each vote gave.

Nothing is kept until the end. Each page sends back what was typed before, and the meeting is played again from it by
`modules/deliberation`, which refuses what the rules do not allow.
"""

import re
from collections import Counter
from functools import cached_property

from app.saisie import lire_saisie
from modules.deliberation.assemblees import Seance
from modules.deliberation.votes import ABSTENTION, CONTRE, POUR, SANS_APPORT, Departage
from modules.institution.institution import DISCUSSION, ELECTION, Institution, Reunion
from modules.registres.champs import CHOIX, LISTE, Champ
from modules.reglement import Irregularite

SANS_PART = "n'a pas voté"


class Tenue:
    def __init__(self, a: Institution, r: Reunion, formulaire, electeurs: dict[str, str]):
        self.a, self.r, self.f, self.electeurs = a, r, formulaire, electeurs
        self.tours: dict[str, int] = {}  # rounds to ask for, once the first one is known to settle nothing
        self.egalites: dict[str, tuple[str, ...]] = {}  # item to the candidates that the votes leave level

    @property
    def votes(self) -> list[dict]:
        return [p for p in self.r.points if p["genre"] != DISCUSSION]

    # --- Who came

    @property
    def presents(self) -> list[str]:
        coches = set(self.f.tous("present"))
        return [m for m in self.electeurs.values() if m in coches]

    @cached_property
    def champs_pouvoirs(self) -> tuple[Champ, ...]:
        noms = tuple(self.electeurs)
        ligne = (Champ("absent", "Absent", CHOIX, choix=noms), Champ("porteur", "Donne son pouvoir à", CHOIX, choix=noms))
        return (Champ("pouvoirs", "Pouvoir", LISTE, champs=ligne, obligatoire=False, raison="Un pouvoir par ligne"),)

    @property
    def pouvoirs(self) -> list[dict]:
        return lire_saisie(self.champs_pouvoirs, self.f)["pouvoirs"]

    def ouvrir(self) -> Seance:
        """The sitting with the people in it, before any vote."""
        president, secretaire = self.f["president"], self.f["secretaire"]
        if president not in self.presents:
            raise Irregularite("La personne qui a présidé doit être présente, et pouvoir voter")
        s = self.a.ouvrir_seance(self.r.code, president, secretaire or None)
        s.arriver(*self.presents)
        for x in self.pouvoirs:
            if set(x) != {"absent", "porteur"} or not set(x.values()) <= set(self.electeurs):
                raise Irregularite("Un pouvoir dit qui le donne, et à qui")
            s.donner_pouvoir(self.electeurs[x["absent"]], self.electeurs[x["porteur"]])
        return s

    # --- What was voted

    def votants(self, s: Seance) -> list[str]:
        return [m for m in self.electeurs.values() if m in s.presents or m in s.pouvoirs]

    def champs_exceptions(self, s: Seance, point: str) -> tuple[Champ, ...]:
        votants = set(self.votants(s))
        noms = tuple(n for n, m in self.electeurs.items() if m in votants)
        ligne = (
            Champ("membre", "Qui", CHOIX, choix=noms),
            Champ("vote", "Vote", CHOIX, choix=(POUR, CONTRE, ABSTENTION, SANS_PART)),
        )
        return (Champ(f"x-{point}", "Autre vote", LISTE, champs=ligne, obligatoire=False),)

    def exceptions(self, champ: Champ) -> list[dict]:
        return lire_saisie((champ,), self.f)[champ.code]

    def _publics(self, s: Seance, p: dict) -> dict[str, str]:
        commun = self.f[f"r.{p['code']}"]
        if not commun:
            return {}
        bulletins = dict.fromkeys(self.votants(s), commun)
        (champ,) = self.champs_exceptions(s, p["code"])
        for x in self.exceptions(champ):
            membre = self.electeurs.get(x.get("membre"))
            if membre not in bulletins or "vote" not in x:
                raise Irregularite(f"« {p['objet']} » : chaque autre vote dit de qui, et lequel")
            bulletins[membre] = x["vote"]
        if set(bulletins.values()) - {POUR, CONTRE, ABSTENTION, SANS_PART}:
            raise Irregularite("Vote inconnu")
        return {m: b for m, b in bulletins.items() if b != SANS_PART}

    def _secrets(self, s: Seance, p: dict, tour: int) -> dict[str, str | None]:
        """Counts read from the ballot box, dealt out to the voters: this pairing means nothing, and the minutes do not keep it."""
        bulletins, votants = [], self.votants(s)
        for qui in (*p["candidats"], None):
            n = self.f[nom_voix(p["code"], tour, qui)].strip() or "0"
            if not re.fullmatch(r"[0-9]{1,6}", n):
                raise Irregularite(f"« {p['objet']} » : un nombre de voix s'écrit en chiffres")
            bulletins += [qui] * int(n)
            if len(bulletins) > len(votants):
                raise Irregularite(f"« {p['objet']} » : plus de bulletins que de votants, qui sont {len(votants)}")
        return dict(zip(votants, bulletins, strict=False))

    def _elire(self, s: Seance, p: dict) -> None:
        code, tour, regle = p["code"], 1, s.issues[p["code"]].point.regle
        while bulletins := self._secrets(s, p, tour):
            voix = Counter(x for x in bulletins.values() if x)
            tete = tuple(x for x, n in voix.items() if n == max(voix.values()))
            apport = SANS_APPORT
            if len(tete) > 1 and regle.tours[tour - 1] == "relative" and "ordre" in regle.departage:
                self.egalites[code] = tete
                if (choisi := self.f[f"d.{code}"]) not in tete:
                    raise Irregularite(f"« {p['objet']} » : égalité. Dites qui l'emporte selon vos statuts")
                apport = Departage(ordre=(choisi, *(x for x in tete if x != choisi)))
            s.voter(code, bulletins, tour=tour, apport=apport)
            if not s._a_poursuivre(s.issues[code]):
                return
            tour += 1
            self.tours[code] = tour
            if nom_voix(code, tour, None) not in self.f.champs:
                raise Irregularite(f"« {p['objet']} » : personne n'a la majorité absolue. Indiquez les voix du tour suivant")

    def jouer(self) -> Seance:
        s = self.ouvrir()
        for p in self.votes:
            if p["genre"] == ELECTION:
                self._elire(s, p)
            elif bulletins := self._publics(s, p):
                s.voter(p["code"], bulletins)
        return s

    def lever(self) -> dict:
        return self.jouer().lever()


def nom_voix(point: str, tour: int, candidat: str | None) -> str:
    return f"v.{point}.{tour}.{candidat or 'blancs'}"
