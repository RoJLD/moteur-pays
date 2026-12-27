"""The pages of land and building, and of services with subscribers: the map, projects, permissions, meters and bills."""

import re
from datetime import date

from app.abonnements import a_facturer, effacable
from app.gestes_commune import Guichet
from app.html import e, jour
from app.html import nombre as arrondi
from app.urbanisme import Demande, Terrains, noms_des_mesures
from modules.demarches.dossier import ACCORD, REFUSE
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.commande import expliquer, montant
from modules.services_publics.abonnement import ENTITE, QUI, Service
from modules.services_publics.comptes import RECETTES
from modules.urbanisme.autorisation import Formalite, Taxe
from modules.urbanisme.commande import CONCLUSIONS
from modules.urbanisme.geometrie import Forme
from modules.urbanisme.plan import A_VERIFIER, ENFREINT, Avis, Projet, nombre
from packs.fr.services import lire as lire_comptes

AVERTIR_URBANISME = "Le plan et le cadastre sont inventés. Aucun architecte, géomètre ni service d'urbanisme n'a relu ces règles. C'est une aide à comprendre, pas un certificat d'urbanisme ni un permis."
AVERTIR_SERVICES = (
    "Aucun service des eaux ni comptable public n'a relu ces factures. Elles servent à essayer, pas à être envoyées."
)
INSTITUTIONS = {"communes": "La commune", "departements": "Le département", "regions": "La région"}
ORIGINES = {"usagers": "Usagers", "taxe": "Taxe", "subventions": "Aides", "autres": "Autres"}
VILLE, NOM_VILLE = "angers-loire-metropole", "Angers Loire Métropole"
MARGE = 9  # metres around the map, for the scale


def euros(x: float) -> str:
    return f"{montant(round(x, 2) + 0.0)} €"


def _calcul(lignes) -> str:
    return f'<pre tabindex="0">{e(chr(10).join(lignes))}</pre>'


def _trace(forme: Forme, haut: float) -> str:
    """North is up, while a drawing counts downwards."""
    return " ".join("M" + " L".join(f"{x:g} {haut - y:g}" for x, y in anneau) + " Z" for anneau in forme)


def _centre(forme: Forme) -> tuple[float, float]:
    xs, ys = zip(*forme[0], strict=True)
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _pas(longueur: float) -> int:
    return next(p for p in (5, 10, 20, 50, 100, 200, 500, 10**6) if longueur / p <= 16)


def carte(t: Terrains, quand: date, vises: tuple[str, ...] = (), projet: tuple[Forme, ...] = (), terrain=None) -> str:
    """The plots that day, over the zones. The scale gives the metres that a project is asked for."""
    parcelles = {k: p.contour for k, p in t.cadastre.au(quand).items()}
    formes = [*parcelles.values(), *(terrain or {}).values()]
    xs, ys = zip(*(p for f in formes for anneau in f for p in anneau), strict=True)
    gauche, droite, bas, haut = min(xs), max(xs), min(ys), max(ys)
    largeur, hauteur = droite - gauche, haut - bas
    dans, dessus, police = "", "", f"{max(largeur, hauteur) / 42:.2f}"
    for z in t.lieu.plan.zones:
        if z.au(quand):
            genre = "zone urbaine" if z.urbaine else "zone"
            dans += "".join(f'<path class="{genre}" d="{_trace(c, haut)}"/>' for c in z.contours)
    for k, f in parcelles.items():
        x, y = _centre(f)
        dans += f'<path class="parcelle{" visee" if k in vises else ""}" d="{_trace(f, haut)}"/>'
        dans += f'<text x="{x:g}" y="{haut - y:g}" text-anchor="middle">{e(k)}</text>'
    dans += "".join(
        f'<path class="parcelle visee" d="{_trace(f, haut)}"/>' for k, f in (terrain or {}).items() if k not in parcelles
    )
    for s in t.lieu.plan.servitudes:
        if s.au(quand):
            dessus += "".join(f'<path class="servitude" d="{_trace(c, haut)}"/>' for c in s.contours)
    # A nested drawing cuts what goes beyond the plots.
    cadre = f'x="{gauche:g}" y="0" width="{largeur:g}" height="{hauteur:g}"'
    dans += f'<svg {cadre} viewBox="{gauche:g} 0 {largeur:g} {hauteur:g}">{dessus}</svg>'
    dans += "".join(f'<path class="projet" d="{_trace(f, haut)}"/>' for f in projet)
    pas = _pas(max(largeur, hauteur))
    for x in range(int(gauche // pas) * pas, int(droite) + 1, pas):
        dans += f'<text class="echelle" x="{x}" y="{hauteur + 6}" text-anchor="middle">{x}</text>' if x >= gauche else ""
    for y in range(int(bas // pas) * pas, int(haut) + 1, pas):
        dans += f'<text class="echelle" x="{gauche - 2:g}" y="{haut - y + 1:g}" text-anchor="end">{y}</text>' if y >= bas else ""
    vue = f"{gauche - MARGE:g} {-3:g} {largeur + MARGE + 4:g} {hauteur + MARGE + 3:g}"
    dit = f"Carte de {len(parcelles)} parcelles, le nord en haut. Leur liste est plus bas sur la page"
    dit += ". Le projet y est dessiné" if projet else ""
    legende = (
        "Le nord est en haut, l'échelle est en mètres. Fond teinté : zone urbaine. Tirets : une protection ou un risque s'ajoute."
    )
    return (
        f'<figure class="carte"><div class="defile" tabindex="0" role="group" aria-label="Carte, à faire défiler"><svg viewBox="{vue}" role="img" aria-label="{e(dit)}" font-size="{police}">{dans}</svg></div>'
        f"<figcaption><small>{legende}{' Plein : le projet.' if projet else ''}</small></figcaption></figure>"
    )


class PagesUrbanisme:
    # --- What the plan says

    @staticmethod
    def _dire_avis(x: Guichet, avis: Avis) -> str:
        noms = noms_des_mesures(x.terrains.lieu.plan)

        def detail(c) -> str:
            return (
                re.sub(r"\b[a-z]+(?:_[a-z]+)*\b", lambda m: noms.get(m[0], m[0]), c.detail)
                if c.verdict == A_VERIFIER
                else c.detail
            )

        ordre = sorted(avis.constats, key=lambda c: c.verdict != ENFREINT)
        lignes = "".join(
            f'<tr><th scope="row">{e(c.regle)}</th><td>{"<b>" if c.verdict == ENFREINT else ""}{e(c.verdict).replace(" ", "&nbsp;")}{"</b>" if c.verdict == ENFREINT else ""}</td><td>{e(detail(c))}<br><small>{e(c.source)}</small></td></tr>'
            for c in ordre
        )
        tete = '<tr><th scope="col">Règle</th><th scope="col">Verdict</th><th scope="col">Détail</th></tr>'
        table = f'<div class="defile"><table class="mots"><thead>{tete}</thead><tbody>{lignes}</tbody></table></div>' if lignes else ""  # fmt: skip
        return f"<p><b>{CONCLUSIONS[avis.conforme]}.</b></p>{table}"

    @staticmethod
    def _dire_formalite(f: Formalite) -> str:
        if f.demarche is None:
            corps = "<p>Aucune autorisation à demander. Le plan s'applique quand même.</p>"
        else:
            corps = f"<p>À demander : <b>{e(f.demarche.nom.lower())}</b>. Réponse en {f.demarche.delai.mois} mois une fois le dossier complet.</p>"
            corps += "<p>Un architecte est obligatoire.</p>" if f.architecte else ""
        return corps + f"<details><summary>Le calcul, règle par règle</summary>{_calcul(f.pourquoi)}</details>"

    @staticmethod
    def _dire_taxe(t: Taxe) -> str:
        parts = "".join(f'<tr><th scope="row">{e(INSTITUTIONS.get(q, q))}</th><td>{euros(x)}</td></tr>' for q, x in t.parts.items() if x)  # fmt: skip
        quand = f", en {t.versements} versements" if t.versements > 1 else ""
        table = f'<div class="defile"><table><tbody>{parts}</tbody></table></div>' if parts else ""
        return f"<p><b>{euros(t.total)}</b>{quand}, aux valeurs du {jour(t.jour)}.</p>{table}<details><summary>Le calcul, règle par règle</summary>{_calcul(t.pourquoi)}</details>"

    def _hors_calcul(self, x: Guichet) -> str:
        points = "".join(f"<li>{e(y)}</li>" for y in x.terrains.lieu.droit.a_verifier)
        return f"<details><summary>Ce que ce calcul ne couvre pas</summary><ul>{points}</ul></details>"

    def essai_projet(self, x: Guichet, projet: Projet, avis: Avis, f: Formalite) -> str:
        corps = f"<h2>« {e(projet.nom)} », vu par le plan</h2>{self._dire_avis(x, avis)}{self._dire_formalite(f)}"
        corps += carte(x.terrains, x.jour, projet.parcelles, projet.contours) + self._hors_calcul(x)
        return f'<div class="lavis" role="status" id="resultat">{corps}<p>Rien n\'est déposé.</p></div>'

    def essai_taxe(self, x: Guichet, t: Taxe) -> str:
        return f'<div class="lavis" role="status" id="resultat"><h2>La taxe serait de</h2>{self._dire_taxe(t)}{self._hors_calcul(x)}</div>'

    # --- The desk

    def commune_urbanisme(self, compte: str) -> str:
        x = self.g.guichet(compte, "urbanisme")
        t, plan = x.terrains, x.terrains.lieu.plan
        tient = self.g.sert(compte, "urbanisme")
        corps = f'<h1>Urbanisme</h1><p class="message">{AVERTIR_URBANISME}</p>' + self._gestes_commune(compte, "urbanisme")
        visibles = {k: d for k, d in t.demandes.items() if tient or compte == d.qui}
        for titre, finies in (("Demandes en cours", False), ("Demandes terminées", True)):
            lignes = "".join(self._ligne_demande(x, k, d) for k, d in visibles.items() if d.finie(x.jour) == finies)
            corps += f'<h2>{titre}</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        corps += carte(t, x.jour)
        lignes = "".join(
            f'<li><a href="/commune/urbanisme/{k}">Parcelle {e(k)}</a><br><small>{nombre(p.aire)} m²</small></li>'
            for k, p in sorted(t.cadastre.au(x.jour).items())
        )
        corps += f'<h2>Parcelles</h2><ul class="liste">{lignes}</ul><h2>Ce que le plan demande</h2>'
        for z in (*plan.zones, *plan.servitudes):
            if z.au(x.jour):
                corps += self._secteur(plan, z, x.jour)
        accordes = [d for d in t.demandes.values() if d.statut(x.jour) == "accordé"]
        lignes = "".join(f"<li>{e(d.formalite.demarche.nom)}, sur {e(', '.join(d.projet.parcelles))}, le {jour(d.dossier.etat(x.jour).depuis)}</li>" for d in accordes)  # fmt: skip
        corps += f"<h2>Autorisations accordées</h2><ul>{lignes}</ul>" if lignes else ""
        corps += (
            f"<p><small>{e(plan.nom)}. {e(t.cadastre.nom)}. {e(t.lieu.droit.nom)}, lu le {jour(t.lieu.droit.lu_le)}.</small></p>"
        )
        return self._page_commune(compte, "Urbanisme", corps + '<p><a href="/commune">La mairie</a></p>')

    @staticmethod
    def _secteur(plan, z, quand: date) -> str:
        regles = [f"Interdit : {', '.join(plan.usages[u].lower() for u in z.interdits)}"] if z.interdits else []
        for r in z.regles:
            if (r.debut is None or r.debut <= quand) and (r.fin is None or quand < r.fin):
                f, unite = (100 if r.unite == "%" else 1), f" {r.unite}" if r.unite else ""
                bornes = [f"au moins {nombre(r.min * f)}{unite}"] if r.min is not None else []
                bornes += [f"au plus {nombre(r.max * f)}{unite}"] if r.max is not None else []
                regles.append(f"{r.nom} : {' et '.join(bornes)}" + (f", multiplié par le nombre de {r.par}" if r.par else ""))
        regles += [f"Accord à obtenir : {z.accord}"] if z.accord else []
        return f"<h3>{e(z.nom)}</h3><ul>{''.join(f'<li>{e(y)}</li>' for y in regles)}</ul>"

    @staticmethod
    def _ligne_demande(x: Guichet, code: str, d: Demande) -> str:
        etat = d.dossier.etat(x.jour)
        quand = f", réponse due avant la fin du {jour(etat.limite)}" if etat.limite and not d.finie(x.jour) else ""
        return f'<li><a href="/commune/urbanisme/{code}">{e(d.projet.nom)}</a> <span class="statut">{e(d.statut(x.jour))}</span><br><small>{e(d.formalite.demarche.nom)}, {d.qui}{quand}</small></li>'

    @staticmethod
    def _parcelles(codes: list[str]) -> str:
        return ", ".join(f'<a href="/commune/urbanisme/{e(k)}">{e(k)}</a>' for k in codes)

    def commune_terrain(self, compte: str, code: str) -> str:
        if code.startswith("projet-"):
            return self._commune_demande(compte, code)
        x = self.g.guichet(compte, "urbanisme", code)
        c = x.terrains.cadastre
        p = c.lire(code)
        corps = f"<h1>Parcelle {e(code)}</h1><p>{nombre(p.aire)} m². "
        corps += f"Elle existe depuis le {jour(p.depuis)}." if p.depuis else ""
        corps += f" Elle n'existe plus depuis le {jour(p.fin)}.</p>" if p.fin else "</p>"
        corps += self._gestes_commune(compte, "urbanisme", code)
        corps += carte(x.terrains, x.jour, (code,), terrain={code: p.contour} if p.fin else None)
        if zones := [z.nom for z in (*x.terrains.lieu.plan.zones, *x.terrains.lieu.plan.servitudes) if z.au(x.jour) and z.touche([p.contour]) > 0.5]:  # fmt: skip
            corps += f"<h2>Ce qui s'y applique</h2><ul>{''.join(f'<li>{e(z)}</li>' for z in zones)}</ul>"
        if meres := c.origine(code):
            corps += f"<p>Elle vient de : {self._parcelles(meres)}.</p>"
        if filles := [k for k, y in c.parcelles.items() if code in y.meres]:
            corps += f"<p>Elle est devenue : {self._parcelles(filles)}.</p>"
        if self.g.sert(compte, "urbanisme"):
            lignes = "".join(
                f"<li>{e(', '.join(f'{qui} ({part})' for qui, part in d.parts.items()))}<br><small>{'Depuis le ' + jour(d.depuis) if d.depuis else 'Date inconnue'}, {e(d.acte)}</small></li>"
                for d in reversed(c.detentions.get(code, []))
            )
            corps += f'<h2>Propriétaires, par leur code</h2><ul class="liste">{lignes}</ul><p><small>Le cadastre ne prouve pas la propriété. Seule la mairie voit ces codes.</small></p>'  # fmt: skip
        return self._page_commune(compte, f"Parcelle {code}", corps + '<p><a href="/commune/urbanisme">Urbanisme</a></p>')

    def _commune_demande(self, compte: str, code: str) -> str:
        x = self.g.ouvrir_en_mairie(compte, "urbanisme", code)
        d = x.terrains.demandes[code]
        dossier, etat, statut = d.dossier, d.dossier.etat(x.jour), d.statut(x.jour)
        corps = f'<h1>{e(d.projet.nom)}</h1><p>{e(dossier.demarche.nom)}, demandé par {d.qui}, sur {e(", ".join(d.projet.parcelles))} <span class="statut">{e(statut)}</span></p>'
        if etat.implicite and etat.statut != REFUSE:
            corps += "<p>La mairie n'a pas répondu à temps : son silence vaut accord.</p>"
        elif etat.implicite:
            corps += "<p>La mairie n'a pas répondu à temps : ici, son silence vaut refus.</p>"
        elif not d.finie(x.jour):
            corps += f"<p>Réponse due avant la fin du {jour(etat.limite)}.</p>" if etat.limite else "<p>Le délai de réponse repartira quand les pièces réclamées seront là.</p>"  # fmt: skip
        noms = {p.code: p.nom for p in dossier.demarche.pieces}
        if etat.manquantes and not d.finie(x.jour):
            corps += f"<p>Il manque :</p><ul>{''.join(f'<li>{e(noms[k])}</li>' for k in etat.manquantes)}</ul>"
        corps += self._gestes_commune(compte, "urbanisme", code)
        corps += f'<p class="message">{AVERTIR_URBANISME}</p>'
        corps += f"<h2>Le jour du dépôt, le plan disait</h2>{self._dire_avis(x, d.avis)}{self._dire_formalite(d.formalite)}"
        corps += carte(x.terrains, x.jour, d.projet.parcelles, d.projet.contours, d.terrain)
        corps += f"<h2>Taxe d'aménagement</h2>{self._dire_taxe(d.taxe)}" if d.taxe else ""
        suite = "".join(f"<li>{jour(y['jour'])} : {e(self._fait(dossier, noms, y))}</li>" for y in dossier.evenements)
        corps += f"<h2>Ce qui s'est passé</h2><ul>{suite}</ul>{self._hors_calcul(x)}"
        return self._page_commune(compte, d.projet.nom, corps + '<p><a href="/commune/urbanisme">Urbanisme</a></p>')

    @staticmethod
    def _fait(dossier, noms: dict[str, str], y: dict) -> str:
        pieces, recours = ", ".join(noms[k] for k in y.get("pieces", ())), {r.code: r.nom for r in dossier.demarche.recours}
        motif = f". {y['motif']}" if y.get("motif") else ""
        return {
            "dépôt": lambda: "demande déposée",
            "pièces reçues": lambda: f"reçu : {pieces}",
            "pièces demandées": lambda: f"réclamé avant la fin du {jour(y['limite'])} : {pieces}",
            "étape": lambda: f"{y['etape']} : {y['avis']}",
            "décision": lambda: f"{'accord' if y['sens'] == ACCORD else 'refus'}, signé {y['auteur']}{motif}",
            "retrait": lambda: "demande retirée",
            "recours": lambda: f"{recours[y['code']]}{motif}",
            "réponse au recours": lambda: f"{recours[y['code']]} : {'refus annulé' if y['succes'] else 'refus maintenu'}{motif}",
        }[y["genre"]]()

    # --- Services with subscribers

    def commune_abonnements(self, compte: str) -> str:
        x = self.g.guichet(compte, "abonnements")
        tient = self.g.sert(compte, "abonnements")
        corps = f'<h1>Eau, déchets</h1><p class="message">{AVERTIR_SERVICES}</p>' + self._gestes_commune(compte, "abonnements")
        lignes = ""
        for k, y in x.abonnes.abonnes.items():
            if tient or y.compte == compte:
                du = y.a.solde(x.jour)
                etat = "à effacer" if effacable(y, x.jour) else "fermé" if y.ferme else "à facturer" if a_facturer(y) else ""
                lignes += f'<li><a href="/commune/abonnements/{k}">{e(y.nom)}</a>{f" <span class=statut>{etat}</span>" if etat else ""}<br><small>{e(y.a.service.nom)}{f", reste {euros(du)}" if du > 0 else ""}</small></li>'
        titre = "Abonnés" if tient else "Vos abonnements"
        corps += f'<h2>{titre}</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        for s in x.abonnes.services.values():
            corps += f"<h2>{e(s.nom)}</h2><p><small>{e(s.source)}.</small></p>"
            corps += "<p>Il est interdit de couper ce service dans une résidence principale, même en cas d'impayé.</p>" if s.coupure_interdite else ""  # fmt: skip
            corps += f"<details><summary>À vérifier</summary><ul>{''.join(f'<li>{e(y)}</li>' for y in s.a_verifier)}</ul></details>" if s.a_verifier else ""  # fmt: skip
        corps += "<p>L'app n'écrit pas ces factures dans les comptes de la commune : un service payé par ses usagers a les siens.</p><p><a href=\"/commune/abonnements/comptes-reels\">Qui paie ces services dans une vraie ville</a></p>"
        return self._page_commune(compte, "Eau, déchets", corps + '<p><a href="/commune">La mairie</a></p>')

    def commune_abonne(self, compte: str, code: str) -> str:
        x = self.g.ouvrir_en_mairie(compte, "abonnements", code)
        y = x.abonnes.abonnes[code]
        a, s = y.a, y.a.service
        du = a.solde(x.jour)
        corps = f"<h1>{e(y.nom)}</h1><p>{e(s.nom)}, abonné depuis le {jour(a.debut)}{f', fermé le {jour(y.ferme)}' if y.ferme else ''}.</p>"
        corps += f"<p>{'Reste à payer' if du >= 0 else 'À rendre'} : <b>{euros(abs(du))}</b>.</p>"
        corps += self._gestes_commune(compte, "abonnements", code) + f'<p class="message">{AVERTIR_SERVICES}</p>'
        restes = a.restes(x.jour)
        for f in reversed(a.factures):
            titre = f"Facture {f.numero}, le {jour(f.jour)}" if f.corrige is None else f"Correction de la facture {f.corrige}, le {jour(f.jour)}"  # fmt: skip
            parts = "".join(f'<tr><th scope="row">{e(s.loi.regles[r].nom)}</th><td>{euros(v)}</td></tr>' for r, v in f.parts.items())  # fmt: skip
            corps += f'<h2>{titre}</h2><p>Du {jour(f.debut)} au {jour(f.fin)}, {nombre(f.quantite)} {e(s.unite)}.</p><div class="defile"><table><tbody>{parts}<tr><th scope="row">Total</th><td><b>{euros(f.total)}</b></td></tr></tbody></table></div>'
            if f.corrige is None:
                reste = restes.get(f.numero, 0)
                corps += f"<p>{f'Reste {euros(reste)}, à payer avant la fin du {jour(s.paiement.fin(f.jour))}' if reste else 'Payée'}.</p>"  # fmt: skip
                if a.anormale(f):
                    corps += f"<p>Consommation anormale : plus de {nombre(s.fuite.facteur)} fois l'habitude. Une fuite réparée et prouvée avant la fin du {jour(s.fuite.attestation.fin(f.jour))} donne droit à une correction.</p>"
                if etapes := a.relances(f.numero, x.jour):
                    corps += f"<p>En retard. Étapes atteintes, que l'app n'envoie pas :</p><ul>{''.join(f'<li>{e(nom)}, depuis le {jour(q)}</li>' for nom, q in etapes)}</ul>"
        releves = "".join(f"<li>{jour(q)} : {nombre(i)} {e(s.unite)}</li>" for q, i in reversed(a.releves))
        paiements = "".join(f"<li>{jour(q)} : {euros(m)}</li>" for q, m in reversed(a.paiements))
        corps += f"<h2>Relevés</h2><ul>{releves}</ul>" + (f"<h2>Paiements</h2><ul>{paiements}</ul>" if paiements else "")
        return self._page_commune(compte, y.nom, corps + '<p><a href="/commune/abonnements">Eau, déchets</a></p>')

    @staticmethod
    def essai_facture(s: Service, debut: date, fin: date, quantite: float, donnees: dict) -> str:
        parts, periodes = s.montants(debut, fin, quantite, donnees), s.periodes(debut, fin)
        lignes = "".join(f'<tr><th scope="row">{e(s.loi.regles[r].nom)}</th><td>{euros(v)}</td></tr>' for r, v in parts.items())
        corps = f"<h2>{euros(sum(parts.values()))}</h2><p>Du {jour(debut)} au {jour(fin)}, {nombre(quantite)} {e(s.unite)}.</p>"
        corps += f'<div class="defile"><table><tbody>{lignes}</tbody></table></div>'
        if len(periodes) > 1:
            corps += f"<p>Le tarif change le {', '.join(jour(a) for a, _ in periodes[1:])} : la consommation est répartie selon les jours.</p>"
        annuel = {ENTITE: {QUI: donnees | {s.quantite: quantite, s.duree: 1}}}
        calcul, vus = Calcul(s.loi, lire_situation(s.loi, annuel), periodes[-1][0]), set()
        detail = [y for p in s.parts for y in expliquer(calcul, p.regle, QUI, vus=vus)]
        corps += f"<details><summary>Le calcul pour une année entière, au tarif du {jour(periodes[-1][0])}</summary>{_calcul(detail)}</details>"
        return f'<div class="lavis" role="status" id="resultat">{corps}</div>'

    def comptes_reels(self, compte: str, trouver: float, elasticite: float, faute: str = "") -> str:
        """The real accounts of one area: what users, taxes and grants pay, and the price rise that a sum would take."""
        self.g.guichet(compte, "abonnements")
        services = sorted(lire_comptes(VILLE)[0].values(), key=lambda s: -s.recettes)

        def part(x: float) -> str:
            return f"{100 * x:.0f} %"

        tete = "".join(f'<th scope="col">{t}</th>' for t in ("Service", "Recettes, M€", *(ORIGINES[r] for r in RECETTES), "Dépenses, M€", "Épargne, M€"))  # fmt: skip
        lignes = "".join(
            f'<tr><th scope="row">{e(s.nom)}</th><td>{arrondi(s.recettes / 1e6, 1, False)}</td>{"".join(f"<td>{part(s.part(r))}</td>" for r in RECETTES)}<td>{arrondi(s.depenses / 1e6, 1, False)}</td><td>{arrondi(s.epargne / 1e6, 1, False)}</td></tr>'
            for s in services
        )
        corps = f"<h1>Qui paie l'eau, les déchets et les transports</h1><p>{NOM_VILLE}, comptes réels de {services[0].annee}. L'épargne est ce que l'année laisse avant de rembourser les emprunts et d'investir. Les noms sont ceux des comptes publiés.</p>"
        corps += f'<div class="defile" tabindex="0" role="group" aria-label="Tableau à faire défiler"><table class="comptes"><thead><tr>{tete}</tr></thead><tbody>{lignes}</tbody></table></div>'
        corps += "<h2>Et si on demandait plus aux usagers ?</h2>"
        champs = self.champ("trouver", "Somme à trouver par an, en millions d'euros", valeur=f"{trouver:g}".replace(".", ","))
        champs += self.champ("elasticite", "Réaction supposée des usagers", valeur=f"{elasticite:g}".replace(".", ","), aide="−0,2 veut dire : 10 % plus cher, 2 % consommés en moins. 0 : personne ne change rien")  # fmt: skip
        corps += f'<form method="get" action="/commune/abonnements/comptes-reels">{champs}<p><button class="fort">Calculer</button></p></form>'
        if faute:
            corps += f'<p class="message" role="status">{e(faute)}</p>'
        elif trouver:
            hausses = "".join(f'<tr><th scope="row">{e(s.nom)}</th><td>{nombre(round(100 * s.hausse(trouver * 1e6, elasticite), 1))} %</td></tr>' for s in services if s.postes.get("usagers", 0.0) > abs(trouver) * 1e6)  # fmt: skip
            corps += f'<div class="lavis" role="status" id="resultat"><p>Hausse du prix, si ce service trouvait seul cette somme :</p><div class="defile"><table><tbody>{hausses}</tbody></table></div><p>Les coûts sont supposés les mêmes. La réaction est une hypothèse, pas une mesure.</p></div>'
        return self._page_commune(
            compte, "Qui paie ces services", corps + '<p><a href="/commune/abonnements">Eau, déchets</a></p>'
        )
