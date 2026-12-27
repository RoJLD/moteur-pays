"""The pages of the readings between services, and those of the health record of the trial."""

from app.gestes import liens_gestes
from app.html import duree, e, jour
from app.saisie import en_clair
from app.sante import PATIENT, PROFESSIONS, Chevet
from modules.echanges.echanges import Reponse
from modules.echanges.regles import OUI_NON, Lecture
from modules.registres.champs import Champ

AVERTIR_SANTE = (
    "Dossier inventé, à essayer. La liste de qui peut lire quel document est inventée aussi, et aucun professionnel ne l'a relue. "
    "Ne tapez aucune vraie information de santé : cet ordinateur n'est pas fait pour en garder."
)


class PagesEchanges:
    # --- Requests that read the registers

    def _champs_lus(self, x: Lecture) -> dict[str, str]:
        """The fields in the words of the registers."""
        r, noms = self.g.etat.regles_registres, {}
        for champ in x.champs:
            lien, _, code = champ.rpartition(".")
            types = r.liens[lien].vers if lien else (x.registre,)
            noms[champ] = next(c.nom for t in types for c in r.registres[t].champs if c.code == code)
        return noms

    def echanges(self, compte: str, jeton: str, message=None) -> str:
        g, r = self.g, self.g.etat.echanges
        if mot := self.mots.pop(compte, None):
            message = ("bon", f"{mot}.")
        corps = "<h1>Lectures des registres</h1>"
        if r is None:
            return self.cadre("Lectures des registres", corps + "<p>Dans ce groupe, les demandes ne lisent pas les registres.</p>", compte, message, "/demandes")  # fmt: skip
        corps += "<p>Quand vous faites une demande, la personne qui y répond peut lire dans les registres du groupe ce qui est listé plus bas, et rien d'autre. Chaque lecture est notée des deux côtés.</p>"
        reponses, lignes = g.reponses_lectures(compte), ""
        for x in g.lectures_sur(compte):
            par = "Vous-même" if x["pourquoi"].startswith("Vous remplissez") else "Le service des demandes"
            contenu = (
                self.cache(code=x["code"]) + '<label>Ce qui vous étonne<textarea name="motif" required></textarea></label><p>'
            )
            suite = f"<p>Réponse : {e(reponses[x['code']])}</p>" if x["code"] in reponses else ""
            lignes += (
                f"<li><b>{par}</b>, le {jour(x['jour'])} : {e(', '.join(x['champs']))}<br><small>{e(x['pourquoi'])}</small>{suite}"
                f"<details><summary>Signaler cette lecture</summary>{self.formulaire('/echanges/signaler', jeton, contenu, 'Signaler')}</details></li>"
            )
        corps += "<h2>Ce qui a été lu sur vous</h2>" + (f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Rien pour l'instant.</p>")  # fmt: skip
        if g.controle_les_lectures(compte):
            corps += self._a_examiner_echanges(compte, jeton)
        regles = ""
        for x in r.lectures.values():
            quoi = ", ".join(self._champs_lus(x).values()) + (" : oui ou non, sans la valeur" if x.reponse == OUI_NON else "")
            regles += f"<li><b>{e(x.nom)}</b><br>{e(quoi)}. {e(x.finalite)}.<br><small>{e(x.base)}. Pour : {e(', '.join(x.procedures))}</small></li>"
        corps += f'<h2>Ce qui peut être lu</h2><ul class="liste">{regles}</ul>'
        corps += f"<p>Chaque ligne de ce journal est effacée après {duree(r.conservation)}, sauf si une réponse est attendue.</p><p><small>{e(r.source)}.</small></p>"
        return self.cadre("Lectures des registres", corps + '<p><a href="/demandes">Demandes</a></p>', compte, message, "/demandes")  # fmt: skip

    def _a_examiner_echanges(self, compte: str, jeton: str) -> str:
        lignes = ""
        for x in self.g.lectures_a_examiner(compte):
            contenu = self.cache(code=x["code"]) + '<label>Ce que vous avez constaté<textarea name="motif" required></textarea></label><p>'  # fmt: skip
            suite = self.formulaire("/echanges/repondre", jeton, contenu, "Répondre") if x["peut"] else "<p>Quelqu'un d'autre que vous doit y répondre : c'est votre lecture.</p>"  # fmt: skip
            lignes += f"<li><b>{e(x['raison'])}</b><br>{x['par']}, le {jour(x['jour'])} : {e(x['quoi'])}{suite}</li>"
        corps = "<h2>À examiner</h2>" + (f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucune lecture n'attend.</p>")
        ecarts = "".join(f"<li>{e(x)}</li>" for x in self.g.ecarts_echanges())
        return corps + (f'<p class="message">Les deux journaux ne disent pas la même chose.</p><ul>{ecarts}</ul>' if ecarts else "<p>Les deux journaux concordent.</p>")  # fmt: skip

    def lectures_demande(self, code: str, d, jeton: str) -> str:
        """On the page of a request, for whoever examines it."""
        lignes = ""
        for k, x in self.g.lectures_prevues(d).items():
            quoi = ", ".join(self._champs_lus(x).values()) + (", par oui ou non" if x.reponse == OUI_NON else "")
            lignes += f"<li><b>{e(x.nom)}</b><br><small>{e(quoi)}</small>{self.formulaire(f'/demandes/{code}/registres', jeton, self.cache(lecture=k), 'Lire')}</li>"
        if not lignes:
            return ""
        return f'<details><summary>Lire dans les registres</summary><p>La personne voit chaque lecture, et pourquoi elle est faite.</p><ul class="liste">{lignes}</ul></details>'

    def lecture_faite(self, compte: str, code: str, x: Lecture, lue: Reponse, reponses: dict) -> str:
        corps = f"<h1>{e(x.nom)}</h1><p>Ce que la personne verra : « {e(x.finalite)} ».</p>"
        if x.reponse == OUI_NON:
            dit = "Les registres ne le disent pas" if lue.oui is None else "Oui" if lue.oui else "Non"
            corps += f"<p><b>{dit}.</b></p>"
        else:
            vers, lignes = {c: f for f, c in (x.formulaire or {}).items()}, ""
            for champ, nom in self._champs_lus(x).items():
                su = self._en_mots_lu(lue.valeurs.get(champ))
                dit = self._en_mots_lu(reponses.get(vers[champ])) if champ in vers else "pas demandé"
                lignes += f'<tr><th scope="row">{e(nom)}</th><td>{e(su)}</td><td>{e(dit)}</td></tr>'
            corps += f'<div class="defile"><table class="mots"><tr><th scope="col">Quoi</th><th scope="col">Dans les registres</th><th scope="col">Dans la demande</th></tr>{lignes}</table></div>'
        corps += "<p>Cette réponse n'est gardée nulle part. La lecture, elle, est notée.</p>"
        return self.cadre(x.nom, corps + f'<p><a href="/demandes/{code}">Revenir à la demande</a></p>', compte, ici="/demandes")

    @staticmethod
    def _en_mots_lu(v) -> str:
        return "inconnu" if v is None else en_clair(Champ("x", "x"), v)

    def reglages_echanges(self, jeton: str) -> str:
        """Part of the page where organisers add what the group does."""
        g, corps = self.g, "<h2>Relier les demandes aux registres</h2>"
        if g.etat.echanges:
            return corps + '<p><a href="/echanges">Ouvrir la page</a></p>'
        if not (possibles := g.echanges_possibles()):
            return corps + "<p>Aucune règle connue ne va avec les registres de ce groupe.</p>"
        liste = self.liste("code", possibles).replace('id="code"', 'id="echanges"')
        contenu = f"<p>Qui instruit une demande lit alors ce que la règle permet, et la personne le voit.</p><label for=\"echanges\">Règles</label>{liste}<p>"  # fmt: skip
        return corps + self.formulaire("/echanges/regles", jeton, contenu, "Relier")

    # --- The health record of the trial

    def _page_sante(self, compte: str, titre: str, corps: str, message=None) -> str:
        return self.cadre(titre, f'<h1>{titre}</h1><p class="message">{AVERTIR_SANTE}</p>{corps}', compte, message, "/sante")

    def _documents_sante(self, x: Chevet, documents) -> str:
        lignes = ""
        for d in documents:
            marques = [nom for code, nom in ((x.d.masques, "masqué"), (x.d.caches_aux_parents, "caché aux parents")) if d.code in code and x.qui == x.patient]  # fmt: skip
            marques = f' <span class="statut">{", ".join(marques)}</span>' if marques else ""
            lignes += f"<li><b>{e(x.dire(d))}</b>{marques}<br>{e(x.s.texte(d))}<br><small>{d.auteur}</small></li>"
        return f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucun document.</p>"

    def sante(self, compte: str, jeton: str, message=None) -> str:
        g, x = self.g, self.g.chevet(compte)
        if mot := self.mots.pop(compte, None):
            message = ("bon", f"{mot}.")
        corps = ""
        if moi := x.s.professionnels.get(compte):
            permis = ", ".join(x.s.regles.types[t] for t in x.s.regles.professions[moi.profession])
            liens = "".join(f'<li><a href="/sante/{p}">{p}</a></li>' for p in x.noms if p != compte)
            corps += f'<h2>Vos patients</h2><p>{PROFESSIONS[moi.profession]}. Vous pouvez lire : {e(permis)}.</p><ul class="liste">{liens}</ul>'
        lignes = ""
        for y in g.sante_a_examiner(compte):
            contenu = self.cache(code=y["code"]) + '<label>Ce que vous avez constaté<textarea name="motif" required></textarea></label><p>'  # fmt: skip
            lignes += f"<li><b>{e(y['raison'])}</b><br>{y['par']} a lu le dossier de {y['patient']}{self.formulaire('/sante/repondre', jeton, contenu, 'Répondre')}</li>"
        corps += f'<h2>À examiner</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        corps += "<h2>Mon dossier</h2>" + self._documents_sante(x, x.d.documents_visibles())
        corps += liens_gestes("/sante/moi", {k: y for k, y in PATIENT.items() if y.champs(x)})
        equipe = "".join(f"<li>{c}, jusqu'au {jour(fin)}</li>" for c, fin in x.d.equipe.items() if fin >= x.jour)
        corps += "<h2>Qui peut lire</h2>" + (f'<ul class="liste">{equipe}</ul>' if equipe else "<p>Personne sans votre accord.</p>")  # fmt: skip
        if x.d.bloques:
            corps += f"<p>Bloqués : {', '.join(sorted(x.d.bloques))}.</p>"
        corps += f"<p>En urgence : {'permis, et toujours examiné' if x.d.urgence_permise else 'refusé'}.</p>"
        vues = "".join(
            f"<li><b>{y['par']}</b>, le {jour(y['jour'])} : {e(', '.join(y['champs']) or 'aucun document')}<br><small>{e(y['pourquoi'])}</small></li>"
            for y in reversed(x.d.lectures(x.jour))
        )
        corps += "<h2>Qui a lu</h2>" + (f'<ul class="liste">{vues}</ul>' if vues else "<p>Personne pour l'instant.</p>")
        return self._page_sante(compte, "Dossier de santé", corps + f"<p><small>{e(x.s.regles.source)}.</small></p>", message)

    def patient(self, compte: str, x: Chevet, documents=None, message=None) -> str:
        """`documents` only just after a reading: they are not shown again without another one."""
        if mot := self.mots.pop(compte, None):
            message = ("bon", f"{mot}.")
        corps = f'<div class="rangee"><a class="bouton fort" href="/sante/{x.patient}/lire">Lire le dossier</a><a class="bouton" href="/sante/{x.patient}/ajouter">Ajouter un document</a></div>'
        if documents is not None:
            corps = f"<h2>Documents que vous pouvez lire</h2>{self._documents_sante(x, documents)}{corps}"
        return self._page_sante(
            compte, f"Dossier de {x.patient}", corps + '<p><a href="/sante">Dossier de santé</a></p>', message
        )
