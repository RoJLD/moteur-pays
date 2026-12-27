"""The pages of an association: one's own fee, the members, the forms of the officers, and the general meetings."""

from datetime import date

from app.association import FONDATION, a_piece
from app.gestes import liens_gestes
from app.html import e, jour, md, pluriel
from app.saisie import champs_html, nombre_lignes, valeurs_html
from app.tenue import Tenue, nom_voix
from modules.deliberation.assemblees import rediger
from modules.deliberation.votes import ABSTENTION, CONTRE, POUR
from modules.institution.institution import BUDGET, COMPTES, ELECTION, RESOLUTION, Institution, Reunion
from modules.institution.pieces.cotisations import TARIFS, Appel
from modules.institution.pieces.ventes import pour_cent
from modules.reglement import Irregularite


class PagesAssociation:
    def __init__(self):
        self.mots: dict[str, str] = {}  # account to what its last act gave, to say once on the next page

    def _retour_association(self) -> str:
        return f'<p><a href="/association">Retour à l\'{self.g.sorte()}</a></p>'

    def page_association(self, compte: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a, actes, titre = g.association(compte), g.actes_possibles(compte), g.sorte().capitalize()
        if not g.fondee():
            corps = f"<h1>{titre}</h1><p>Elle n'est pas encore créée dans l'app. Il faut sa fiche et son premier bureau.</p>"
            if FONDATION in actes:
                corps += f'<div class="rangee"><a class="bouton fort" href="/association/{FONDATION}">{e(actes[FONDATION].titre)}</a></div>'
            corps += self._regles_composees(compte)
            mot = self.mots.pop(compte, None)
            return self.cadre(titre, corps, compte, ("bon", f"{mot}.") if mot else None, "/association")
        corps = f"<h1>{e(g.nom_membre(a, a.organisation))}</h1>"
        if membre := g.membre_de(compte):
            corps += self._mon_adhesion(a, membre, aujourdhui)
        if actes:
            corps += liens_gestes("/association", actes)
        if tient := g.tient_l_association(compte):
            corps += self._suivi_du_bureau(a, actes, aujourdhui)
        corps += self._bureau(a, aujourdhui)
        if membre or tient:
            corps += self._assemblees(a, aujourdhui)
            if a_piece(a, "formalites") and (n := len(a.actes.actes())):
                corps += f'<div class="rangee"><a class="bouton" href="/association/decisions">{e(pluriel(n, "décision")[0])}</a></div>'
        s = a.statuts
        corps += f"<p><small>{e(s.nom)}. {e(s.source)}.</small></p>"
        corps += self._regles_composees(compte)
        mot = self.mots.pop(compte, None)
        return self.cadre(titre, corps, compte, ("bon", f"{mot}.") if mot else None, "/association")

    def _mon_adhesion(self, a: Institution, membre: str, aujourdhui: date) -> str:
        dit, corps = a.comptes.regles.ecrire_montant, "<h2>Votre adhésion</h2>"
        appels = a.appels.values() if a_piece(a, "cotisations") else ()
        for x in (x for x in appels if x.membre == membre and x.reste(aujourdhui) > 0):
            corps += f'<p class="message">Il reste {dit(x.reste(aujourdhui))} à régler avant le {jour(x.echeance)}, pour la période du {jour(x.debut)} au {jour(self._dernier(x))}.</p>'
        corps += "".join(f"<p>{e(x)}</p>" for x in self._avoirs(a, membre, "Vous avez", aujourdhui))
        motif = a.empechement(membre, aujourdhui)
        corps += (
            "<p>Vous pouvez voter à l'assemblée générale.</p>"
            if motif is None
            else f"<p>Vote à l'assemblée générale : {e(motif)}.</p>"
        )
        fonctions = [a.statuts.fonctions[m.role].nom for m in a.bureau(aujourdhui) if m.personne == membre]
        return corps + (f"<p>Votre fonction : {e(', '.join(fonctions))}.</p>" if fonctions else "")

    @staticmethod
    def _avoirs(a: Institution, membre: str, sujet: str, aujourdhui: date) -> list[str]:
        """Shares, purchases of the year, and what is owed to this member."""
        dit, dits = a.comptes.regles.ecrire_montant, []
        if a_piece(a, "parts"):
            n = a.parts(membre, aujourdhui)
            dits.append(f"{sujet} {pluriel(n, 'part')[0]}, pour {dit(n * a.statuts.valeur)}.")
        if a_piece(a, "ventes"):
            annee = next((k for k, x in a.comptes.exercices.items() if x.debut <= aujourdhui <= x.fin), None)
            if annee and (achats := a.achats(annee).get(membre)):
                dits.append(f"Achats de l'année {a.comptes.exercice(annee).nom} : {dit(achats)}.")
        if a_piece(a, "partage") and (du := a.a_verser.get(membre)):
            dits.append(f"À verser, en intérêts et ristournes : {dit(du)}.")
        return dits

    @staticmethod
    def _dernier(x: Appel) -> date:
        return date.fromordinal(x.fin.toordinal() - 1)

    def _suivi_du_bureau(self, a: Institution, actes: dict, aujourdhui: date) -> str:
        g, dit, corps = self.g, a.comptes.regles.ecrire_montant, ""
        taches = "".join(
            f"<li>{e(t)}{f', avant le {jour(limite)}' if limite else ''}</li>" for limite, t in a.a_faire(aujourdhui)
        )
        corps += f'<h2>À faire</h2><ul class="liste">{taches}</ul>' if taches else ""
        lignes = ""
        for x, rappels in a.relances(aujourdhui) if a_piece(a, "cotisations") else ():
            encaisser = f' <a href="/association/encaissement?sur={x.code}">Encaisser</a>' if "encaissement" in actes else ""
            combien = f", {rappels} rappel{'s' if rappels > 1 else ''} à avoir fait" if rappels else ""
            lignes += f"<li><b>{e(g.nom_membre(a, x.membre))}</b>, {dit(x.reste(aujourdhui))}{encaisser}<br><small>depuis le {jour(x.echeance)}{combien}</small></li>"
        corps += f'<h2>Cotisations en retard</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        n = len(a.membres(aujourdhui))
        corps += f'<div class="rangee"><a class="bouton" href="/association/membres">{e(pluriel(n, "membre")[0])}</a></div>'
        if a_piece(a, "ventes"):
            for annee, x in a.comptes.exercices.items():
                if not x.clos and (achats := a.achats(annee)):
                    corps += f"<p>Ventes {x.nom} : {dit(sum(achats.values()))}, dont {pour_cent(a.part_des_clients(annee))} à des non-membres.</p>"
        if a_piece(a, "parts"):
            corps += f"<p>Capital : {dit(a.montant_capital())}.</p>"
        if a_piece(a, "dons") and a.recus:
            recus = "".join(
                f"<li>{e(x['numero'])}, {e(g.nom_membre(a, x['donateur']))}, {dit(x['montant'])}</li>" for x in reversed(a.recus)
            )
            annee = aujourdhui.year - 1
            faits, total = a.dons_a_declarer(annee)
            corps += f'<details><summary>Reçus fiscaux</summary><ul class="liste">{recus}</ul><p>À déclarer pour {annee} : {faits}, pour {dit(total)} en tout.</p></details>'
        return corps

    def _bureau(self, a: Institution, aujourdhui: date) -> str:
        lignes = ""
        for code, f in a.statuts.fonctions.items():
            siens = [m for m in a.bureau(aujourdhui) if m.role == code]
            for m in siens:
                fin = f", jusqu'au {jour(t)}" if (t := a.termes[m.code]) else ""
                lignes += f"<li><b>{e(f.nom)}</b> : {e(self.g.nom_membre(a, m.personne))}<br><small>depuis le {jour(m.debut)}{fin}</small></li>"
            if not siens:
                lignes += f'<li><b>{e(f.nom)}</b> <span class="statut">à pourvoir</span></li>'
        return f'<h2>Bureau</h2><ul class="liste">{lignes}</ul>'

    def _assemblees(self, a: Institution, aujourdhui: date) -> str:
        lignes = ""
        for r in sorted(a.reunions.values(), key=lambda r: r.seance, reverse=True):
            etat = "procès-verbal enregistré" if r.pv else "à venir" if r.seance > aujourdhui else "procès-verbal attendu"
            lignes += f'<li><a href="/association/assemblees/{r.code}">Assemblée générale du {jour(r.seance)}</a> <span class="statut">{etat}</span></li>'
        return f'<h2>Assemblées générales</h2><ul class="liste">{lignes}</ul>' if lignes else ""

    # --- Members

    def membres_association(self, compte: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a, relies = g.association(compte), set(g.etat.relies.values())
        noms = {m: g.nom_membre(a, m) for m in a.membres(aujourdhui)}
        lignes = ""
        for m, nom in sorted(noms.items(), key=lambda x: x[1].casefold()):
            motif = a.empechement(m, aujourdhui)
            colonnes = ""
            if a_piece(a, "cotisations"):
                du = sum(x.reste(aujourdhui) for x in a.appels.values() if x.membre == m)
                colonnes += f"<td>{a.comptes.regles.ecrire_montant(du) if du else 'à jour'}</td>"
            if a_piece(a, "parts"):
                colonnes += f"<td>{a.parts(m, aujourdhui)}</td>"
            lignes += (
                f'<tr><th scope="row"><a href="/association/membres/{m}">{e(nom)}</a></th>{colonnes}'
                f"<td>{e(motif or 'oui')}</td><td>{'oui' if m in relies else 'non'}</td></tr>"
            )
        votants = len(a.electeurs(aujourdhui))
        titres = '<th scope="col">Reste à payer</th>' if a_piece(a, "cotisations") else ""
        titres += '<th scope="col">Parts</th>' if a_piece(a, "parts") else ""
        corps = (
            f"<h1>Membres</h1><p>{e(pluriel(len(noms), 'membre')[0])}, dont {votants} {'peuvent' if votants > 1 else 'peut'} voter aujourd'hui.</p>"
            f'<div class="defile" tabindex="0" role="region" aria-label="Membres"><table class="mots"><tr><th scope="col">Nom</th>{titres}'
            f'<th scope="col">Peut voter</th><th scope="col">Compte relié</th></tr>{lignes}</table></div>'
        )
        return self.cadre(f"Membres de l'{g.sorte()}", corps + self._retour_association(), compte, ici="/association")

    def membre_association(self, compte: str, membre: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a = g.fiche_membre(compte, membre)
        dit, actes = a.comptes.regles.ecrire_montant, g.actes_possibles(compte)
        corps = f"<h1>{e(g.nom_membre(a, membre))}</h1><p>Membre depuis le {jour(a._adhesion(membre, aujourdhui).depuis)}.</p>"
        corps += valeurs_html(g.type_fiche(membre).champs, a.registres.lire(membre, aujourdhui))
        relie = next((c for c, m in g.etat.relies.items() if m == membre), None)
        corps += f"<p>{f'Compte dans l’app : {relie}' if relie else 'Aucun compte de l’app n’est relié à ce membre'}.</p>"
        lignes = ""
        appels = a.appels.values() if a_piece(a, "cotisations") else ()
        for x in reversed([x for x in appels if x.membre == membre]):
            reste = x.reste(aujourdhui)
            etat = "annulée" if x.annule else "dispensée" if x.dispense else "réglée" if not reste else f"reste {dit(reste)}"
            encaisser = (
                f' <a href="/association/encaissement?sur={x.code}">Encaisser</a>' if reste and "encaissement" in actes else ""
            )
            lignes += (
                f'<li><b>{e(a.statuts.tarifs[x.tarif].nom)}, {dit(x.montant)}</b> <span class="statut">{etat}</span>{encaisser}'
                f"<br><small>{x.code}, du {jour(x.debut)} au {jour(self._dernier(x))}</small></li>"
            )
        corps += f'<h2>Cotisations</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        corps += "".join(f"<p>{e(x)}</p>" for x in self._avoirs(a, membre, "Cette personne a", aujourdhui))
        versements = "".join(
            f"<li>{dit(d.montant)}, {'cotisation' if d.appel else 'don'}<br><small>le {jour(d.jour)}, {d.piece}</small></li>"
            for d in reversed(getattr(a, "dons", ()))
            if d.donateur == membre
        )
        corps += f'<h2>Versements</h2><ul class="liste">{versements}</ul>' if versements else ""
        corps += f'<p><a href="/fiches/{membre}">Corriger sa fiche</a></p>' if g.peut(compte, "tenir") else ""
        return self.cadre(
            "Membre", corps + '<p><a href="/association/membres">Tous les membres</a></p>', compte, ici="/association"
        )

    # --- General meetings

    def _detail(self, a: Institution, p: dict) -> list[str]:
        """What an item puts to the vote, one line each."""
        s, regles = a.statuts, a.comptes.regles
        if p["genre"] == RESOLUTION:
            return [p["texte"], f"Majorité : {s.regles_votes[p.get('vote', 'ordinaire')].nom}"]
        if p["genre"] == ELECTION:
            return [f"Candidatures : {', '.join(self.g.nom_membre(a, m) for m in p['candidats'])}"]
        if p["genre"] == TARIFS:
            return [f"{s.tarifs[k].nom} : {regles.ecrire_montant(regles.lire_montant(m))}" for k, m in p["montants"].items()]
        if p["genre"] == BUDGET:
            return [
                f"{sens.capitalize()}, {regles.nom_compte(c) if c in regles.comptes else regles.chapitres[c].nom} : {regles.ecrire_montant(regles.lire_montant(m))}"
                for sens, c, m in p["lignes"]
            ]
        if p["genre"] == COMPTES and a_piece(a, "partage"):
            try:
                return a._dire(p)
            except Irregularite:  # the books changed since: the meeting will be told
                return []
        return []

    def convocation_association(self, a: Institution, r: Reunion) -> str:
        """The notice, to print or to send. The app sends nothing."""
        lignes = [
            f"# {self.g.nom_membre(a, a.organisation)}",
            f"## Convocation à l'assemblée générale du {jour(r.seance)}",
            f"Envoyée le {jour(r.envoyee)}.",
            "Heure et lieu : à compléter.",
            "## Ordre du jour",
        ]
        for n, p in enumerate(r.points, 1):
            detail = "".join(f"\n- {x}" for x in self._detail(a, p))
            lignes.append(f"**{n}. {p['objet']}**{detail}")
        if n := a.statuts.regles_assemblee.pouvoirs:
            lignes.append(f"Si vous ne pouvez pas venir, vous pouvez donner pouvoir à un autre membre, qui en porte {n} au plus.")
        return "\n\n".join(lignes) + "\n"

    def assemblee(self, compte: str, code: str, message=None) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a = g.association(compte)
        r, convoque = a.reunions[code], g.peut_association(compte, "convoquer")
        corps = f"<h1>Assemblée générale du {jour(r.seance)}</h1><p>Convoquée le {jour(r.envoyee)}.</p>"
        if r.pv:
            corps += f'<div class="rangee"><a class="bouton" href="/association/assemblees/{code}/proces-verbal.md">Télécharger le procès-verbal</a></div>'
            corps += md(g.en_noms(a, rediger(r.pv)))
        else:
            corps += "<h2>Ordre du jour</h2><ol>"
            for p in r.points:
                detail = "".join(f"<br>{e(x)}" for x in self._detail(a, p))
                corps += f"<li><b>{e(p['objet'])}</b>{f'<small>{detail}</small>' if detail else ''}</li>"
            corps += f'</ol><div class="rangee"><a class="bouton" href="/association/assemblees/{code}/convocation.md">Télécharger la convocation</a>'
            if convoque and r.seance <= aujourdhui:
                corps += f'<a class="bouton fort" href="/association/assemblees/{code}/seance">Enregistrer la séance</a>'
            corps += "</div>"
            if convoque and r.seance > aujourdhui:
                corps += self._a_prevenir(a, r)
        return self.cadre("Assemblée générale", corps + self._retour_association(), compte, message, "/association")

    def _a_prevenir(self, a: Institution, r: Reunion) -> str:
        g, relies, champ = self.g, set(self.g.etat.relies.values()), "courriel"
        courriels, autres = [], []
        for m in a.membres(g.m.aujourdhui()):
            if x := a.registres.lire(m, g.m.aujourdhui()).get(champ):
                courriels.append(x)
            elif m not in relies:
                autres.append(g.nom_membre(a, m))
        corps = "<h2>Prévenir les membres</h2><p>Les membres dont le compte est relié trouvent la convocation dans leur boîte. L'app n'envoie rien aux autres.</p>"
        if courriels:
            corps += f'<label for="a-copier">Adresses des membres, à mettre en copie cachée</label><textarea id="a-copier" readonly>\n{e(", ".join(courriels))}</textarea><p><button id="copier" type="button">Copier</button></p>'
        return corps + (f"<p>Sans courriel ni compte relié : {e(', '.join(autres))}.</p>" if autres else "")

    # --- Decisions that wait to be published

    def decisions_association(self, compte: str) -> str:
        g, r = self.g, self.g.association(compte).actes
        a, aujourdhui, corps = g.association(compte), g.m.aujourdhui(), "<h1>Décisions</h1>"
        corps += "<p>Une décision ne change rien tant que ce qu'il faut faire pour elle n'est pas fait.</p>"
        annules = r._annulations()
        for numero, acte in reversed(r.actes().items()):
            depuis, effet = r.en_vigueur_le(numero), a.effets.get(numero)
            if numero in annules:
                etat = f"annulée le {jour(annules[numero])}"
            elif depuis is None:
                etat = a._reste_a_faire(numero)
            else:
                etat = f"{'compte depuis' if depuis <= aujourdhui else 'comptera à partir du'} {'le ' if depuis <= aujourdhui else ''}{jour(depuis)}"
                if effet:
                    etat += f", appliquée le {jour(effet.fait)}" if effet.fait else ", à appliquer"
            texte = "".join(f"<p>{e(g.en_noms(a, x))}</p>" for n, lignes in acte["texte"]["articles"] if n == "1" for x in lignes)
            faites = "".join(f"<br>{e(f)} le {jour(quand)}" for f, quand in r.formalites(numero).items())
            signe = f"Votée le {jour(date.fromisoformat(acte['decide_le']))}. Signée : {g.nom_membre(a, acte['signataire'])}, {acte['qualite']}."
            corps += f'<h2 id="{numero}">{e(numero)}, {e(acte["objet"])}</h2><p><span class="statut">{e(etat)}</span></p>{texte}<p><small>{e(signe)}{faites}</small></p>'
            corps += f'<p><a href="/association/decisions/{numero}.md">Télécharger le texte à publier</a></p>'
        return self.cadre("Décisions", corps + self._retour_association(), compte, ici="/association")

    def texte_decision(self, a: Institution, numero: str) -> str:
        acte = a.actes._acte(numero)
        articles = [x for n, lignes in acte["texte"]["articles"] for x in (f"**Article {n}**", *lignes)]
        quand = jour(date.fromisoformat(acte["decide_le"]))
        lignes = [
            f"# {self.g.nom_membre(a, a.organisation)}", f"## {numero}, {acte['objet']}", *articles,
            f"Votée le {quand} par l'{acte['organe'][0].lower()}{acte['organe'][1:]}.",
            f"Signé : {self.g.nom_membre(a, acte['signataire'])}, {acte['qualite']}.",
            f"Empreinte du texte : `{acte['empreinte_texte']}`",
        ]  # fmt: skip
        return self.g.en_noms(a, "\n\n".join(lignes)) + "\n"

    # --- Writing a meeting down

    def seance_association(self, compte: str, jeton: str, t: Tenue, etape: str, message=None) -> str:
        """Three pages: who came, what was voted, and the minutes to read before they are kept."""
        a, code = t.a, t.r.code
        titre = f"Séance du {jour(t.r.seance)}"
        if etape == "votes":
            corps, nom = self._saisir_votes(t), "Relire le procès-verbal"
        elif etape == "relire":
            pv = self.g.en_noms(a, rediger(t.lever()))
            suite = "ce qui est adopté s'applique aussitôt : comptes, budget, cotisations, bureau"
            if a_piece(a, "formalites"):
                suite = "chaque décision adoptée reçoit un numéro. Elle ne change rien tant qu'elle n'est pas publiée. Les élections, elles, comptent aussitôt"
            corps = f'{md(pv)}<p class="message">Une fois enregistré, il ne change plus, et {suite}.</p>'
            nom = "Enregistrer" if a_piece(a, "formalites") else "Enregistrer et appliquer"
        else:
            corps, nom = self._saisir_presences(t), "Continuer"
        suite = {"presences": "votes", "votes": "relire", "relire": "enregistrer"}[etape]
        avant = {"votes": "presences", "relire": "votes"}.get(etape)
        ici = {
            "presences": ("present", "president", "secretaire", "c.pouvoirs.", "n.pouvoirs"),
            "votes": ("r.", "c.x-", "n.x-", "v.", "d."),
        }
        caches = "".join(
            f'<input type="hidden" name="{e(k)}" value="{e(v)}">'
            for k, vs in t.f.champs.items()
            if k not in ("jeton", "vers", "ajouter") and not k.startswith(ici.get(etape, ("\0",)))
            for v in vs
        )
        boutons = f'<p class="rangee"><button class="fort" name="vers" value="{suite}">{nom}</button>'
        boutons += f'<button name="vers" value="{avant}">Revenir en arrière</button>' if avant else ""
        corps = f"<h1>{titre}</h1>" + self.formulaire(
            f"/association/assemblees/{code}/seance", jeton, caches + corps + boutons + "</p>"
        )
        return self.cadre(titre, corps + self._retour_association(), compte, message, "/association")

    def _saisir_presences(self, t: Tenue) -> str:
        coches = set(t.presents)
        cases = "".join(
            f'<label class="choix"><input type="checkbox" name="present" value="{m}"{" checked" if m in coches else ""}>{e(n)}</label>'
            for n, m in t.electeurs.items()
        )
        gens = {"": "Choisir"} | {m: n for n, m in t.electeurs.items()}
        n = nombre_lignes(t.f, "pouvoirs") + (t.f["ajouter"] == "pouvoirs")
        return (
            "<p>Seules les personnes qui peuvent voter ce jour-là sont proposées.</p>"
            f'<label for="president">Qui a présidé</label>{self.liste("president", gens, t.f["president"])}'
            f'<label for="secretaire">Qui a écrit le procès-verbal <small>(facultatif)</small></label>{self.liste("secretaire", gens, t.f["secretaire"])}'
            f"<fieldset><legend>Personnes présentes</legend>{cases}</fieldset>"
            + champs_html(t.champs_pouvoirs, {"pouvoirs": t.pouvoirs}, {"pouvoirs": n})
        )

    def _saisir_votes(self, t: Tenue) -> str:
        s = t.ouvrir()
        comptes, requis = s.quorum()
        corps = f"<p>{comptes} membres présents ou représentés comptent pour le quorum. Il en faut {requis}.</p>"
        if comptes < requis:
            return (
                corps
                + "<p class=\"message\">Le quorum n'est pas atteint : aucun vote n'est possible. Enregistrez la séance, puis convoquez une seconde assemblée.</p>"
            )
        for p in t.votes:
            code = p["code"]
            corps += f"<h2>{e(p['objet'])}</h2>" + "".join(f"<p><small>{e(x)}</small></p>" for x in self._detail(t.a, p))
            if p["genre"] == ELECTION:
                corps += self._saisir_election(t, p)
                continue
            choix = {
                "": "Pas de vote sur ce point",
                POUR: "Toutes et tous pour",
                CONTRE: "Toutes et tous contre",
                ABSTENTION: "Toutes et tous s'abstiennent",
            }
            champ = t.champs_exceptions(s, code)
            n = nombre_lignes(t.f, champ[0].code) + (t.f["ajouter"] == champ[0].code)
            saisie = {champ[0].code: t.exceptions(champ[0])}
            corps += (
                f'<label for="r.{code}">Vote de l\'assemblée</label>{self.liste(f"r.{code}", choix, t.f[f"r.{code}"])}'
                f"<details{' open' if saisie[champ[0].code] or n > 1 else ''}><summary>Sauf ces personnes</summary>{champs_html(champ, saisie, {champ[0].code: n})}</details>"
            )
        return corps

    def _saisir_election(self, t: Tenue, p: dict) -> str:
        code, corps = p["code"], ""
        demandes = max([t.tours.get(code, 1), *(n for n in (2, 3, 4) if nom_voix(code, n, None) in t.f.champs)])
        for tour in range(1, demandes + 1):
            champs = "".join(
                f'<label>{e(nom)}<input type="text" inputmode="numeric" name="{x}" value="{e(t.f[x])}"></label>'
                for nom, x in [
                    *((self.g.nom_membre(t.a, m), nom_voix(code, tour, m)) for m in p["candidats"]),
                    ("Bulletins blancs", nom_voix(code, tour, None)),
                ]
            )
            corps += f"<fieldset class=ligne><legend>Voix, tour {tour}</legend>{champs}</fieldset>"
        if tenus := t.egalites.get(code) or (p["candidats"] if t.f[f"d.{code}"] else ()):
            gens = {"": "Choisir"} | {m: self.g.nom_membre(t.a, m) for m in tenus}
            corps += f"<label for=\"d.{code}\">En cas d'égalité, qui l'emporte selon les statuts</label>{self.liste(f'd.{code}', gens, t.f[f'd.{code}'])}"
        return corps
