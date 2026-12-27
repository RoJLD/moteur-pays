"""The pages of the assistants. What a machine wrote always says so, with what could not be checked."""

from app.assistants import ATTEND, FORMULAIRE, INSTRUCTION, PROJET, QUESTION, Travail
from app.html import e, md, paragraphes
from app.saisie import en_clair
from modules.assistants.acces import EXTERIEUR, LOCAL
from modules.assistants.assistant import Citation, Ecrit
from modules.assistants.public import chercher

AVERTIR_IA = "Une IA peut se tromper, même quand elle est sûre d'elle. Elle ne décide rien, et rien de ce qu'elle écrit n'est envoyé ni voté."
AVERTIR_CLAUDE = "Avec Claude, votre texte part chez Anthropic, sur internet, et le groupe paie chaque question. N'y écrivez rien de privé : aucun nom, aucune situation reconnaissable."


class PagesAssistants:
    def _lieu(self, compte: str, lieux: dict[str, str]) -> str:
        """Which one to ask. Only shown as a choice when there is one, theirs first."""
        prefere = self.g.m.ia_preferee(compte)
        avis = f'<p class="message">{AVERTIR_CLAUDE}</p>' if EXTERIEUR in lieux else ""
        if len(lieux) == 1:
            [(k, nom)] = lieux.items()
            return f"{avis}<p>IA interrogée : {e(nom)}.</p>" + self.cache(lieu=k)
        return (
            f'{avis}<label for="lieu">IA à interroger</label>{self.liste("lieu", lieux, prefere if prefere in lieux else LOCAL)}'
        )

    def _page_ia(self, compte: str, titre: str, corps: str, message=None) -> str:
        return self.cadre(titre, corps, compte, message, "/assistant")

    def assistant(self, compte: str, jeton: str, sur: str = "", mots: str = "", saisie: str = "", message=None) -> str:
        g, lu = self.g, self.g.source_ia(sur)
        ia, lieux = g._ia(compte), g.lieux_pour(sur)
        corps = f'<h1>Assistant</h1><p class="message">{AVERTIR_IA}</p>'
        lignes = "".join(
            f'<li><a href="/assistant/{t.numero}">{e(t.titre)}</a> <span class="statut">{e(t.etat)}</span></li>'
            for t in g.atelier_ia.de(compte)
        )
        corps += f'<h2>Vos demandes à l\'IA</h2><ul class="liste">{lignes}</ul><p><small>Personne d\'autre ne les voit. Elles s\'effacent quand l\'app s\'arrête.</small></p>' if lignes else ""  # fmt: skip
        corps += "<h2>Poser une question</h2>"
        if lu:
            corps += f"<p>Sur : <b>{e(lu[0])}</b>, que l'IA lira avec les données publiques.</p>"
        else:
            corps += "<p>L'IA cherche dans les données publiques de l'app (budgets, lois datées, démarches) et peut lancer ses calculs.</p>"
        if lieux:
            contenu = self._lieu(compte, lieux) + (self.cache(sur=sur) if lu else "")
            contenu += self.champ("question", "Votre question", saisie, lignes="petit") + "<p>"
            corps += self.formulaire("/assistant", jeton, contenu, "Demander", True)
        else:
            corps += "<p>Aucune IA de cet ordinateur n'est réglée, et ce texte ne peut pas partir à l'extérieur.</p>"
        if g.peut(compte, "proposer"):
            contenu = (
                self._lieu(compte, ia.lieux).replace('id="lieu"', 'id="lieu-projet"').replace('for="lieu"', 'for="lieu-projet"')
            )
            contenu += self.champ("idee", "Votre idée", aide="Ce que vous voulez changer, pour qui, et pourquoi", lignes="petit")
            corps += f"<details><summary>Faire rédiger un projet de proposition</summary>{self.formulaire('/assistant/projet', jeton, contenu + '<p>', 'Rédiger')}</details>"
        if len(ia.lieux) > 1:
            liste = self.liste("lieu", ia.lieux, g.m.ia_preferee(compte) or LOCAL).replace('id="lieu"', 'id="habituelle"')
            aide = (
                "<small>Proposée d'abord. Les débats, les récits et les demandes vont toujours à l'IA de cet ordinateur.</small>"
            )
            contenu = f'<label for="habituelle">Mon IA habituelle</label>{liste}{aide}<p>'
            corps += f"<details><summary>Choisir mon IA</summary>{self.formulaire('/assistant/preference', jeton, contenu, 'Garder ce choix')}</details>"
        corps += '<h2 id="recherche">Chercher sans IA</h2>'
        corps += f'<form method="get" action="/assistant" role="search">{self.champ("mots", "Mots à chercher dans les données publiques", mots)}<p><button>Chercher</button></p></form>'
        if mots:
            trouves = "".join(
                f"<li><b>{e(x.source)}</b>, ligne {x.ligne}<pre tabindex='0'>{e(x.extrait)}</pre></li>" for x in chercher(mots)
            )
            corps += f'<ul class="liste">{trouves}</ul>' if trouves else "<p>Rien trouvé. Essayez d'autres mots.</p>"
        return self._page_ia(compte, "Assistant", corps, message)

    def recit_ia(self, compte: str, jeton: str, code: str, saisie: str = "", message=None) -> str:
        d = self.g.demarche(code).demarche
        corps = f'<h1>Raconter ma situation</h1><p>{e(d.nom)}</p><p class="message">{AVERTIR_IA}</p>'
        if LOCAL not in self.g._ia(compte).lieux:
            corps += "<p>Votre récit parle de vous : seule une IA de cet ordinateur peut le lire, et aucune n'est réglée.</p>"
        else:
            corps += f"<p>{e(self.g.etat.ia.lieux[LOCAL])}, lit votre récit et propose des réponses au formulaire. Vous les vérifiez avant d'envoyer.</p>"
            champ = self.champ("recit", "Votre situation", saisie, "Avec les dates et les montants, comme à quelqu'un qui remplirait le papier pour vous", "grand")  # fmt: skip
            corps += self.formulaire(f"/assistant/demarches/{code}", jeton, champ + "<p>", "Proposer des réponses", True)
        corps += f'<p><a href="/demarches/{e(code)}">Remplir sans IA</a></p>'
        return self._page_ia(compte, "Raconter ma situation", corps, message)

    # --- What it wrote

    def travail(self, compte: str, jeton: str, t: Travail) -> str:
        corps = f"<h1>{e(t.titre)}</h1>"
        retour = '<p><a href="/assistant">Assistant</a></p>'
        effacer = self.formulaire(f"/assistant/{t.numero}/effacer", jeton, "", "Effacer cette réponse")
        if not t.finie:
            quoi = "D'autres demandes passent avant la vôtre." if t.etat == ATTEND else "L'IA travaille."
            corps += f'<div data-suivre="/assistant/{t.numero}/etat" data-rang="{e(t.etat)}"><p role="status">{quoi} Cela prend de quelques secondes à plusieurs minutes. Vous pouvez quitter cette page et y revenir.</p></div>'
            return self._page_ia(compte, t.titre, corps + f'<p><a href="/assistant/{t.numero}">Actualiser</a></p>' + retour)
        if t.faute:
            corps += f"<p>L'IA n'a pas répondu : {e(t.faute)}.</p>"
            return self._page_ia(compte, t.titre, corps + effacer + retour)
        ecrire = {QUESTION: self._reponse_ia, PROJET: self._projet_ia, FORMULAIRE: self._formulaire_ia, INSTRUCTION: self._instruction_ia}  # fmt: skip
        corps += f'<p class="message">{e(t.ecrit.mention)}.</p>' + ecrire[t.genre](t) + self._preuves_ia(t.ecrit, t.genre)
        return self._page_ia(compte, t.titre, corps + effacer + retour)

    def _reponse_ia(self, t: Travail) -> str:
        return self._baisser(md(t.ecrit.texte))

    @staticmethod
    def _baisser(page: str) -> str:
        """Its own titles stay under those of the page."""
        for avant, apres in (("h4", "h5"), ("h3", "h4"), ("h2", "h3")):
            page = page.replace(f"<{avant}>", f"<{apres}>").replace(f"</{avant}>", f"</{apres}>")
        return page

    def _projet_ia(self, t: Travail) -> str:
        texte = "".join(f"<h3>Article {e(n)}</h3>{''.join(paragraphes(y) for y in a)}" for n, a in t.ecrit.texte.articles.items())
        corps = f"<h2>{e(t.ecrit.texte.titre)}</h2>{texte}<h2>Pourquoi</h2>{paragraphes(t.ecrit.expose)}"
        return (
            corps
            + f'<div class="rangee"><a class="bouton fort" href="/propositions/nouvelle?ia={t.numero}">Reprendre dans une proposition</a></div><p>Vous pourrez tout changer avant de la déposer.</p>'
        )

    def _formulaire_ia(self, t: Travail) -> str:
        x, champs = t.ecrit, {c.code: c for c in self.g.etat.demarches[t.objet].demarche.champs}
        lignes = "".join(
            f'<tr><th scope="row">{e(champs[k].nom)}</th><td>{e(en_clair(champs[k], v))}</td><td>« {e(c.extrait)} »</td></tr>'
            for (k, v), c in zip(x.valeurs.items(), x.citations, strict=True)
        )
        corps = "<p>Aucune réponse n'a pu être tirée de votre récit.</p>"
        if lignes:
            tete = "".join(f'<th scope="col">{y}</th>' for y in ("Question", "Réponse proposée", "Vos mots"))
            corps = f'<h2>Réponses proposées</h2><div class="defile"><table class="mots"><thead><tr>{tete}</tr></thead><tbody>{lignes}</tbody></table></div>'
        for titre, liste in (("Écarté, car mal lu", x.ecartees.values()), ("À remplir par vous", x.a_remplir)):
            corps += f"<h2>{titre}</h2><ul>{''.join(f'<li>{e(y)}</li>' for y in liste)}</ul>" if liste else ""
        return (
            corps
            + f'<div class="rangee"><a class="bouton fort" href="/demarches/{e(t.objet)}?ia={t.numero}">Ouvrir le formulaire</a></div><p>Vérifiez chaque réponse : c\'est vous qui envoyez la demande.</p>'
        )

    def _instruction_ia(self, t: Travail) -> str:
        x = t.ecrit
        corps = f"<h2>Résumé</h2>{paragraphes(x.resume)}"
        points = "".join(f"<li>{e(p.constat)}<br>{self._citation(p.citation)}</li>" for p in x.points)
        corps += f'<h2>À vérifier</h2><ul class="liste">{points}</ul>' if points else ""
        questions = "".join(f"<li>{e(q)}</li>" for q in x.questions)
        corps += f"<h2>À demander à la personne</h2><ul>{questions}</ul>" if questions else ""
        return corps + f'<p><a href="/demandes/{e(t.objet)}">Ouvrir la demande</a>. La décision est la vôtre.</p>'

    @staticmethod
    def _citation(c: Citation) -> str:
        doute = "" if c.retrouvee else " <b>Ces mots ne sont pas dans ce que l'IA a lu.</b>"
        return f"<small>{e(c.source)} : « {e(' '.join(c.extrait.split()))} »{doute}</small>"

    def _preuves_ia(self, x: Ecrit, genre: str) -> str:
        corps = ""
        if genre in (QUESTION, PROJET):
            lignes = "".join(f"<li>{self._citation(c)}</li>" for c in x.citations)
            corps += f'<h2>Sur quoi elle s\'appuie</h2><ul class="liste">{lignes}</ul>' if lignes else "<p><b>L'IA ne cite aucune source.</b></p>"  # fmt: skip
        if x.chiffres_a_verifier:
            corps += f"<h2>Chiffres à vérifier</h2><p>L'IA ne les a lus nulle part : {e(', '.join(x.chiffres_a_verifier))}.</p>"
        return corps

    # --- Settling it

    def reglages_ia(self, jeton: str) -> str:
        """Part of the page where organisers add what the group does."""
        ia = self.g.etat.ia
        corps = "<h2>Utiliser une IA</h2>"
        corps += f'<p>En service : {e(" ; ".join(ia.lieux.values()))}. <a href="/assistant">Ouvrir la page</a></p>' if ia else ""
        local = self.champ("local", "Modèle de cet ordinateur", ia.local if ia else "", "Son nom dans Ollama, comme qwen3:8b. Il peut lire les débats et les demandes, car rien ne sort d'ici", requis=False)  # fmt: skip
        choisi = "oui" if ia and ia.claude else "non"
        claude = f'<label for="claude">Claude, un service extérieur</label>{self.liste("claude", {"non": "Non", "oui": "Oui, pour les seules données publiques"}, choisi)}'
        claude += (
            "<small>Il faut un compte chez Anthropic. Chaque membre peut poser des questions, et le groupe les paie.</small>"
        )
        bouton = "Changer" if ia else "Mettre en service"
        return corps + self.formulaire("/assistant/regles", jeton, f"{local}{claude}<p>", bouton)
