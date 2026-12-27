"""The pages of the staff and of goods, and the one where organisers say what else the group does."""

from collections.abc import Callable
from datetime import date
from functools import partial

from app.biens import Reserve
from app.gestes import liens_gestes
from app.html import e, jour, md
from app.pages_impots import dit
from app.personnel import JOURS, REGLER, Bureau, compte_et_nom, donnees_de, nommer_mois
from app.saisie import en_clair
from modules.agents.paie import en_markdown

AVERTIR_PAIE = "Aucun gestionnaire de paie n'a relu ces calculs. Ne payez personne avec, et rien n'est déclaré aux organismes."


def bulletin_html(texte: str) -> str:
    """The Markdown of a payslip, whose table the other pages do not need."""
    corps, bloc, lignes = "", [], []

    def cellules(x: str) -> list[str]:
        return [y.strip() for y in x.strip("|").split("|")]

    for x in [*texte.split("\n"), ""]:
        if x.startswith("|"):
            lignes.append(cellules(x))
            continue
        if lignes:
            titres, reste = lignes[0], lignes[2:]
            tableau = "<tr>" + "".join(f'<th scope="col">{e(t)}</th>' for t in titres) + "</tr>"
            for premier, *autres in reste:
                if premier.startswith("*") and not premier.startswith("**"):
                    tableau += f'<tr><th scope="rowgroup" colspan="{len(titres)}">{e(premier.strip("*"))}</th></tr>'
                    continue
                fort = premier.startswith("**")
                debut = '<tr class="total">' if fort else "<tr>"
                tableau += f'{debut}<th scope="row">{e(premier.strip("*"))}</th>'
                tableau += "".join(f"<td>{e(y.strip('*'))}</td>" for y in autres) + "</tr>"
            corps += md("\n".join(bloc)) if bloc else ""
            corps += f'<div class="defile" tabindex="0" role="region" aria-label="Bulletin"><table class="comptes">{tableau}</table></div>'
            lignes, bloc = [], []
        bloc.append(x)
    return corps + (md("\n".join(bloc)) if any(bloc) else "")


class PagesPersonnel:
    # --- What else the group does

    def activites(self, compte: str, jeton: str, message=None) -> str:
        g, corps = (
            self.g,
            "<h1>Ce que fait le groupe</h1><p>Ajoutez ce dont vous avez besoin. Les règles choisies sont copiées dans le groupe.</p>",
        )
        g._exiger(compte, "organiser")
        for titre, chemin, code, possibles, bouton, page in (
            ("Payer des salariés ou des agents", "/personnel/regles", "paie", g.paies_possibles(), "Ajouter cette paie", "/personnel" if g.etat.paies else ""),
            ("Suivre ce que le groupe possède", "/biens/regles", "biens", g.biens_possibles(), "Commencer la liste", "/biens" if g.etat.regles_biens else ""),
            ("Collecter un impôt", "/impots", "impot", g.impots_possibles(), "Collecter", "/impots" if g.etat.impots else ""),
        ):  # fmt: skip
            corps += f"<h2>{titre}</h2>" + (f'<p><a href="{page}">Ouvrir la page</a></p>' if page else "")
            if possibles:
                liste = self.liste("code", possibles).replace('id="code"', f'id="{code}"')
                corps += self.formulaire(chemin, jeton, f'<label for="{code}">Règles</label>{liste}<p>', bouton)
            elif not page:
                corps += "<p>Aucune règle connue ne va avec les comptes de ce groupe.</p>"
        corps += "<h2>Tenir une mairie</h2>"
        if g.etat.mairie:
            corps += '<p><a href="/commune">Ouvrir la page</a></p>'
        else:
            nom = self.champ("nom", "Nom de la commune", aide="Elle aura ses propres comptes, à part de ceux du groupe")
            liste = self.liste("code", g.communes_possibles()).replace('id="code"', 'id="commune"')
            contenu = f'{nom}<label for="commune">Règles</label>{liste}<p>'
            corps += self.formulaire("/commune/regles", jeton, contenu, "Ouvrir la mairie")
        corps += self.reglages_echanges(jeton)
        corps += self.reglages_ia(jeton)
        return self.cadre("Ce que fait le groupe", corps, compte, message, "/membres")

    # --- The staff

    def personnel(self, compte: str) -> str:
        g, x = self.g, self.g.personnel(compte)
        p, tient = x.p, g.tient_le_personnel(compte)
        corps = f'<h1>Personnel</h1><p class="message">{AVERTIR_PAIE}</p>'
        if siens := g.mes_contrats(compte, p):
            corps += f'<h2>Votre contrat</h2><ul class="liste">{"".join(self._ligne_contrat(p, c) for c in siens)}</ul>'
        if tient:
            if g.peut(compte, "organiser"):
                manque = "" if g.etat.employeur.identite else "Dites d'abord qui emploie : c'est en tête de chaque bulletin. "
                corps += f'<p>{manque}<a href="/personnel/employeur">{REGLER.titre}</a></p>'
            corps += liens_gestes("/personnel", g.gestes_personnel(compte, x))
            for code, r in p.regles.items():
                y = g.personnel(compte, code)
                if gestes := g.gestes_personnel(compte, y):
                    corps += f"<h2>{e(r.nom)}</h2>" + liens_gestes(f"/personnel/{code}", gestes)
            for titre, contrats in (
                ("Contrats en cours", [k for k, c in p.contrats.items() if not c.fin or c.fin >= x.jour]),
                ("Contrats terminés", [k for k, c in p.contrats.items() if c.fin and c.fin < x.jour]),
            ):
                if contrats:
                    corps += f'<h2>{titre}</h2><ul class="liste">{"".join(self._ligne_contrat(p, c) for c in contrats)}</ul>'
            conges = "".join(
                self._conge(x, k, partial(self._gestes_personnel, compte)) for k, c in p.conges.items() if c.fin >= x.jour
            )
            corps += f'<h2>Congés à venir</h2><ul class="liste">{conges}</ul>' if conges else ""
            if p.postes:
                lignes = ""
                for k, q in p.postes.items():
                    etat = "supprimé" if q.jusqu_au else "occupé" if p.occupant(k, x.jour) else "vacant"
                    lignes += f'<li>{e(q.nom)} <span class="statut">{etat}</span><br><small>{e(q.service)}, créé par {e(q.acte)}</small>{self._gestes_personnel(compte, k)}</li>'
                corps += f'<h2>Emplois</h2><ul class="liste">{lignes}</ul>'
            if annuelles := p.annuelles(x.jour.year):
                montants = "".join(f"<li>{e(nom)} : {dit(m / 100)}</li>" for nom, _, m in annuelles)
                corps += f"<h2>Taxes sur les salaires de {x.jour.year}, jusqu'ici</h2><ul>{montants}</ul>"
        corps += "".join(f"<p><small>{e(r.nom)}. {e(r.source)}.</small></p>" for r in p.regles.values())
        return self.cadre("Personnel", corps, compte, self._mot(compte), "/personnel")

    def _mot(self, compte: str):
        mot = self.mots.pop(compte, None)
        return ("bon", f"{mot}.") if mot else None

    @staticmethod
    def _ligne_contrat(p, code: str, base: str = "/personnel") -> str:
        c = p.contrats[code]
        fin = f" au {jour(c.fin)}" if c.fin else f", prévu jusqu'au {jour(c.terme)}" if c.terme else ""
        return f'<li><a href="{base}/{code}">{e(compte_et_nom(c.personne)[1])}</a><br><small>{e(c.emploi)}, depuis le {jour(c.debut)}{fin}</small></li>'

    def _gestes_personnel(self, compte: str, objet: str) -> str:
        return liens_gestes(f"/personnel/{objet}", self.g.gestes_personnel(compte, self.g.personnel(compte, objet)))

    @staticmethod
    def _conge(x: Bureau, code: str, liens: Callable[[str], str]) -> str:
        """`liens` gives the forms open to the reader on one thing."""
        c = x.p.conges[code]
        nom = compte_et_nom(x.p.contrats[c.contrat].personne)[1]
        ligne = f'{e(nom)}, du {jour(c.debut)} au {jour(c.fin)} <span class="statut">{c.etat}</span><br><small>{c.jours.normalize():f} jours</small>'
        return f"<li>{ligne}{liens(code)}</li>"

    def contrat(self, compte: str, code: str) -> str:
        x = self.g.ouvrir_contrat(compte, code)
        corps = self._corps_contrat(x, "/personnel", partial(self._gestes_personnel, compte))
        return self.cadre(compte_et_nom(x.contrat.personne)[1], corps, compte, self._mot(compte), "/personnel")

    def _corps_contrat(self, x: Bureau, base: str, liens: Callable[[str], str]) -> str:
        code = x.contrat.code
        c, p, r = x.contrat, x.p, x.p.regles[x.contrat.regles]
        nom = compte_et_nom(c.personne)[1]
        corps = f"<h1>{e(nom)}</h1><p>{e(c.emploi)}, depuis le {jour(c.debut)}"
        corps += f", jusqu'au {jour(c.fin)} ({e(c.motif)})" if c.fin else f", prévu jusqu'au {jour(c.terme)}" if c.terme else ""
        corps += f". Travaille {', '.join(JOURS[j] for j in c.jours)}.</p>"
        corps += liens(code)
        connues, champs = c.au(max(x.jour.replace(day=1), c.donnees[0][0])), donnees_de(r)
        lignes = "".join(
            f'<tr><th scope="row">{e(champs[k].nom)}</th><td>{e(en_clair(champs[k], v))}</td></tr>'
            for k, v in connues.items()
            if k in champs
        )
        corps += f'<h2>Contrat</h2><div class="defile"><table class="mots">{lignes}</table></div>'
        if (solde := self.g.solde_conges(x)) is not None:
            corps += f"<h2>Congés</h2><p><b>{solde.normalize():f} jours</b> à prendre, au {jour(x.jour)}.</p>"
        conges = "".join(self._conge(x, k, liens) for k, y in p.conges.items() if y.contrat == code)
        corps += f'<ul class="liste">{conges}</ul>' if conges else ""
        absences = "".join(f"<li>du {jour(a)} au {jour(b)}</li>" for a, b in p.dossiers[code].absences)
        corps += f"<h2>Absences non payées</h2><ul>{absences}</ul>" if absences else ""
        bulletins = "".join(
            f'<li><a href="{base}/{code}/bulletins/{m:%Y-%m}">{nommer_mois(m)}</a><br><small>{dit(b["net"] / 100)} nets</small></li>'
            for m, b in sorted(p.dossiers[code].bulletins.items(), reverse=True)
        )
        corps += "<h2>Bulletins</h2>" + (f'<ul class="liste">{bulletins}</ul>' if bulletins else "<p>Aucun pour l'instant.</p>")
        return corps + f'<p class="message">{AVERTIR_PAIE}</p><p><a href="{base}">Tout le personnel</a></p>'

    def bulletin(self, compte: str, code: str, mois: date) -> str:
        x = self.g.ouvrir_contrat(compte, code)
        corps = self._corps_bulletin(x, mois, self.g.etat.employeur.identite or self.g.etat.nom, "/personnel")
        return self.cadre("Bulletin de paie", corps, compte, ici="/personnel")

    @staticmethod
    def _corps_bulletin(x: Bureau, mois: date, employeur: str, base: str) -> str:
        code = x.contrat.code
        texte = x.p.bulletin_lisible(code, mois, employeur, compte_et_nom(x.contrat.personne)[1])
        corps = bulletin_html(texte).replace("<h2>", "<h1>", 1).replace("</h2>", "</h1>", 1)
        return corps + f'<p class="message">{AVERTIR_PAIE}</p><p><a href="{base}/{code}">Le contrat</a></p>'

    def essai_paie(self, x: Bureau, mois: date, bulletins: dict[str, dict]) -> str:
        corps = f"<h2>Ce que seraient les bulletins de {nommer_mois(mois)}</h2>"
        for code, b in bulletins.items():
            c = x.p.contrats[code]
            nom = compte_et_nom(c.personne)[1]
            texte = en_markdown(x.p.regles[c.regles], b, "", nom, c.emploi).split("\n", 2)[2]
            corps += f"<details><summary>{e(nom)} : {dit(b['net'] / 100)} nets, {dit(b['cout'] / 100)} en tout</summary>{bulletin_html(texte)}</details>"
        return f'<div class="lavis" role="status" id="resultat">{corps}<p>Rien n\'est encore établi.</p></div>'

    # --- Goods

    def biens(self, compte: str) -> str:
        g, x = self.g, self.g.biens(compte)
        a_faire = [(quand, quoi) for quoi, _, quand in g.attentes_biens(compte)]
        corps = self._corps_biens(x, "/biens", liens_gestes("/biens", g.gestes_biens(compte, x)), a_faire)
        return self.cadre("Biens", corps, compte, self._mot(compte), "/biens")

    @staticmethod
    def _corps_biens(x: Reserve, base: str, liens: str, a_faire: list[tuple[date, str]]) -> str:
        corps = "<h1>Biens</h1>" + liens
        if a_faire:
            lignes = "".join(f"<li>{e(quoi)}, avant la fin du {jour(quand)}</li>" for quand, quoi in a_faire)
            corps += f"<h2>À faire</h2><ul>{lignes}</ul>"
        for titre, biens in (
            ("Inscrits", x.p.presents(x.jour)),
            ("Sortis", [b for b in x.p.biens.values() if b.sorti]),
        ):
            lignes = "".join(
                f'<li><a href="{base}/{b.code}">{e(b.nom)}</a><br><small>{b.code}, {e(b.lieu)}</small></li>' for b in biens
            )
            corps += f'<h2>{titre}</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        if not x.p.biens:
            corps += "<p>Aucun bien n'est inscrit pour l'instant.</p>"
        return corps + f"<p><small>{e(x.p.regles.nom)}. {e(x.p.regles.source)}.</small></p>"

    def bien(self, compte: str, code: str) -> str:
        g, x = self.g, self.g.biens(compte, code)
        corps = self._corps_bien(x, "/biens", liens_gestes(f"/biens/{code}", g.gestes_biens(compte, x)))
        return self.cadre(x.bien.nom, corps, compte, self._mot(compte), "/biens")

    @staticmethod
    def _corps_bien(x: Reserve, base: str, liens: str) -> str:
        b, k = x.bien, x.p.regles.categories[x.bien.categorie]
        reste = x.comptes.regles.ecrire_montant(b.valeur - (b.valeur if b.sorti else b.perdu(x.jour)))
        corps = f"<h1>{e(b.nom)}</h1><p>{b.code}, {e(k.nom)}, {e(b.lieu)}</p>"
        corps += f"<p>Payé {x.comptes.regles.ecrire_montant(b.valeur)}, en service depuis le {jour(b.depuis)}. "
        corps += (
            f"Sorti le {jour(b.sorti)}.</p>"
            if b.sorti
            else f"Il vaut encore {reste} dans les comptes{f', sur {b.duree} ans' if b.duree else ''}.</p>"
        )
        corps += liens
        faits = "".join(f"<li>{e(nom)}, le {jour(j)}</li>" for nom, j in reversed(b.controles))
        corps += f"<h2>Contrôles faits</h2><ul>{faits}</ul>" if faits else ""
        corps += f"<p>Vu pour la dernière fois le {jour(b.vu)}.</p>" if b.vu else ""
        return corps + f'<p><a href="{base}">Tous les biens</a></p>'
