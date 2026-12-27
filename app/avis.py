"""What each person should hear about: what waits for them, and what happened since they last looked.

Nothing is sent and nothing is stored about it. What happened is read in the events as they are followed, and what waits is worked out
from the state each time, so that it goes away by itself once done.
"""

from dataclasses import dataclass
from datetime import date

from app.achats import statut
from app.participation import A_REPONDRE, OUVERTE, VOTE
from modules.comptabilite.etats import echeances
from modules.comptabilite.livre import GESTES
from modules.comptabilite.regles import DEPENSE
from modules.comptabilite.tresorerie import retards
from modules.deliberation.actes import PUBLICATION
from modules.droits.mandats import DROITS, ORGANISER


@dataclass(frozen=True)
class Avis:
    rang: int
    jour: date
    acteurs: frozenset[str]  # who did it: they are not told
    pour: frozenset[str] | None  # who it is for, or None for the whole group
    texte: str
    lien: str


@dataclass(frozen=True)
class Tache:
    texte: str
    lien: str
    avant: date | None = None  # the last day to do it


class EtatAvis:
    def __init__(self):
        super().__init__()
        self.avis: list[Avis] = []
        self.arrivees: dict[str, int] = {}  # the event that gave each person their first role

    def _annoncer(self, e: dict) -> None:
        """Called once the event is taken into account."""
        faire = getattr(self, f"_dire_{e['genre'].replace('.', '_')}", None)
        if faire is None:
            return
        c, auteur = e["contenu"], e["auteur"]
        acteurs = frozenset(x for x in (auteur, c.get("par")) if x)
        for pour, texte, lien in faire(c, auteur):
            cible = None if pour is None else frozenset(pour)
            self.avis.append(Avis(e["rang"], date.fromisoformat(e["jour"]), acteurs, cible, texte, lien))

    # Each one gives (who it is for, what to say, where to go).

    def _dire_proposition_deposee(self, c, auteur):
        p = self.propositions[c["code"]]
        yield None, f"{auteur} propose « {p.texte.titre} »", f"/propositions/{p.code}"

    def _dire_amendement_depose(self, c, auteur):
        p = self.propositions[c["proposition"]]
        yield (
            {p.auteur},
            f"{auteur} propose l'amendement {c['numero']} à votre texte « {p.texte.titre} »",
            f"/propositions/{p.code}",
        )

    def _dire_argument_publie(self, c, auteur):
        p = self.propositions[c["proposition"]]
        quoi = {"pour": "un argument pour", "contre": "un argument contre", "question": "une question sur"}[c["sens"]]
        yield {p.auteur}, f"{auteur} publie {quoi} votre texte « {p.texte.titre} »", f"/propositions/{p.code}"

    def _dire_seance_convoquee(self, c, auteur):
        yield None, f"Une séance est convoquée le {date.fromisoformat(c['jour']):%d/%m/%Y}", f"/seances/{c['code']}"

    def _dire_seance_annulee(self, c, auteur):
        # The sitting no longer has a page, and its call would lead nowhere.
        lien = f"/seances/{c['seance']}"
        self.avis = [a for a in self.avis if a.lien != lien]
        yield None, "Une séance convoquée est annulée. Ses propositions reviennent en débat", "/seances"

    def _dire_seance_pouvoir(self, c, auteur):
        yield {c["porteur"]}, f"{auteur} vous confie son vote pour une séance", f"/seances/{c['seance']}"

    def _dire_seance_levee(self, c, auteur):
        v = self.seances[c["seance"]]
        yield None, f"Le procès-verbal de la séance du {v.convocation.seance:%d/%m/%Y} est prêt", f"/seances/{v.code}"
        for code, x in v.points.items():
            if x["amendement"] is None:
                p = self.propositions[code]
                suite = p.issue if p.decision == v.code else "de retour en débat, faute de vote"
                yield {p.auteur}, f"Votre texte « {p.texte.titre} » est {suite}", f"/propositions/{code}"

    def _dire_acte_formalite(self, c, auteur):
        if c["formalite"] == PUBLICATION:
            p = next(p for p in self.propositions.values() if p.numero == c["numero"])
            yield None, f"La décision {p.numero} est publiée : {p.final.titre}", f"/propositions/{p.code}"

    def _dire_petition_lancee(self, c, auteur):
        yield None, f"{auteur} lance la pétition « {c['titre']} »", f"/petitions/{c['code']}"

    def _dire_petition_repondue(self, c, auteur):
        p = self.petitions[c["petition"]]
        yield p.soutiens | {p.auteur}, f"Le groupe a répondu à la pétition « {p.titre} »", f"/petitions/{p.code}"

    def _dire_consultation_close(self, c, auteur):
        x = self.consultations[c["consultation"]]
        yield None, f"La consultation « {x.titre} » est dépouillée", f"/consultations/{x.code}"

    def _dire_budget_ouvert(self, c, auteur):
        yield None, f"Le budget participatif « {c['titre']} » attend vos projets", f"/budgets/{c['code']}"

    def _dire_projet_ecarte(self, c, auteur):
        p = self.budgets[c["budget"]].projets[c["projet"]]
        yield {p.auteur}, f"Votre projet « {p.titre} » est écarté : {c['motif']}", f"/budgets/{c['budget']}"

    def _dire_budget_clos(self, c, auteur):
        yield (
            None,
            f"Le résultat du budget participatif « {self.budgets[c['budget']].titre} » est connu",
            f"/budgets/{c['budget']}",
        )

    def _dire_document_verse(self, c, auteur):
        d = self.documents[c["code"]]
        if not self.serie(d).reserve:  # a reserved document is not even said to exist
            yield None, f"Un document est versé : {d.titre}", f"/documents/{d.code}"

    def _dire_impot_ouvert(self, c, auteur):
        yield None, f"Le groupe collecte un impôt : {self.impots[c['code']].impot.nom}", "/impots"

    def _dire_commune_convoquee(self, c, auteur):
        quand = date.fromisoformat(c["seance"])
        yield set(c["pour"]), f"Le conseil municipal est convoqué le {quand:%d/%m/%Y}", f"/commune/conseil/{c['code']}"

    def _dire_commune_publiee(self, c, auteur):
        yield None, f"{self.mairie.nom} a publié l'acte {c['numero']}", f"/commune/actes/{c['numero']}"

    def _dire_commune_signalee(self, c, auteur):
        yield set(c["pour"]), f"{self.mairie.nom} a du nouveau sur votre dossier", c["lien"]

    def _dire_achat_ecrit(self, c, auteur):
        if c.get("signe"):
            yield None, f"Le groupe a signé l'achat {c['achat']}", f"/achats/{c['achat']}"

    def _dire_association_ecrite(self, c, auteur):
        for cle, texte in (("convoquee", "est convoquée"), ("tenue", "a son procès-verbal")):
            if quand := c.get(cle):
                texte = f"L'assemblée générale du {date.fromisoformat(quand):%d/%m/%Y} {texte}"
                yield set(self.relies), texte, f"/association/assemblees/AG-{quand}"

        if numero := c.get("publiee"):
            yield set(self.relies), f"La décision {numero} est publiée", f"/association/decisions#{numero}"

    def _dire_institution_composee(self, c, auteur):
        yield None, "Les règles d'une institution sont composées pour le groupe", "/association"

    def _dire_membre_relie(self, c, auteur):
        if c["compte"]:
            yield {c["compte"]}, "Votre compte est relié à votre adhésion", "/association"

    def _dire_demande_ecrite(self, c, auteur):
        yield {self.demandes[c["demande"]]}, f"Votre demande {c['demande']} a avancé", f"/demandes/{c['demande']}"

    def _dire_demande_effacee(self, c, auteur):
        lien = f"/demandes/{c['demande']}"
        self.avis = [a for a in self.avis if a.lien != lien]
        return ()

    def _dire_demarche_ouverte(self, c, auteur):
        yield None, f"Une démarche est ouverte : {self.demarches[c['code']].demarche.nom}", f"/demarches/{c['code']}"

    def _dire_demarche_fermee(self, c, auteur):
        lien = f"/demarches/{c['code']}"
        self.avis = [a for a in self.avis if a.lien != lien]
        return ()

    def _dire_mandat_donne(self, c, auteur):
        role = self.droits.roles[c["role"]]["nom"]
        if c["personne"] in self.arrivees:
            yield {c["personne"]}, f"Vous recevez le rôle « {role} »", "/membres"
        self.arrivees.setdefault(c["personne"], self.rang)

    def _dire_mandat_clos(self, c, auteur):
        for m in self.mandats.liste:
            if m.code in c["codes"]:
                yield {m.personne}, f"Votre rôle « {self.droits.roles[m.role]['nom']} » prend fin", "/membres"

    def _dire_delegation_donnee(self, c, auteur):
        droits = ", ".join(DROITS[x] for x in c["droits"])
        yield {c["a"]}, f"{auteur} vous délègue ceci, jusqu'au {date.fromisoformat(c['fin']):%d/%m/%Y} : {droits}", "/moi"

    def _dire_representation_donnee(self, c, auteur):
        yield {c["personne"]}, f"Vous pouvez agir au nom de {c['organisation']}", "/moi"

    def _dire_pouvoirs_clos(self, c, auteur):
        for d in self.mandats.delegations:
            if d.code in c["codes"]:
                yield {d.de, d.a}, f"La délégation de {d.de} à {d.a} prend fin", "/moi"
        for r in self.mandats.representations:
            if r.code in c["codes"]:
                yield {r.personne}, f"Vous n'agissez plus au nom de {r.organisation}", "/moi"


class ActionsAvis:
    def avis_de(self, personne: str) -> tuple[list[Avis], list[Avis]]:
        """The new ones, then the last ones already seen, each with the latest first."""
        etat = self.etat
        lu, seulement_moi = self.m.lecture(personne)
        lu, arrivee = max(lu, etat.arrivees.get(personne, 0)), etat.arrivees.get(personne, 0)
        siens = [
            a
            for a in reversed(etat.avis)
            if a.rang > arrivee
            and personne not in a.acteurs
            and (personne in a.pour if a.pour is not None else not seulement_moi)
        ]
        return [a for a in siens if a.rang > lu], [a for a in siens if a.rang <= lu][:30]

    def marquer_lu(self, personne: str, rang: int) -> None:
        """Up to the event the page showed: what came since stays new."""
        self.m.noter_lecture(personne, rang=min(rang, self.etat.rang))

    def attentes(self, personne: str) -> list[Tache]:
        """What this person can do now and has not done, the most pressing first."""
        etat, jour = self.etat, self.m.aujourdhui()
        droits = {d for d in DROITS if self.peut(personne, d)}
        taches = [
            *self._attentes_seances(personne, droits, jour),
            *self._attentes_participation(personne, droits, jour),
            *self._attentes_actes(personne, droits),
            *self._attentes_demandes(personne, droits, jour),
            *self._attentes_comptes(personne, droits, jour),
            *self._attentes_association(personne, jour),
            *(
                Tache(*x)
                for x in (
                    *self.attentes_fiscales(personne),
                    *self.attentes_personnel(personne),
                    *self.attentes_biens(personne),
                    *self.attentes_commune(personne),
                    *self.attentes_echanges(personne),
                    *self.attentes_sante(personne),
                )
            ),
            *self._attentes_achats(personne, droits, jour),
        ]
        if "archiver" in droits:
            n = sum(self.eliminable(d) for d in etat.documents.values())
            if n:
                taches.append(
                    Tache(f"Trier ou éliminer {n} document{'s' if n > 1 else ''} dont le délai est passé", "/documents")
                )
        if self.alerte and ORGANISER in droits:
            taches.append(Tache(self.alerte, "/membres", jour))
        return sorted(taches, key=lambda t: t.avant or date.max)

    def _attentes_seances(self, personne, droits, jour):
        for v in self.etat.seances.values():
            lien, quand = f"/seances/{v.code}", v.convocation.seance
            if v.pv or quand < jour:
                continue
            if v.scrutin:
                if set(v.voix_de(personne)) - set(self.ont_vote(v)):
                    yield Tache("Voter : un vote est ouvert en séance", lien, jour)
            elif v.s:
                if personne in v.s.membres and personne not in v.s.presents and personne not in v.s.pouvoirs:
                    yield Tache("Rejoindre la séance en cours", lien, jour)
            elif "voter" in droits and personne not in v.pouvoirs_annonces:
                yield Tache(f"Venir à la séance du {quand:%d/%m/%Y}, ou confier votre vote", lien, quand)

    def _attentes_participation(self, personne, droits, jour):
        etat = self.etat
        for c in etat.consultations.values():
            if "participer" in droits and c.statut(jour) == OUVERTE and personne not in self.m.emarges(c.code):
                yield Tache(f"Répondre à la consultation « {c.titre} »", f"/consultations/{c.code}", c.fin)
            elif "presider" in droits and not c.close and jour > c.fin:
                yield Tache(f"Dépouiller la consultation « {c.titre} »", f"/consultations/{c.code}")
        for b in etat.budgets.values():
            if "participer" in droits and b.phase == VOTE and personne not in self.m.emarges(b.code):
                yield Tache(f"Choisir les projets du budget « {b.titre} »", f"/budgets/{b.code}")
        for p in etat.petitions.values():
            if "presider" in droits and p.statut(jour) == A_REPONDRE:
                yield Tache(f"Répondre à la pétition « {p.titre} »", f"/petitions/{p.code}", p.reponse_avant)

    def _attentes_demandes(self, personne, droits, jour):
        for code, d in self.mes_demandes(personne).items():
            attendues = [
                x for x in d._tous("pièces demandées") if jour <= x["limite"] and set(x["pieces"]) - d._recues()
            ]  # one that was sent since is no longer awaited
            if attendues and d.etat(jour).statut in ("incomplet", "instruction", "en retard"):
                yield Tache(f"Envoyer des pièces pour votre demande {code}", f"/demandes/{code}", attendues[-1]["limite"])
            if (s := self.suivi(code, d)) and s.attendue(jour):
                yield Tache(f"Déclarer votre situation pour la demande {code}", f"/demandes/{code}/declaration")
        if "instruire" in droits:
            for code, d in self.demandes_a_instruire(personne).items():
                if s := self.suivi(code, d):
                    yield from self._attentes_versements(code, s)
                if self.recours_en_attente(d):
                    yield Tache(f"Un recours est formé sur la demande {code}", f"/demandes/{code}")
                elif self.en_attente(d):
                    yield Tache(f"Répondre à la demande {code} : {d.demarche.nom}", f"/demandes/{code}", d.etat(jour).limite)
        n = len(self.registres(personne).a_effacer(jour)) if "tenir" in droits and self.etat.regles_registres else 0
        if n:
            yield Tache(f"Effacer {n} fiche{'s' if n > 1 else ''} dont le délai est passé", "/registres")

    def _attentes_versements(self, code, s):
        if dus := self.a_verser(s):
            quand = min(s.paiement_du(m) for x in dus for m in x["mois"])
            yield Tache(f"Verser ce qui est dû pour la demande {code}", f"/demandes/{code}", quand)
        if any(s._conteste(x) for x in self.dettes(s)):
            yield Tache(f"Répondre à la contestation d'un trop-perçu, demande {code}", f"/demandes/{code}")

    def _attentes_comptes(self, personne, droits, jour):
        if self.etat.regles_comptables is None or not droits & set(GESTES):
            return
        c = self.comptes(personne)
        if "payer" in droits:
            for f in retards(c, jour):
                yield Tache(
                    f"{'Payer' if f.sens == DEPENSE else 'Réclamer'} : {f.libelle}, en retard",
                    f"/comptes/reglement?sur={f.numero}",
                )
        if "cloturer" in droits:
            for x in echeances(c, jour):
                yield Tache(x, "/comptes")

    def _attentes_achats(self, personne, droits, jour):
        if not self.achats_prevus():
            return
        if self.etat.regles_achats and "engager" in droits:
            for n, x in self.achats(personne).items():
                info = x.m._dernier("information")
                if statut(x) == "à choisir":
                    yield Tache(f"Choisir une entreprise pour l'achat {n} : {x.m.objet}", f"/achats/{n}")
                elif statut(x) == "à signer" and not (info and (fin := x.m.signable_apres()) and jour <= fin):
                    yield Tache(f"Faire avancer l'achat {n}, une entreprise est choisie : {x.m.objet}", f"/achats/{n}")
        for n, x in self.subventions(personne).items():
            lien = f"/subventions/{n}"
            if x.dossier.demandeur != personne:
                if x.s is None and "engager" in droits:
                    yield Tache(f"Suivre le versement de la subvention {n}", lien)
            elif x.engagee and x.s.verse and (limite := x.s.compte_rendu_avant()) and not x.s._dernier("compte rendu"):
                yield Tache("Dire à quoi votre subvention a servi", lien, limite)

    def _attentes_association(self, personne, jour):
        if self.etat.statuts is None:
            return
        if not self.fondee():
            if "fondation" in self.actes_possibles(personne):
                yield Tache(f"Créer l'{self.sorte()} : sa fiche et son premier bureau", "/association/fondation")
            return
        if (membre := self.membre_de(personne)) is None:
            return
        a = self.association(personne)
        for x in getattr(a, "appels", {}).values():
            if x.membre == membre and (reste := x.reste(jour)) > 0:
                yield Tache(f"Régler votre cotisation : {a.comptes.regles.ecrire_montant(reste)}", "/association", x.echeance)
        for r in a.reunions.values():
            if r.pv is None and r.seance >= jour and a.empechement(membre, r.seance) is None:
                lien = f"/association/assemblees/{r.code}"
                yield Tache("Venir à l'assemblée générale, ou donner un pouvoir", lien, r.seance)
        if self.tient_l_association(personne):
            livre = set(echeances(a.comptes, jour))  # already said to those who keep the books
            for limite, texte in a.a_faire(jour):
                if texte not in livre:
                    yield Tache(texte, "/association", limite)

    def _attentes_actes(self, personne, droits):
        for p in self.etat.propositions.values():
            lien = f"/propositions/{p.code}"
            if p.issue == "adoptée" and p.numero is None and "signer" in droits:
                yield Tache(f"Signer la décision « {p.final.titre} »", lien)
            if p.numero and not p.publiee and "publier" in droits:
                yield Tache(f"Publier la décision {p.numero}, « {p.final.titre} »", lien)
            if p.auteur == personne and self.regle_a_accorder(p):
                yield Tache(f"Refaire le chiffrage de « {p.final.titre} », qui a changé pendant le vote", lien)
