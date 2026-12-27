"""The pages of an association: one's own fee, the members, the forms of the officers, and the general meetings."""

from datetime import date

from app.association import ACTES, FONDATION
from app.html import e, jour, md, pluriel
from app.saisie import champs_html, nombre_lignes, valeurs_html
from app.tenue import Tenue, nom_voix
from modules.association.association import BUDGET, ELECTION, RESOLUTION, TARIFS, Appel, Association, Reunion
from modules.deliberation.assemblees import rediger
from modules.deliberation.votes import ABSTENTION, CONTRE, POUR

RETOUR = '<p><a href="/association">Retour à l\'association</a></p>'


class PagesAssociation:
    def __init__(self):
        self.mots: dict[str, str] = {}  # account to what its last act gave, to say once on the next page

    def page_association(self, compte: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a, actes = g.association(compte), g.actes_possibles(compte)
        if not g.fondee():
            corps = "<h1>Association</h1><p>Elle n'est pas encore créée dans l'app. Il faut sa fiche et son premier bureau.</p>"
            if FONDATION in actes:
                corps += (
                    f'<div class="rangee"><a class="bouton fort" href="/association/{FONDATION}">Créer l\'association</a></div>'
                )
            return self.cadre("Association", corps, compte, ici="/association")
        corps = f"<h1>{e(g.nom_membre(a, a.organisation))}</h1>"
        if membre := g.membre_de(compte):
            corps += self._mon_adhesion(a, membre, aujourdhui)
        if actes:
            corps += self._liens_actes(actes)
        if tient := g.tient_l_association(compte):
            corps += self._suivi_du_bureau(a, actes, aujourdhui)
        corps += self._bureau(a, aujourdhui)
        if membre or tient:
            corps += self._assemblees(a, aujourdhui)
        s = a.statuts
        corps += f"<p><small>{e(s.nom)}. {e(s.source)}.</small></p>"
        mot = self.mots.pop(compte, None)
        return self.cadre("Association", corps, compte, ("bon", f"{mot}.") if mot else None, "/association")

    def _mon_adhesion(self, a: Association, membre: str, aujourdhui: date) -> str:
        dit, corps = a.comptes.regles.ecrire_montant, "<h2>Votre adhésion</h2>"
        for x in (x for x in a.appels.values() if x.membre == membre and x.reste(aujourdhui) > 0):
            corps += f'<p class="message">Il reste {dit(x.reste(aujourdhui))} à régler avant le {jour(x.echeance)}, pour la période du {jour(x.debut)} au {jour(self._dernier(x))}.</p>'
        motif = a.empechement(membre, aujourdhui)
        corps += (
            "<p>Vous pouvez voter à l'assemblée générale.</p>"
            if motif is None
            else f"<p>Vote à l'assemblée générale : {e(motif)}.</p>"
        )
        fonctions = [a.statuts.fonctions[m.role].nom for m in a.bureau(aujourdhui) if m.personne == membre]
        return corps + (f"<p>Votre fonction : {e(', '.join(fonctions))}.</p>" if fonctions else "")

    @staticmethod
    def _dernier(x: Appel) -> date:
        return date.fromordinal(x.fin.toordinal() - 1)

    @staticmethod
    def _liens_actes(actes: dict) -> str:
        def liens(courants: bool) -> str:
            return "".join(
                f'<a class="bouton" href="/association/{k}">{e(f.titre)}</a>' for k, f in actes.items() if f.courante == courants
            )

        corps = f'<div class="rangee">{x}</div>' if (x := liens(True)) else ""
        if autres := liens(False):
            corps += (
                f'<details{"" if x else " open"}><summary>Autres gestes</summary><div class="rangee">{autres}</div></details>'
            )
        return corps

    def _suivi_du_bureau(self, a: Association, actes: dict, aujourdhui: date) -> str:
        g, dit, corps = self.g, a.comptes.regles.ecrire_montant, ""
        taches = "".join(
            f"<li>{e(t)}{f', avant le {jour(limite)}' if limite else ''}</li>" for limite, t in a.a_faire(aujourdhui)
        )
        corps += f'<h2>À faire</h2><ul class="liste">{taches}</ul>' if taches else ""
        lignes = ""
        for x, rappels in a.relances(aujourdhui):
            encaisser = f' <a href="/association/encaissement?sur={x.code}">Encaisser</a>' if "encaissement" in actes else ""
            combien = f", {rappels} rappel{'s' if rappels > 1 else ''} à avoir fait" if rappels else ""
            lignes += f"<li><b>{e(g.nom_membre(a, x.membre))}</b>, {dit(x.reste(aujourdhui))}{encaisser}<br><small>depuis le {jour(x.echeance)}{combien}</small></li>"
        corps += f'<h2>Cotisations en retard</h2><ul class="liste">{lignes}</ul>' if lignes else ""
        n = len(a.membres(aujourdhui))
        corps += f'<div class="rangee"><a class="bouton" href="/association/membres">{e(pluriel(n, "membre")[0])}</a></div>'
        if a.recus:
            recus = "".join(
                f"<li>{e(x['numero'])}, {e(g.nom_membre(a, x['donateur']))}, {dit(x['montant'])}</li>" for x in reversed(a.recus)
            )
            annee = aujourdhui.year - 1
            faits, total = a.dons_a_declarer(annee)
            corps += f'<details><summary>Reçus fiscaux</summary><ul class="liste">{recus}</ul><p>À déclarer pour {annee} : {faits}, pour {dit(total)} en tout.</p></details>'
        return corps

    def _bureau(self, a: Association, aujourdhui: date) -> str:
        lignes = ""
        for code, f in a.statuts.fonctions.items():
            siens = [m for m in a.bureau(aujourdhui) if m.role == code]
            for m in siens:
                fin = f", jusqu'au {jour(t)}" if (t := a.termes[m.code]) else ""
                lignes += f"<li><b>{e(f.nom)}</b> : {e(self.g.nom_membre(a, m.personne))}<br><small>depuis le {jour(m.debut)}{fin}</small></li>"
            if not siens:
                lignes += f'<li><b>{e(f.nom)}</b> <span class="statut">à pourvoir</span></li>'
        return f'<h2>Bureau</h2><ul class="liste">{lignes}</ul>'

    def _assemblees(self, a: Association, aujourdhui: date) -> str:
        lignes = ""
        for r in sorted(a.reunions.values(), key=lambda r: r.seance, reverse=True):
            etat = "procès-verbal enregistré" if r.pv else "à venir" if r.seance > aujourdhui else "procès-verbal attendu"
            lignes += f'<li><a href="/association/assemblees/{r.code}">Assemblée générale du {jour(r.seance)}</a> <span class="statut">{etat}</span></li>'
        return f'<h2>Assemblées générales</h2><ul class="liste">{lignes}</ul>' if lignes else ""

    # --- Forms

    def acte(self, compte: str, jeton: str, code: str, saisie=None, lignes=None, sur: str = "", message=None) -> str:
        """The form of one act. `sur` is what it is about, when one comes from a link beside it."""
        x, geste = self.g.atelier(compte), ACTES[code]
        champs = geste.champs(x)
        saisie = saisie if saisie is not None else geste.depart(x)
        if sur:
            saisie |= {c.code: y for c in champs for y in c.choix if y.partition(" ")[0] == sur}
        corps = f"<h1>{e(geste.titre)}</h1>" + (f"<p>{e(geste.aide)}</p>" if geste.aide else "")
        contenu = champs_html(champs, saisie, lignes) + "<p>"
        corps += self.formulaire(
            f"/association/{code}", jeton, contenu, "Convoquer" if code == "assemblee" else "Enregistrer", True
        )
        return self.cadre(geste.titre, corps + RETOUR, compte, message, "/association")

    # --- Members

    def membres_association(self, compte: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a, relies = g.association(compte), set(g.etat.relies.values())
        noms = {m: g.nom_membre(a, m) for m in a.membres(aujourdhui)}
        lignes = ""
        for m, nom in sorted(noms.items(), key=lambda x: x[1].casefold()):
            motif = a.empechement(m, aujourdhui)
            du = sum(x.reste(aujourdhui) for x in a.appels.values() if x.membre == m)
            lignes += (
                f'<tr><th scope="row"><a href="/association/membres/{m}">{e(nom)}</a></th><td>{a.comptes.regles.ecrire_montant(du) if du else "à jour"}</td>'
                f"<td>{e(motif or 'oui')}</td><td>{'oui' if m in relies else 'non'}</td></tr>"
            )
        votants = len(a.electeurs(aujourdhui))
        corps = (
            f"<h1>Membres</h1><p>{e(pluriel(len(noms), 'membre')[0])}, dont {votants} {'peuvent' if votants > 1 else 'peut'} voter aujourd'hui.</p>"
            '<div class="defile" tabindex="0" role="region" aria-label="Membres"><table class="mots"><tr><th scope="col">Nom</th><th scope="col">Reste à payer</th>'
            f'<th scope="col">Peut voter</th><th scope="col">Compte relié</th></tr>{lignes}</table></div>'
        )
        return self.cadre("Membres de l'association", corps + RETOUR, compte, ici="/association")

    def membre_association(self, compte: str, membre: str) -> str:
        g, aujourdhui = self.g, self.g.m.aujourdhui()
        a = g.fiche_membre(compte, membre)
        dit, actes = a.comptes.regles.ecrire_montant, g.actes_possibles(compte)
        corps = f"<h1>{e(g.nom_membre(a, membre))}</h1><p>Membre depuis le {jour(a._adhesion(membre, aujourdhui).depuis)}.</p>"
        corps += valeurs_html(g.type_fiche(membre).champs, a.registres.lire(membre, aujourdhui))
        relie = next((c for c, m in g.etat.relies.items() if m == membre), None)
        corps += f"<p>{f'Compte dans l’app : {relie}' if relie else 'Aucun compte de l’app n’est relié à ce membre'}.</p>"
        lignes = ""
        for x in reversed([x for x in a.appels.values() if x.membre == membre]):
            reste = x.reste(aujourdhui)
            etat = "annulée" if x.annule else "dispensée" if x.dispense else "réglée" if not reste else f"reste {dit(reste)}"
            encaisser = (
                f' <a href="/association/encaissement?sur={x.code}">Encaisser</a>' if reste and "encaissement" in actes else ""
            )
            lignes += (
                f'<li><b>{e(a.statuts.tarifs[x.tarif].nom)}, {dit(x.montant)}</b> <span class="statut">{etat}</span>{encaisser}'
                f"<br><small>{x.code}, du {jour(x.debut)} au {jour(self._dernier(x))}</small></li>"
            )
        corps += f'<h2>Cotisations</h2><ul class="liste">{lignes}</ul>'
        versements = "".join(
            f"<li>{dit(d.montant)}, {'cotisation' if d.appel else 'don'}<br><small>le {jour(d.jour)}, {d.piece}</small></li>"
            for d in reversed(a.dons)
            if d.donateur == membre
        )
        corps += f'<h2>Versements</h2><ul class="liste">{versements}</ul>' if versements else ""
        corps += f'<p><a href="/fiches/{membre}">Corriger sa fiche</a></p>' if g.peut(compte, "tenir") else ""
        return self.cadre(
            "Membre", corps + '<p><a href="/association/membres">Tous les membres</a></p>', compte, ici="/association"
        )

    # --- General meetings

    def _detail(self, a: Association, p: dict) -> list[str]:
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
        return []

    def convocation_association(self, a: Association, r: Reunion) -> str:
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
        return self.cadre("Assemblée générale", corps + RETOUR, compte, message, "/association")

    def _a_prevenir(self, a: Association, r: Reunion) -> str:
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

    # --- Writing a meeting down

    def seance_association(self, compte: str, jeton: str, t: Tenue, etape: str, message=None) -> str:
        """Three pages: who came, what was voted, and the minutes to read before they are kept."""
        a, code = t.a, t.r.code
        titre = f"Séance du {jour(t.r.seance)}"
        if etape == "votes":
            corps, nom = self._saisir_votes(t), "Relire le procès-verbal"
        elif etape == "relire":
            pv = self.g.en_noms(a, rediger(t.lever()))
            corps = (
                md(pv)
                + '<p class="message">Une fois enregistré, il ne change plus, et ce qui est adopté s\'applique aussitôt : comptes, budget, cotisations, bureau.</p>'
            )
            nom = "Enregistrer et appliquer"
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
        return self.cadre(titre, corps + RETOUR, compte, message, "/association")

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
