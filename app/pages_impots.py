"""The pages of taxes: one's own account, those the group handles, and what goods that enter owe."""

from app.gestes import liens_gestes
from app.html import e, jour
from app.impots import APPEL, AVIS, CENTIME, Cle, Dossier, Vue, a_rendre, champs_douane, dit, nommer_periode, periodes
from app.saisie import champs_html, valeurs_html
from modules.fiscalite.controle import auditer, bilan
from modules.fiscalite.douane import Liquidation, echeances

RECIT = {
    "déclaration": "Déclaration reçue",
    "mise en demeure": "Déclaration demandée",
    "proposition": "Rectification proposée",
    "prorogation": "Délai de réponse prolongé",
    "observations": "Observations reçues",
    "réponse": "Réponse aux observations",
    "recouvrement": "Impôt rectifié demandé",
    "abandon": "Rectification abandonnée",
    "créance": "Somme demandée",
    "paiement": "Paiement reçu",
    "remboursement": "Argent rendu",
    "relance": "Relance",
    "commandement": "Mise en demeure de payer",
    "échéancier": "Échéancier accordé",
    "réclamation": "Réclamation reçue",
    "décision": "Réponse à la réclamation",
    "dégrèvement": "Impôt annulé",
    "remise": "Dette remise",
}
AVERTIR = "Ce calcul aide à comprendre. Aucun fiscaliste ni comptable n'a relu ces règles : il ne remplace ni l'administration ni un conseil."


def titre_objet(x: Dossier) -> str:
    return f"{x.impot.nom}, {nommer_periode(x.cle[1])}"


class PagesImpots:
    def impots(self, compte: str, jeton: str, message=None) -> str:
        g, etat = self.g, self.g.etat
        vue, organise = g.compte_fiscal(compte, "moi"), g.peut(compte, "organiser")
        corps = f"<h1>Impôts</h1><p>{AVERTIR}</p>"
        corps += '<div class="rangee"><a class="bouton" href="/impots/moi">Votre compte fiscal</a><a class="bouton" href="/impots/douane">Calculer la douane d\'un achat</a></div>'
        if g.tient_les_impots(compte):
            corps += self._impots_a_suivre(compte)
        lignes = ""
        for code, y in etat.impots.items():
            if not y.ouvert:
                continue
            i, choix = y.impot, ""
            for p in periodes(i, vue.jour):
                faite = "déclaré" if vue.compte._declaration((code, p)) else f"à déclarer avant la fin du {jour(i.a_declarer(p))}"
                choix += f'<li><a href="/impots/moi/{code}.{p}/declaration">{nommer_periode(p)}</a> <small>{faite}</small></li>'
            fermer = self.formulaire(f"/impots/{code}/fermer", jeton, "", "Ne plus le proposer") if organise else ""
            lignes += f"<li><b>{e(i.nom)}</b><details><summary>Déclarer</summary><p>Seulement si vous devez cet impôt.</p><ul>{choix}</ul></details><small>{e(i.source)}.</small>{fermer}</li>"
        corps += (
            f'<h2>Déclarer un impôt</h2><ul class="liste">{lignes}</ul>'
            if lignes
            else "<p>Le groupe ne collecte aucun impôt pour l'instant.</p>"
        )
        if organise and (possibles := g.impots_possibles()):
            contenu = f'<label for="code">Impôt</label>{self.liste("code", possibles)}<p>'
            corps += f"<details><summary>Collecter un impôt</summary><p>Ses règles sont copiées dans le groupe, et n'y changent plus.</p>{self.formulaire('/impots', jeton, contenu, 'Collecter')}</details>"
        return self.cadre("Impôts", corps, compte, message, "/impots")

    def _impots_a_suivre(self, compte: str) -> str:
        g, vues = self.g, self.g.comptes_fiscaux(compte)
        noms = {v.compte.redevable for v in vues.values()}
        lignes = "".join(
            f'<li><a href="/impots/{n}">{v.compte.redevable}</a> <span class="statut">{dit(v.compte.reste(v.jour))} dus</span><br><small>{n}</small></li>'
            for n, v in vues.items()
        )
        corps = "<h2>Comptes à suivre</h2>" + (
            f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucun compte pour l'instant.</p>"
        )
        if g.peut(compte, APPEL.droit) and APPEL.champs(g.appel_fiscal(compte)):
            corps += f'<p><a class="bouton" href="/impots/demande">{e(APPEL.titre)}</a></p>'
        if noms:
            tous = [v.compte for v in vues.values()]
            totaux = "".join(
                f'<tr><th scope="row">{e(k.capitalize())}</th><td>{dit(m)}</td></tr>'
                for k, m in bilan(tous, g.m.aujourdhui()).items()
            )
            corps += f'<details><summary>Où en est l\'argent demandé</summary><div class="defile"><table class="mots">{totaux}</table></div></details>'
            corps += self._audit(tous)
        return corps

    def _audit(self, comptes: list) -> str:
        constats = "".join(f"<li>{x.compte} : {e(x.quoi)}</li>" for x in auditer(comptes, self.g.m.aujourdhui()))
        return (
            f"<h2>À revoir par le groupe</h2><p>Ce que le groupe a fait en retard, seul, ou risque de perdre.</p><ul>{constats}</ul>"
            if constats
            else ""
        )

    # --- One account

    def compte_fiscal(self, compte: str, numero: str) -> str:
        g = self.g
        v = g.ouvrir_compte_fiscal(compte, numero)
        c, base = v.compte, f"/impots/{'moi' if v.sienne else v.numero}"
        titre = "Votre compte fiscal" if v.sienne else f"Compte fiscal {v.numero}"
        corps = f"<h1>{titre}</h1>" + ("" if v.sienne else f"<p>{c.redevable}</p>")
        if not c.evenements:
            corps += "<p>Il ne s'y est encore rien passé.</p>"
        else:
            corps += f"<p><b>{dit(c.reste(v.jour))}</b> à payer en tout, au {jour(v.jour)}. Les intérêts et les majorations sont comptés jusqu'à ce jour.</p>"
            for cle in dict.fromkeys(y["cle"] for y in c.evenements if "cle" in y):
                corps += self._periode(v, base, cle)
            if not v.sienne:
                corps += self._audit([c])
            corps += self._recit_impots(c)
        mot = self.mots.pop(compte, None)
        corps += f'<p><a href="/impots">Tous les impôts</a></p><p><small>{AVERTIR}</small></p>'
        return self.cadre(titre, corps, compte, ("bon", f"{mot}.") if mot else None, "/impots")

    def _liens_impot(self, v: Vue, base: str, objet: str) -> str:
        x = self.g.dossier_fiscal(v, objet)
        return liens_gestes(f"{base}/{objet}", self.g.gestes_impot(v, x))

    def _periode(self, v: Vue, base: str, cle: Cle) -> str:
        c, objet = v.compte, f"{cle[0]}.{cle[1]}"
        x, d = self.g.dossier_fiscal(v, objet), c._declaration(cle)
        corps = f"<h2>{e(titre_objet(x))}</h2>"
        if d:
            corps += f"<p>{'Déclaré' if d['genre'] == 'déclaration' else 'Rectifié'} le {jour(d['jour'])} : <b>{dit(d['droits'])}</b> d'impôt.</p>"
            corps += f"<p>Crédit : {dit(d['credit'])}, à reporter ou à rendre.</p>" if d["credit"] else ""
            if x.impot.etabli == AVIS and not any(y.cle == cle for y in c.creances()):
                corps += "<p>L'avis à payer n'est pas encore envoyé.</p>"
            corps += f"<details><summary>Ce qui est déclaré</summary>{valeurs_html(x.impot.champs, d['reponses'])}</details>"
        elif demande := next(iter(c._tous("mise en demeure", cle=cle)), None):
            corps += f"<p>Déclaration demandée, attendue avant la fin du {jour(x.impot.procedure.mise_en_demeure.fin(demande['jour']))}.</p>"
        corps += f"<p>{dit(m)} payés d'avance ou en trop.</p>" if (m := a_rendre(x)[0]) >= CENTIME else ""
        corps += self._liens_impot(v, base, objet)
        if p := c._en_cours(cle):
            corps += self._rectification_en_cours(v, base, p)
        for s in c.situations(v.jour):
            if s.creance.cle == cle:
                corps += self._creance(v, base, s)
        return corps

    def _rectification_en_cours(self, v: Vue, base: str, p: dict) -> str:
        c, code = v.compte, p["code"]
        dernier = next(iter(reversed(c._tous("réponse", code=code))), p)
        limite = c.limite_observations(code)
        corps = (
            f"<h3>Rectification {code}, proposée le {jour(p['jour'])}</h3><p>{e(p['texte'] if 'texte' in p else p['motif'])}</p>"
        )
        corps += f"<p>L'impôt serait de <b>{dit(dernier['droits'])}</b>. L'erreur est qualifiée ainsi : {e(p['manquement'])}. Rien n'est dû pour l'instant.</p>"
        if v.jour <= limite:
            corps += f"<p>Réponse possible avant la fin du {jour(limite)}.</p>"
        impot = c.impots[p["cle"][0]]
        corps += f"<details><summary>Les chiffres proposés</summary>{valeurs_html(impot.champs, dernier['reponses'])}</details>"
        return corps + self._liens_impot(v, base, code)

    def _creance(self, v: Vue, base: str, s) -> str:
        c, y = v.compte, s.creance
        postes = (
            ("Impôt", s.droits),
            ("Majorations", s.majorations),
            ("Intérêts", s.interets),
            ("Payé", s.paye),
            ("Remis", s.remis),
        )
        lignes = "".join(f'<tr><th scope="row">{nom}</th><td>{dit(m)}</td></tr>' for nom, m in postes if m or nom == "Impôt")
        lignes += f'<tr class="total"><th scope="row">Reste à payer</th><td><b>{dit(s.reste)}</b></td></tr>'
        corps = f'<h3>Somme demandée {y.code}, {e(y.origine)}</h3><div class="defile"><table class="mots">{lignes}</table></div>'
        if s.reste >= CENTIME:
            corps += f"<p>À payer avant la fin du {jour(max(y.limite, y.jour))}. Le groupe ne pourra plus la réclamer après le {jour(c.prescription(y.code))}.</p>"
        if c.plan(y.code, v.jour):
            prevus = next(iter(reversed(c._tous("échéancier", creance=y.code))))["dates"]
            corps += "<p>Échéancier respecté :</p><ul>" + "".join(f"<li>{dit(m)}, le {jour(j)}</li>" for j, m in prevus) + "</ul>"
        corps += self._liens_impot(v, base, y.code)
        if r := c._attente(y.code):
            corps += f"<p><b>Réclamation {r['code']}</b> du {jour(r['jour'])}, sur {dit(r['montant'])} : {e(r['motif'])}</p>"
            corps += "<p>Rien ne se paie sur cette somme en attendant.</p>" if r["sursis"] else ""
            corps += (
                f"<p>Sans réponse après le {jour(c.silence(r['code']))}, le tribunal peut être saisi.</p>"
                + self._liens_impot(v, base, r["code"])
            )
        elif v.sienne:
            corps += f"<p><small>Une réclamation est possible jusqu'au {jour(c.limite_reclamation(y.code))}.</small></p>"
        return corps

    @staticmethod
    def _recit_impots(c) -> str:
        lignes = ""
        for y in c.evenements:
            detail = [y[k] for k in ("code",) if y.get(k)]
            if "cle" in y:
                detail.append(f"{c.impots[y['cle'][0]].nom}, {nommer_periode(y['cle'][1])}")
            if y["genre"] == "créance":
                k = y["creance"]
                detail += [k.code, f"{c.impots[k.cle[0]].nom}, {nommer_periode(k.cle[1])}", dit(k.droits)]
            elif isinstance(y.get("creance"), str):
                detail.append(y["creance"])
            detail += [dit(y[k]) for k in ("montant", "annule", "penalites") if y.get(k)]
            detail += (
                [dit(y["droits"])]
                if y["genre"] in ("déclaration", "proposition", "réponse") or (y["genre"] == "remise" and y["droits"])
                else []
            )
            texte = y.get("motif") or y.get("texte")
            qui = f", par {y['auteur']}" if y.get("auteur") else ""
            lignes += f"<li><b>{RECIT[y['genre']]}</b>{e(' : ' + ', '.join(detail)) if detail else ''}<br><small>le {jour(y['jour'])}{qui}</small>{f'<p>{e(texte)}</p>' if texte else ''}</li>"
        return f'<h2>Ce qui s\'est passé</h2><ol class="liste">{lignes}</ol>'

    # --- Goods that enter

    def douane(self, compte: str, jeton: str, code: str, saisie=None, lignes=None, resultat: Liquidation | None = None, message=None) -> str:  # fmt: skip
        r = self.g.douanes()[code]
        corps = f"<h1>Ce qu'un achat doit à la douane</h1><p>{e(r.nom)}. Rien n'est gardé.</p>"
        saisie = saisie or {"jour": self.g.m.aujourdhui(), "genre": "vente à distance", "assujetti": False}
        if resultat:
            x = resultat
            postes = [("Droits de douane", x.droits), *x.forfaits.items(), (f"TVA sur {dit(x.base_tva)}", x.tva)]
            tableau = "".join(f'<tr><th scope="row">{e(nom)}</th><td>{dit(m)}</td></tr>' for nom, m in postes)
            corps += f'<div class="lavis" role="status" id="resultat"><h2>À payer à la douane : {dit(x.a_payer)}</h2><div class="defile"><table class="mots">{tableau}</table></div>'
            corps += (
                "<p>La TVA s'écrit sur la déclaration de TVA de l'importateur, au lieu d'être payée ici.</p>"
                if x.tva and not x.tva_a_la_douane
                else ""
            )
            corps += f"<ul>{''.join(f'<li>{e(y)}</li>' for y in x.detail)}</ul>"
            if x.a_verifier:
                corps += f"<p>À vérifier par une personne :</p><ul>{''.join(f'<li>{e(y)}</li>' for y in x.a_verifier)}</ul>"
            if x.a_payer:
                payer, rendre = echeances(r, saisie["jour"], saisie["jour"])
                corps += f"<p>Demandé le jour de l'entrée, cela se paie avant la fin du {jour(payer)}, et se conteste jusqu'au {jour(rendre)}.</p>"
            corps += "</div>"
        contenu = champs_html(champs_douane(r), saisie, lignes) + "<p>"
        corps += self.formulaire(f"/impots/douane/{code}", jeton, contenu, "Calculer", True)
        corps += (
            f'<p><small>{e(r.source)}.</small></p><p><small>{AVERTIR}</small></p><p><a href="/impots">Tous les impôts</a></p>'
        )
        return self.cadre("Douane", corps, compte, message, "/impots")
