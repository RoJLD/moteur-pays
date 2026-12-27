"""The pages of purchases and grants: what every member may see, and the steps of those who handle the money."""

from app.achats import Etabli, classement, statut
from app.gestes import liens_gestes
from app.html import duree, e, jour, paragraphes
from app.subventions import Guichet
from modules.achats.controles import avances, decoupage, habitudes, paiements_en_retard
from modules.achats.controles import subventions as points_subventions
from modules.achats.marche import PRIX

RECIT = {
    "avis": "Avis publié",
    "offre": "Offre reçue",
    "retrait": "S'est retiré de ce choix",
    "note": "Note",
    "offre écartée": "Offre écartée",
    "dispense": "Dispense de mise en concurrence",
    "choix": "Entreprise choisie",
    "information": "Autres entreprises prévenues",
    "signature": "Contrat signé",
    "modification": "Contrat modifié",
    "service fait": "Livraison constatée",
    "facture": "Facture enregistrée",
    "paiement": "Facture payée",
    "abandon": "Achat abandonné",
    "fin": "Achat terminé",
    "convention": "Convention signée",
    "engagement": "Argent réservé",
    "ordre": "Versement demandé",
    "versement": "Versé",
    "compte rendu": "Compte rendu reçu",
    "reversement": "Reversement réclamé",
}
AUTEURS = {"note", "offre écartée", "dispense", "choix", "signature", "modification", "service fait", "abandon", "retrait", "fin"}


class PagesAchats:
    def page_achats(self, compte: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        corps, tient = "<h1>Achats et subventions</h1>", g.tient_les_comptes(compte)
        if g.etat.regles_achats:
            lus = g.achats(compte)
            if g.peut(compte, "engager"):
                corps += '<div class="rangee"><a class="bouton" href="/achats/nouveau">Préparer un achat</a></div>'
            if tient:
                marches = [x.m for x in lus.values()]
                points = decoupage(marches) + habitudes(marches) + paiements_en_retard(marches, aujourdhui) + avances(marches)
                corps += self._points(points)
            lignes = "".join(self._ligne_achat(n, x) for n, x in lus.items())
            corps += "<h2>Achats</h2>" + (f'<ul class="liste">{lignes}</ul>' if lignes else "<p>Aucun achat pour l'instant.</p>")
        if siennes := g.subventions(compte):
            if tient:
                corps += self._points(points_subventions([x.s for x in siennes.values() if x.s], aujourdhui))
            lignes = "".join(self._ligne_subvention(n, x) for n, x in siennes.items())
            corps += f'<h2>{"Subventions accordées" if tient else "Vos subventions"}</h2><ul class="liste">{lignes}</ul>'
        regles = [r for r in (g.etat.regles_achats, g.etat.regles_subventions) if r]
        corps += "".join(f"<p><small>{e(r.nom)}. {e(r.source)}.</small></p>" for r in regles)
        return self.cadre("Achats", corps, compte, ici="/achats")

    @staticmethod
    def _points(points: list) -> str:
        lignes = "".join(f"<li><b>{e(p.genre.capitalize())}</b>, {e(p.qui)}<br><small>{e(p.quoi)}</small></li>" for p in points)
        return (
            f'<h2>À vérifier</h2><p>Ce sont des questions, pas des accusations.</p><ul class="liste">{lignes}</ul>'
            if lignes
            else ""
        )

    @staticmethod
    def _ligne_achat(numero: str, x: Etabli) -> str:
        m = x.m
        suite = f"{e(m.titulaire)}, {x.dit(m.montant)}" if m.titulaire else f"{x.dit(m.estimation)} estimés"
        return f'<li><a href="/achats/{numero}">{e(m.objet)}</a> <span class="statut">{statut(x)}</span><br><small>{numero}, {suite} hors taxe</small></li>'

    @staticmethod
    def _ligne_subvention(numero: str, x: Guichet) -> str:
        objet = x.s.objet if x.s else x.dossier.demarche.nom
        suite = f"{x.s._dit(x.s.montant)} accordés, {x.s._dit(x.s.verse)} versés" if x.s else "accordée, pas encore suivie"
        return (
            f'<li><a href="/subventions/{numero}">{e(objet)}</a><br><small>{numero}, {x.dossier.demandeur}, {suite}</small></li>'
        )

    # --- One purchase

    def achat(self, compte: str, numero: str) -> str:
        g = self.g
        x = g.achat(compte, numero)
        m, p, tient = x.m, x.m.procedure, g.tient_les_comptes(compte)
        corps = f'<h1>{e(m.objet)}</h1><p><span class="statut">{statut(x)}</span> <small>{numero}, {e(x.regles.categories[m.categorie])}, préparé le {jour(m.besoin)}</small></p>'
        if tient:
            corps += self._etape(x) + liens_gestes(f"/achats/{numero}", g.gestes_achat(compte, x))
        corps += self._contrat(x)
        corps += f"<h2>Procédure</h2><p><b>{e(p.nom)}</b>, pour {x.dit(m.estimation)} estimés hors taxe.</p><ul>"
        if dispense := m._dernier("dispense"):
            corps += f"<li>Sans mise en concurrence : {e(x.regles.dispenses[dispense['cas']])}. {e(dispense['motif'])}</li>"
        else:
            corps += f"<li>Publier : {e(', '.join(p.publicite))}</li>" if p.publicite else ""
            corps += f"<li>Laisser au moins {duree(p.reception)} pour répondre</li>" if p.reception else ""
            corps += f"<li>Demander {p.offres} offres</li>" if p.offres > 1 else ""
            corps += (
                f"<li>Attendre {duree(p.attente)} entre la réponse aux entreprises non retenues et la signature</li>"
                if p.attente
                else ""
            )
        criteres = ", ".join(f"{c.nom} {float(100 * c.poids):g} %".replace(".", ",") for c in m.criteres)
        corps += f"<li>Critères : {e(criteres)}</li><li>Payer en {duree(x.regles.paiement.delai)}</li></ul>"
        if tient:
            corps += self._offres(x) + self._recit_achat(m.evenements, x)
        elif m._offres:
            corps += f"<p>Offres reçues : {len(m._offres)}.</p>"
        mot = self.mots.pop(compte, None)
        return self.cadre(
            m.objet,
            corps + '<p><a href="/achats">Tous les achats</a></p>',
            compte,
            ("bon", f"{mot}.") if mot else None,
            "/achats",
        )

    @staticmethod
    def _etape(x: Etabli) -> str:
        """What the rules are waiting for, when it is not up to anyone here."""
        m = x.m
        if x.a_choisir and x.fermees:
            return f"<p>Les offres restent fermées jusqu'au {jour(m._dernier('avis')['limite'])} inclus. {len(m._offres)} reçues.</p>"
        if x.a_choisir and m._offres and classement(x) is None:
            return "<p>Il manque des notes : le choix vient ensuite.</p>"
        if x.ouvert and m._dernier("information") and (attente := m.signable_apres()) and x.jour <= attente:
            return f"<p>Signature possible après le {jour(attente)} : les autres entreprises peuvent contester d'ici là.</p>"
        return ""

    def _contrat(self, x: Etabli) -> str:
        m = x.m
        if not m.titulaire:
            return ""
        signature = m._dernier("signature")
        plus = f", dont {x.dit(m.montant - signature['montant'])} de modifications" if m.montant != signature["montant"] else ""
        mois = f", pour {m.duree_mois} mois" if m.duree_mois else ""
        corps = f"<h2>Contrat</h2><p><b>{e(m.titulaire)}</b>, {x.dit(m.montant)} hors taxe{plus}{mois}. Signé le {jour(signature['jour'])}.</p>"
        dit, d = x.comptes.regles.ecrire_montant, m.depense
        corps += f"<p>{x.dit(m.constate)} livrés, {x.dit(m.facture)} facturés hors taxe. {dit(d.verse)} payés sur {dit(d.promis)}, taxe comprise.</p>"
        lignes = "".join(
            f"<li>{x.dit(y['ecart'])}<br><small>le {jour(y['jour'])}, {e(y['motif'])}</small></li>"
            for y in m._tous("modification")
        )
        return corps + (f'<ul class="liste">{lignes}</ul>' if lignes else "")

    @staticmethod
    def _offres(x: Etabli) -> str:
        m = x.m
        if not m._offres or x.fermees:
            return ""
        notes, lignes = dict(classement(x) or ()), ""
        autres = [c.nom for c in m.criteres if c.nom != PRIX]
        for o in sorted(m._offres.values(), key=lambda o: (o.ecartee is not None, -notes.get(o.entreprise, 0), o.montant)):
            moyennes = [sum(n.values()) / len(n) if (n := o.notes.get(c)) else None for c in autres]
            total = "écartée" if o.ecartee else f"{float(notes[o.entreprise]):.1f}" if o.entreprise in notes else "à noter"
            cases = [x.dit(o.montant), *("" if n is None else f"{n:.0f}" for n in moyennes), total.replace(".", ",")]
            lignes += f'<tr><th scope="row">{e(o.entreprise)}</th>{"".join(f"<td>{e(y)}</td>" for y in cases)}</tr>'
        titres = "".join(
            f'<th scope="col">{e(t)}</th>'
            for t in ("Entreprise", "Hors taxe", *(a[:1].upper() + a[1:] for a in autres), "Total sur 100")
        )
        return f'<h2>Offres</h2><div class="defile" tabindex="0" role="region" aria-label="Offres"><table class="comptes"><tr>{titres}</tr>{lignes}</table></div>'

    def _recit_achat(self, evenements: list[dict], x: Etabli | Guichet) -> str:
        lignes = ""
        for y in evenements:
            detail = [y[k] for k in ("entreprise", "critere", "numero", "objet") if y.get(k)]
            detail += [", ".join(y["supports"])] if "supports" in y else []
            detail += [f"jusqu'au {jour(y['limite'])}"] if "limite" in y else []
            detail += [f"{y['note']} sur 100"] if "note" in y else []
            if isinstance(x, Etabli):
                detail += [x.dit(y[k]) for k in ("montant", "ecart", "retard") if y.get(k)]
                detail += [x.regles.dispenses[y["cas"]]] if "cas" in y else []
            else:
                detail += [x.s._dit(y[k]) for k in ("montant", "du") if y.get(k) is not None]
            saisi = f", saisi le {jour(y['inscrit_le'])}" if y.get("inscrit_le") else ""
            qui = f", par {y['auteur']}" if y["genre"] in AUTEURS and y.get("auteur") else ""
            lettres = "".join(f"<li>{e(a)} : {e(b)}</li>" for a, b in y.get("lettres", {}).items())
            lettres = f"<p>À écrire à chacune :</p><ul>{lettres}</ul>" if lettres else ""
            lignes += (
                f"<li><b>{RECIT[y['genre']]}</b>{e(' : ' + ', '.join(detail)) if detail else ''}<br><small>le {jour(y['jour'])}{saisi}{qui}</small>"
                f"{paragraphes(y.get('motif', ''))}{lettres}</li>"
            )
        return f'<h2>Ce qui s\'est passé</h2><ol class="liste">{lignes}</ol>' if lignes else ""

    # --- One grant

    def subvention(self, compte: str, numero: str) -> str:
        g, x = self.g, self.g.subvention(compte, numero)
        s, gestes, sienne = (
            x.s,
            liens_gestes(f"/subventions/{numero}", g.gestes_subvention(compte, x)),
            compte == x.dossier.demandeur,
        )
        if s is None:
            corps = f"<h1>{e(x.dossier.demarche.nom)}</h1><p>Demande {numero}, de {x.dossier.demandeur}. Elle est accordée"
            corps += ", et personne ne suit encore son versement.</p>" + gestes
        else:
            corps = f"<h1>{e(s.objet)}</h1><p>{'Votre demande' if sienne else 'Demande'} {numero}{'' if sienne else ', de ' + x.dossier.demandeur}.</p>"
            corps += f"<p><b>{s._dit(s.montant)}</b> accordés le {jour(s.notifie_le)}, <b>{s._dit(s.verse)}</b> versés.</p>"
            rendu = s._dernier("compte rendu")
            if s.a_rendre:
                corps += f'<p class="message">{s._dit(s.a_rendre)} n\'ont pas servi, et sont à rendre.</p>'
            if (limite := s.compte_rendu_avant()) and not rendu:
                corps += f"<p>Compte rendu attendu avant la fin du {jour(limite)}.</p>"
            if s.convention_requise and not s.convention:
                corps += f"<p>Au-delà de {s._dit(s.regles.convention)}, une convention est signée avant tout versement.</p>"
            corps += gestes
            if s.convention:
                suit = " L'aide baisse si le projet coûte moins que prévu." if s.convention.proportionnelle else ""
                corps += f"<h2>Convention</h2><p>{e(s.convention.objet)}.{suit}</p>"
            if prevus := s.echeancier():
                corps += (
                    '<h2>Versements prévus</h2><ul class="liste">'
                    + "".join(
                        f"<li>{s._dit(m)}, {'' if s.convention else 'au plus tard '}le {jour(j)}</li>" for j, m in prevus.items()
                    )
                    + "</ul>"
                )
            corps += self._recit_achat(s.evenements, x)
        mot = self.mots.pop(compte, None)
        corps += (
            f'<p><a href="/achats">Achats et subventions</a>{f" <a href=/demandes/{numero}>La demande</a>" if sienne else ""}</p>'
        )
        return self.cadre("Subvention", corps, compte, ("bon", f"{mot}.") if mot else None, "/achats")
