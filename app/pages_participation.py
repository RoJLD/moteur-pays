"""The pages of petitions, consultations and participatory budgets."""

from app.html import e, euros, jour, paragraphes, pluriel
from app.participation import A_REPONDRE, CLOS, DEPOT, OUVERTE, VOTE, Budget, Consultation, Petition
from modules.participation.budget import METHODES
from modules.participation.consultations import AVIS, GENRES, LIBRE, PLUSIEURS, UN, Question, compter

QUESTIONS_PROPOSEES = 5


class PagesParticipation:
    @staticmethod
    def chemin_participation(code: str) -> str:
        return {"T": "/petitions/", "C": "/consultations/", "B": "/budgets/"}[code[0]] + code

    def participation(self, compte: str) -> str:
        etat, aujourdhui = self.g.etat, self.g.m.aujourdhui()
        participe, preside = self.g.peut(compte, "participer"), self.g.peut(compte, "presider")
        corps = "<h1>Participation</h1><p>Entre deux votes, chacun peut lancer une pétition, répondre à une consultation ou choisir des projets.</p>"
        sections = (
            ("Pétitions", etat.petitions, participe, "/petitions/nouvelle", "Lancer une pétition"),
            ("Consultations", etat.consultations, preside, "/consultations/nouvelle", "Ouvrir une consultation"),
            ("Budgets participatifs", etat.budgets, preside, "/budgets/nouveau", "Ouvrir un budget participatif"),
        )
        for titre, contenu, peut, adresse, bouton in sections:
            corps += f"<h2>{titre}</h2>"
            if peut:
                corps += f'<div class="rangee"><a class="bouton" href="{adresse}">{bouton}</a></div>'
            lignes = "".join(
                f'<li><a href="{self.chemin_participation(x.code)}">{e(x.titre)}</a> <span class="statut">{x.statut(aujourdhui)}</span>'
                f"<br><small>{e(self._resume(x))}</small></li>"
                for x in reversed(contenu.values())
            )
            corps += f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Rien pour l'instant.</p>"
        return self.cadre("Participation", corps, compte, ici="/participation")

    def _resume(self, x: Petition | Consultation | Budget) -> str:
        if isinstance(x, Petition):
            return f"{len(x.soutiens)} signatures sur {x.requis} nécessaires, jusqu'au {jour(x.fin)}"
        if isinstance(x, Consultation):
            return f"{', '.join(pluriel(len(x.questions), 'question'))}, jusqu'au {jour(x.fin)}"
        return ", ".join([euros(x.enveloppe), *pluriel(len(x.projets), "projet")])

    def _tete(self, x, qui: str) -> str:
        statut = x.statut(self.g.m.aujourdhui())
        return (
            f"<h1>{e(x.titre)}</h1><p><span class=statut>{statut[:1].upper()}{statut[1:]}</span> <small>{qui} {x.auteur} le {jour(x.jour)}</small></p>"
            + paragraphes(x.texte)
        )

    # --- Petitions

    def nouvelle_petition(self, compte: str, jeton: str, saisie=None, message=None) -> str:
        s, regle = saisie or {}, self.g.etat.participation.petition
        inscrits = len(self.g.etat.mandats.titulaires("participer", self.g.m.aujourdhui()))
        contenu = self.champ("titre", "Ce que vous demandez", s.get("titre", "")) + self.champ(
            "texte", "Expliquez votre demande", s.get("texte", ""), lignes="petit"
        )
        corps = (
            f"<h1>Lancer une pétition</h1><p>Il faudra {regle.requis(inscrits)} signatures sur {inscrits} personnes avant le "
            f"{jour(regle.duree.fin(self.g.m.aujourdhui()))} compris. Le groupe devra alors vous répondre. Vous signez en la lançant.</p>"
            + self.formulaire("/petitions", jeton, contenu + "<p>", "Lancer la pétition", True)
        )
        return self.cadre("Lancer une pétition", corps, compte, message)

    def petition(self, compte: str, jeton: str, p: Petition, message=None) -> str:
        base, aujourdhui, f = f"/petitions/{p.code}", self.g.m.aujourdhui(), self.formulaire
        corps = self._tete(p, "Lancée par")
        corps += f'<div class="lavis"><h2>{len(p.soutiens)} signatures sur {p.requis} nécessaires</h2><progress max="{p.requis}" value="{min(len(p.soutiens), p.requis)}"></progress><p>'
        if p.atteinte:
            corps += f"Seuil atteint le {jour(p.atteinte)}."
            if not p.reponse:
                retard = " Cette date est dépassée." if aujourdhui > p.reponse_avant else ""
                corps += f" Le groupe doit répondre au plus tard le {jour(p.reponse_avant)}.{retard}"
        else:
            corps += f"On peut signer jusqu'au {jour(p.fin)} compris. Les noms des signataires ne sont pas affichés."
        corps += "</p>"
        if self.g.peut(compte, "participer") and aujourdhui <= p.fin and not p.reponse:
            deja = compte in p.soutiens
            action = f(
                f"{base}/{'retirer' if deja else 'signer'}", jeton, "", "Retirer ma signature" if deja else "Signer", not deja
            )
            corps += f'<div class="rangee">{action}</div>'
        corps += "</div>"
        if p.reponse:
            corps += f"<h2>Réponse du groupe</h2>{paragraphes(p.reponse['propos'])}<p><small>{p.reponse['auteur']}, le {jour(p.reponse['jour'])}</small></p>"
        elif p.statut(aujourdhui) == A_REPONDRE and self.g.peut(compte, "presider"):
            corps += "<h2>Répondre</h2>" + f(
                f"{base}/repondre",
                jeton,
                self.champ("propos", "Réponse du groupe", lignes="petit") + "<p>",
                "Publier la réponse",
                True,
            )
        return self.cadre(p.titre, corps + self._suites(compte, p.code), compte, message)

    def _suites(self, compte: str, code: str) -> str:
        nees = [p for p in self.g.etat.propositions.values() if p.origine == code]
        corps = "".join(
            f'<li><a href="/propositions/{p.code}">{e(p.texte.titre)}</a> <span class="statut">{p.statut}</span></li>'
            for p in nees
        )
        corps = f'<h2>Propositions qui en sont nées</h2><ul class="liste">{corps}</ul>' if corps else ""
        if self.g.peut(compte, "proposer"):
            corps += f'<div class="rangee"><a class="bouton" href="/propositions/nouvelle?depuis={code}">En faire une proposition</a></div>'
        return corps

    # --- Consultations

    def nouvelle_consultation(self, compte: str, jeton: str, saisie=None, message=None) -> str:
        s = saisie or {}
        contenu = self.champ("titre", "Titre", s.get("titre", "")) + self.champ(
            "texte", "Ce qu'il faut savoir pour répondre", s.get("texte", ""), lignes="petit", requis=False
        )
        contenu += self.champ("fin", "Dernier jour pour répondre", s.get("fin", ""), type_="date")
        questions = s.get("questions") or []
        for i in range(QUESTIONS_PROPOSEES):
            texte, genre, options = questions[i] if i < len(questions) else ("", UN, "")
            bloc = (
                self.champ(f"q{i}", f"Question {i + 1}", texte, requis=i == 0)
                + f'<label for="g{i}">Type de réponse</label>{self.liste(f"g{i}", GENRES, genre)}'
                + self.champ(
                    f"o{i}", "Réponses possibles, une par ligne", options, "Seulement pour les listes.", "petit", requis=False
                )
            )
            contenu += (
                bloc if i == 0 else f"<details{' open' if texte else ''}><summary>Question {i + 1}</summary>{bloc}</details>"
            )
        corps = "<h1>Ouvrir une consultation</h1>" + self.formulaire(
            "/consultations", jeton, contenu + "<p>", "Ouvrir la consultation", True
        )
        return self.cadre("Ouvrir une consultation", corps, compte, message)

    def consultation(self, compte: str, jeton: str, c: Consultation, message=None) -> str:
        base, statut, f = f"/consultations/{c.code}", c.statut(self.g.m.aujourdhui()), self.formulaire
        minimum = self.g.etat.participation.consultation.reponses_min
        corps = self._tete(c, "Ouverte par")
        if c.close:
            corps += f"<p>{c.participants} réponses reçues.</p>"
            if c.reponses is None:
                corps += f"<p>Il en fallait au moins {minimum} pour que personne ne soit reconnu : elles ont été effacées sans être lues.</p>"
            else:
                corps += "".join(self._resultat(q, r, c.participants) for q, r in zip(c.questions, c.reponses, strict=True))
            return self.cadre(c.titre, corps, compte, message)
        recues = self.g.m.emarges(c.code)
        corps += f"<p>{len(recues)} réponses reçues, jusqu'au {jour(c.fin)} compris. Le groupe sait qui a répondu, pas ce que chacun a répondu.</p>"
        if compte in recues:
            corps += '<p class="message bon">Votre réponse est déposée. Elle ne se reprend pas.</p>'
        elif statut == OUVERTE and self.g.peut(compte, "participer"):
            contenu = "".join(self._question(i, q) for i, q in enumerate(c.questions))
            corps += f(f"{base}/repondre", jeton, contenu + "<p>", "Envoyer ma réponse", True)
        if statut != OUVERTE and self.g.peut(compte, "presider"):
            corps += f'<div class="rangee">{f(f"{base}/depouiller", jeton, "", "Dépouiller", True)}</div>'
        return self.cadre(c.titre, corps, compte, message)

    @staticmethod
    def _question(i: int, q: Question) -> str:
        if q.genre == LIBRE:
            return f'<label for="r{i}">{e(q.texte)}</label><textarea name="r{i}" id="r{i}"></textarea><small>N\'écrivez rien qui vous fasse reconnaître : votre réponse sera publiée telle quelle.</small>'
        type_ = "checkbox" if q.genre == PLUSIEURS else "radio"
        choix = "".join(
            f'<label class="choix"><input type="{type_}" name="r{i}" value="{e(o)}">{e(o)}</label>' for o in q.options
        )
        return f"<fieldset><legend>{e(q.texte)}</legend>{choix}</fieldset>"

    @staticmethod
    def _resultat(q: Question, reponses: list[str], participants: int) -> str:
        corps = f"<h2>{e(q.texte)}</h2>"
        if q.genre == LIBRE:
            return corps + ("".join(f'<div class="avis">{e(x)}</div>' for x in reponses) or "<p>Aucune réponse écrite.</p>")
        base = len(reponses) if q.genre in (UN, AVIS) else participants
        lignes = "".join(
            f"<tr><td>{e(o)}</td><td>{n}</td><td>{round(100 * n / base) if base else 0} %</td></tr>"
            for o, n in compter(q, reponses)
        )
        de = (
            "de ceux qui ont répondu à la question" if q.genre in (UN, AVIS) else "des participants, plusieurs réponses possibles"
        )
        return (
            corps
            + f"<table><tr><th>Réponse</th><th>Voix</th><th>Part</th></tr>{lignes}</table><p><small>En part {de}.</small></p>"
        )

    # --- Participatory budgets

    def nouveau_budget(self, compte: str, jeton: str, saisie=None, message=None) -> str:
        s = saisie or {}
        contenu = (
            self.champ("titre", "Titre", s.get("titre", ""))
            + self.champ("texte", "Quels projets peut-on proposer ?", s.get("texte", ""), lignes="petit", requis=False)
            + self.champ("enveloppe", "Somme à répartir, en euros", s.get("enveloppe", ""), type_="number")
        )
        corps = f"<h1>Ouvrir un budget participatif</h1><p>{self._methode()}</p>" + self.formulaire(
            "/budgets", jeton, contenu + "<p>", "Ouvrir au dépôt des projets", True
        )
        return self.cadre("Ouvrir un budget participatif", corps, compte, message)

    def _methode(self) -> str:
        methode = self.g.etat.participation.budget.methode
        detail = {
            "majoritaire": "On finance les projets dans l'ordre des voix, tant qu'il reste assez d'argent.",
            "parts_egales": "Chaque votant reçoit la même part du budget, et un projet est financé quand ses soutiens peuvent le payer ensemble. Une majorité ne peut donc pas tout prendre. Ce qui reste va aux projets les plus soutenus.",
        }[methode]
        return f"<b>{METHODES[methode]}.</b> {detail}"

    def budget(self, compte: str, jeton: str, b: Budget, message=None) -> str:
        base, f = f"/budgets/{b.code}", self.formulaire
        participe, preside = self.g.peut(compte, "participer"), self.g.peut(compte, "presider")
        corps = self._tete(b, "Ouvert par") + f"<p><b>{euros(b.enveloppe)}</b> à répartir.</p><p>{self._methode()}</p>"
        if b.phase == CLOS:
            return self.cadre(b.titre, corps + self._bilan(b) + self._suites(compte, b.code), compte, message)
        if b.phase == VOTE:
            votes = self.g.m.emarges(b.code)
            corps += f"<h2>Vote</h2><p>{len(votes)} bulletins déposés. Le vote est secret.</p>"
            if compte in votes:
                corps += '<p class="message bon">Votre bulletin est déposé. Il ne se reprend pas.</p>'
            elif participe:
                cases = "".join(
                    f'<label class="choix"><input type="checkbox" name="projet" value="{p.code}"><span>{e(p.titre)}, {euros(p.cout)}</span></label>'
                    for p in b.en_lice()
                )
                corps += "<p>Cochez tous les projets que vous soutenez, sans vous soucier du total.</p>" + f(
                    f"{base}/choisir", jeton, cases + "<p>", "Déposer mon bulletin", True
                )
            if preside:
                corps += f'<div class="rangee">{f(f"{base}/clore", jeton, "", "Clore le vote et compter")}</div>'
        corps += "<h2>Projets</h2>"
        for p in b.projets.values():
            corps += f"<h3>{e(p.titre)}, {euros(p.cout)}</h3>{paragraphes(p.texte)}<p><small>Proposé par {p.auteur}</small></p>"
            if p.ecarte is not None:
                corps += f'<div class="avis"><b>Écarté du vote</b> : {e(p.ecarte)}</div>'
            elif preside and b.phase == DEPOT:
                motif = '<label>Pourquoi<textarea name="motif" required></textarea></label>'
                corps += f"<details><summary>Écarter ce projet</summary>{f(f'{base}/ecarter', jeton, self.cache(projet=p.code) + motif, 'Écarter')}</details>"
        corps += "" if b.projets else "<p>Aucun projet pour l'instant.</p>"
        if b.phase == DEPOT:
            if participe:
                contenu = (
                    self.champ("titre", "Nom du projet")
                    + self.champ("texte", "À quoi il sert", lignes="petit", requis=False)
                    + self.champ("cout", "Coût, en euros", type_="number")
                )
                corps += f'<div class="lavis"><h2>Proposer un projet</h2>{f(f"{base}/projets", jeton, contenu + "<p>", "Proposer ce projet", True)}</div>'
            if preside and b.en_lice():
                corps += f'<div class="rangee">{f(f"{base}/voter", jeton, "", "Fermer le dépôt et ouvrir le vote")}</div>'
        return self.cadre(b.titre, corps, compte, message)

    @staticmethod
    def _bilan(b: Budget) -> str:
        r = b.resultat
        corps = f"<h2>Résultat</h2><p>{r.votants} votants. {euros(r.depense)} attribués, {euros(r.reste)} restants."
        if r.votants:
            corps += f" {r.servis} votants sur {r.votants} ont au moins un projet financé."
        lignes = ""
        for p in sorted(b.en_lice(), key=lambda p: (p.code not in r.finances, -r.voix[p.code])):
            etat = "non" if p.code not in r.finances else "avec le reste" if p.code in r.completes else "oui"
            lignes += f"<tr><td>{e(p.titre)}</td><td>{euros(p.cout)}</td><td>{r.voix[p.code]}</td><td>{etat}</td></tr>"
        return (
            corps
            + f'</p><div class="defile"><table><tr><th>Projet</th><th>Coût</th><th>Voix</th><th>Financé</th></tr>{lignes}</table></div>'
        )
