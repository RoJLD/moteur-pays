"""Petitions, consultations and participatory budgets: what the group knows of them, and what people can do."""

import json
from dataclasses import dataclass, field
from datetime import date

from modules.participation.budget import Repartition, repartir
from modules.participation.consultations import Question, lire_reponses, separer
from modules.participation.regles import ReglesParticipation
from modules.reglement import Irregularite

OUVERTE, A_REPONDRE, REPONDUE, CLOSE = "ouverte", "en attente de réponse", "répondue", "close"
DEPOT, VOTE, CLOS = "dépôt des projets", "vote", "clos"
QUESTIONS_MAX, PROJETS_MAX, ENVELOPPE_MAX = 10, 200, 10**12


@dataclass
class Petition:
    code: str
    auteur: str
    jour: date
    titre: str
    texte: str
    fin: date  # last day to sign
    inscrits: int
    requis: int
    soutiens: set[str] = field(default_factory=set)
    atteinte: date | None = None  # stays, even if signatures are withdrawn later
    reponse_avant: date | None = None
    reponse: dict | None = None  # {auteur, jour, propos}

    def statut(self, jour: date) -> str:
        if self.reponse:
            return REPONDUE
        return A_REPONDRE if self.atteinte else OUVERTE if jour <= self.fin else CLOSE


@dataclass
class Consultation:
    code: str
    auteur: str
    jour: date
    titre: str
    texte: str
    questions: tuple[Question, ...]
    fin: date  # last day to answer
    close: bool = False
    participants: int = 0
    reponses: list[list[str]] | None = None  # by question; None when there were too few

    def statut(self, jour: date) -> str:
        return CLOSE if self.close else OUVERTE if jour <= self.fin else "à dépouiller"


@dataclass
class Projet:
    code: str
    auteur: str
    titre: str
    texte: str
    cout: int
    ecarte: str | None = None  # why it is not put to the vote


@dataclass
class Budget:
    code: str
    auteur: str
    jour: date
    titre: str
    texte: str
    enveloppe: int
    phase: str = DEPOT
    projets: dict[str, Projet] = field(default_factory=dict)
    resultat: Repartition | None = None

    def en_lice(self) -> list[Projet]:
        return [p for p in self.projets.values() if p.ecarte is None]

    def statut(self, jour: date) -> str:
        return self.phase


class EtatParticipation:
    def __init__(self):
        self.participation: ReglesParticipation | None = None  # none for a group founded before
        self.petitions: dict[str, Petition] = {}
        self.consultations: dict[str, Consultation] = {}
        self.budgets: dict[str, Budget] = {}

    def _petition_lancee(self, c, auteur, jour) -> None:
        regle, inscrits = self.participation.petition, len(self.mandats.titulaires("participer", jour))
        fin, requis = regle.duree.fin(jour), regle.requis(inscrits)
        self.petitions[c["code"]] = Petition(c["code"], auteur, jour, c["titre"], c["texte"], fin, inscrits, requis)
        self._soutenir(self.petitions[c["code"]], auteur, jour)

    def _soutenir(self, p: Petition, auteur: str, jour: date) -> None:
        p.soutiens.add(auteur)
        if p.atteinte is None and len(p.soutiens) >= p.requis:
            p.atteinte, p.reponse_avant = jour, self.participation.petition.reponse.fin(jour)

    def _petition_soutenue(self, c, auteur, jour) -> None:
        self._soutenir(self.petitions[c["petition"]], auteur, jour)

    def _petition_soutien_repris(self, c, auteur, jour) -> None:
        self.petitions[c["petition"]].soutiens.discard(auteur)

    def _petition_repondue(self, c, auteur, jour) -> None:
        self.petitions[c["petition"]].reponse = {"auteur": auteur, "jour": jour, "propos": c["propos"]}

    def _consultation_ouverte(self, c, auteur, jour) -> None:
        questions = tuple(Question(q["texte"], q["genre"], q["options"]) for q in c["questions"])
        fin = date.fromisoformat(c["fin"])
        self.consultations[c["code"]] = Consultation(c["code"], auteur, jour, c["titre"], c["texte"], questions, fin)

    def _consultation_close(self, c, auteur, jour) -> None:
        x = self.consultations[c["consultation"]]
        x.close, x.participants, x.reponses = True, c["participants"], c["reponses"]

    def _budget_ouvert(self, c, auteur, jour) -> None:
        self.budgets[c["code"]] = Budget(c["code"], auteur, jour, c["titre"], c["texte"], c["enveloppe"])

    def _projet_depose(self, c, auteur, jour) -> None:
        self.budgets[c["budget"]].projets[c["code"]] = Projet(c["code"], auteur, c["titre"], c["texte"], c["cout"])

    def _projet_ecarte(self, c, auteur, jour) -> None:
        self.budgets[c["budget"]].projets[c["projet"]].ecarte = c["motif"]

    def _budget_vote_ouvert(self, c, auteur, jour) -> None:
        self.budgets[c["budget"]].phase = VOTE

    def _budget_clos(self, c, auteur, jour) -> None:
        b = self.budgets[c["budget"]]
        couts = {p.code: p.cout for p in b.en_lice()}
        b.phase, b.resultat = CLOS, repartir(self.participation.budget.methode, b.enveloppe, couts, c["bulletins"])


class ActionsParticipation:
    def _participation(self) -> ReglesParticipation:
        if self.etat.participation is None:
            raise Irregularite("Ce groupe a été créé avant la participation : ses règles ne la prévoient pas")
        return self.etat.participation

    def _trouver(self, genre: str, code: str):
        if (x := getattr(self.etat, genre).get(code)) is None:
            raise Irregularite("Introuvable dans ce groupe")
        return x

    def titre_participation(self, code: str) -> str:
        genres = {"T": "petitions", "B": "budgets"}
        return self._trouver(genres.get(code[:1], "petitions"), code).titre

    def _titre(self, titre: str) -> str:
        titre = " ".join(titre.split())
        if not titre or len(titre) > 200:
            raise Irregularite("Il faut un titre, 200 caractères au plus")
        return titre

    # --- Petitions

    def lancer_petition(self, auteur: str, titre: str, texte: str) -> str:
        self._participation()
        self._exiger(auteur, "participer")
        code = f"T{len(self.etat.petitions) + 1}"
        self._noter(auteur, "petition.lancee", code=code, titre=self._titre(titre), texte=self._propos(texte, True))
        return code

    def soutenir(self, personne: str, code: str, soutien: bool = True) -> None:
        self._exiger(personne, "participer")
        p = self._trouver("petitions", code)
        if self.m.aujourdhui() > p.fin or p.reponse:
            raise Irregularite("Cette pétition n'est plus ouverte à la signature")
        if soutien == (personne in p.soutiens):
            raise Irregularite("Vous avez déjà signé" if soutien else "Vous n'avez pas signé")
        self._noter(personne, "petition.soutenue" if soutien else "petition.soutien_repris", petition=code)

    def repondre_petition(self, personne: str, code: str, propos: str) -> None:
        self._exiger(personne, "presider")
        p = self._trouver("petitions", code)
        if p.statut(self.m.aujourdhui()) != A_REPONDRE:
            raise Irregularite("On répond une fois, quand le nombre de signatures est atteint")
        self._noter(personne, "petition.repondue", petition=code, propos=self._propos(propos, True))

    # --- Consultations

    def ouvrir_consultation(self, auteur: str, titre: str, texte: str, questions: list[Question], fin: date | None) -> str:
        self._participation()
        self._exiger(auteur, "presider")
        if fin is None or fin < self.m.aujourdhui():
            raise Irregularite("Choisissez le dernier jour pour répondre, à partir d'aujourd'hui")
        if not 1 <= len(questions) <= QUESTIONS_MAX:
            raise Irregularite(f"Posez de 1 à {QUESTIONS_MAX} questions")
        code = f"C{len(self.etat.consultations) + 1}"
        posees = [{"texte": self._titre(q.texte), "genre": q.genre, "options": list(q.options)} for q in questions]
        self._noter(
            auteur, "consultation.ouverte", code=code, titre=self._titre(titre), texte=self._propos(texte, False),
            questions=posees, fin=fin.isoformat(),
        )  # fmt: skip
        return code

    def repondre(self, personne: str, code: str, reponses: list[list[str]]) -> None:
        self._exiger(personne, "participer")
        c = self._trouver("consultations", code)
        if c.statut(self.m.aujourdhui()) != OUVERTE:
            raise Irregularite("Cette consultation est terminée")
        self.m.voter_secretement(code, personne, json.dumps(lire_reponses(c.questions, reponses), ensure_ascii=False))

    def depouiller(self, personne: str, code: str) -> None:
        """Publish the answers once the time is over, or forget them if there are too few to stay anonymous."""
        self._exiger(personne, "presider")
        c = self._trouver("consultations", code)
        if c.close:
            raise Irregularite("Cette consultation est déjà dépouillée")
        if self.m.aujourdhui() <= c.fin:
            raise Irregularite(f"On peut répondre jusqu'au {c.fin:%d/%m/%Y} compris")
        with self.m.ecriture():
            votants, bulletins = self.m.vider_urne(code)
            assez = len(votants) >= self._participation().consultation.reponses_min
            reponses = separer(c.questions, [json.loads(b) for b in bulletins]) if assez else None
            self._noter(personne, "consultation.close", consultation=code, participants=len(votants), reponses=reponses)

    # --- Participatory budgets

    def ouvrir_budget(self, auteur: str, titre: str, texte: str, enveloppe: int) -> str:
        self._participation()
        self._exiger(auteur, "presider")
        if not 0 < enveloppe <= ENVELOPPE_MAX:
            raise Irregularite("Indiquez la somme à répartir, en euros entiers")
        code = f"B{len(self.etat.budgets) + 1}"
        propos = self._propos(texte, False)
        self._noter(auteur, "budget.ouvert", code=code, titre=self._titre(titre), texte=propos, enveloppe=enveloppe)
        return code

    def _budget(self, code: str, phase: str) -> Budget:
        b = self._trouver("budgets", code)
        if b.phase != phase:
            raise Irregularite(f"Ce budget en est à une autre étape : {b.phase}")
        return b

    def deposer_projet(self, auteur: str, code: str, titre: str, texte: str, cout: int) -> None:
        self._exiger(auteur, "participer")
        b = self._budget(code, DEPOT)
        if not 0 < cout <= b.enveloppe:
            raise Irregularite("Un projet a un coût en euros entiers, dans la limite de la somme à répartir")
        if len(b.projets) >= PROJETS_MAX:
            raise Irregularite(f"Un budget reçoit au plus {PROJETS_MAX} projets")
        self._noter(
            auteur, "projet.depose", budget=code, code=f"J{len(b.projets) + 1}", titre=self._titre(titre),
            texte=self._propos(texte, False), cout=cout,
        )  # fmt: skip

    def ecarter_projet(self, personne: str, code: str, projet: str, motif: str) -> None:
        self._exiger(personne, "presider")
        b = self._budget(code, DEPOT)
        if projet not in b.projets or b.projets[projet].ecarte is not None:
            raise Irregularite("Projet introuvable, ou déjà écarté")
        if not motif.strip():
            raise Irregularite("Dites pourquoi ce projet est écarté : tout le monde le lira")
        self._noter(personne, "projet.ecarte", budget=code, projet=projet, motif=self._propos(motif, True))

    def ouvrir_vote_budget(self, personne: str, code: str) -> None:
        self._exiger(personne, "presider")
        if not self._budget(code, DEPOT).en_lice():
            raise Irregularite("Aucun projet à mettre au vote")
        self._noter(personne, "budget.vote_ouvert", budget=code)

    def choisir_projets(self, personne: str, code: str, projets: list[str]) -> None:
        self._exiger(personne, "participer")
        b = self._budget(code, VOTE)
        if set(projets) - {p.code for p in b.en_lice()}:
            raise Irregularite("Un de ces projets n'est pas au vote")
        self.m.voter_secretement(code, personne, json.dumps(sorted(set(projets))))

    def clore_budget(self, personne: str, code: str) -> None:
        self._exiger(personne, "presider")
        self._budget(code, VOTE)
        with self.m.ecriture():
            _, bulletins = self.m.vider_urne(code)
            self._noter(personne, "budget.clos", budget=code, bulletins=[json.loads(b) for b in bulletins])

    # --- Towards a decision

    def brouillon(self, code: str) -> dict[str, str]:
        """A proposal started from a petition or from the outcome of a budget. The assembly still decides."""
        titre = self.titre_participation(code)
        if code in self.etat.petitions:
            p = self.etat.petitions[code]
            return {
                "origine": code,
                "titre": titre,
                "corps": p.texte,
                "expose": f"Pétition signée par {len(p.soutiens)} membres.",
            }
        b = self._budget(code, CLOS)
        lignes = [f"{b.projets[p].titre}, pour {b.projets[p].cout} euros." for p in b.resultat.finances]
        corps = "\n\n".join(["## Article 1", "Les projets suivants sont financés :", *lignes]) if lignes else ""
        expose = f"Résultat du budget participatif : {b.resultat.votants} votants, {b.resultat.depense} euros sur {b.enveloppe}."
        return {"origine": code, "titre": titre, "corps": corps, "expose": expose}
