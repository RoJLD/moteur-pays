"""What the app keeps about people, said in plain words, and how accessible its pages are."""

from app.html import duree, e, jour
from modules.droits.mandats import ORGANISER
from modules.vie_privee.regles import en_mots


class PagesDonnees:
    def _registre(self) -> list[tuple[str, str, str, str]]:
        """What is kept, why, how long, who sees it. A line here for each table and each kind of event of the app."""
        r = self.g.etat.vie_privee
        jusque = "Jusqu'à la fermeture du compte"
        return [
            ("Votre nom et la partie publique de vos clés d'accès", "Vous reconnaître", jusque, "Le nom : les membres. Les clés : personne"),
            ("Vos entrées dans l'app, et qui a touché à votre compte", "Repérer un accès anormal",
             f"{en_mots(r.journal_acces)}, ou jusqu'à la fermeture du compte" if r else jusque, "Vous et les personnes qui organisent"),
            ("Votre courrier avec le groupe", "Vous répondre en privé",
             f"{en_mots(r.courrier)} après la fin de l'échange, ou jusqu'à la fermeture du compte" if r else jusque,
             "Vous et les personnes qui tiennent le courrier"),
            ("Vos demandes au groupe : réponses, fichiers, décision, versements, compte rendu", "Les instruire, et prouver la réponse",
             f"{en_mots(r.demandes)} après la réponse et le dernier versement, même si vous fermez votre compte" if r and r.demandes else "Toujours : ce groupe n'a pas fixé de durée",
             "Vous et les personnes qui instruisent"),
            ("Votre fiche dans les registres, si le groupe en tient une", "Tenir les registres du groupe",
             "Selon le registre. La personne peut en demander l'effacement avant", "Les personnes qui tiennent les registres"),
            ("Les comptes du groupe, où une facture peut citer un nom ou un code", "Suivre l'argent, et en rendre compte",
             "Toujours : un livre de comptes ne s'efface pas", "Les montants : les membres. Le détail : les personnes qui tiennent les comptes"),
            ("Votre compte fiscal, si le groupe collecte un impôt : déclarations, rectifications, sommes demandées, paiements, réclamations", "Établir l'impôt, et permettre de le contester",
             "Toujours", "Vous, et les personnes chargées des impôts, sauf pour leur propre compte"),
            ("Si le groupe tient une mairie : actes d'état civil, inscriptions et présences de votre famille, courriers, contrats, naissance des élus", "Faire marcher la mairie",
             "Les familles, courriers et contrats, jusqu'à la fin de leur délai, puis une personne efface. Les actes d'état civil et les décisions restent", "Les personnes à qui la mairie a confié ce service. Les actes publiés, tout le groupe"),
            ("Si la mairie tient l'urbanisme ou des services à abonnés : vos demandes de permis, vos relevés, factures et paiements", "Répondre à vos demandes, et facturer ce que vous consommez",
             "Le temps que la mairie fixe avec les archives, puis une personne efface. Une facture se garde tant qu'elle n'est pas soldée", "Vous, et les personnes à qui la mairie a confié ce service. Une autorisation accordée se voit sans votre nom"),
            ("Votre contrat de travail avec le groupe, si vous en avez un : salaire, situation utile à la paie, congés, absences, bulletins", "Vous employer et vous payer",
             "Le temps prévu par les règles de la paie après la fin du contrat, puis une personne efface", "Vous, et les personnes qui recrutent, ordonnent ou paient"),
            ("Les achats du groupe : noms des entreprises, leurs offres, et qui a noté, choisi ou s'est retiré", "Acheter dans les règles, et le prouver",
             "Toujours", "L'entreprise choisie et le montant : les membres. Le reste : les personnes qui tiennent les comptes"),
            ("Votre adhésion, si le groupe est une association ou une autre institution : fiche, cotisations, dons, parts, achats, fonctions, présences et votes en assemblée", "Tenir la liste des membres, et prouver les décisions",
             "Votre fiche : selon le registre, après votre départ. Le reste : toujours, sous un code qui ne mène plus à personne une fois la fiche effacée",
             "Vous et le bureau de l'association. Les votes publics et les présences en assemblée : ses membres"),
            ("Jusqu'où vous avez lu votre boîte", "Vous montrer ce qui est nouveau", jusque, "Personne d'autre"),
            ("Vos propositions, amendements, arguments, votes publics, présences, signatures d'actes et rôles", "Décider, et prouver comment on a décidé",
             "Toujours. Votre nom disparaît à la fermeture du compte, pas ce que vous avez écrit", "Les membres. Les actes publiés : tout le monde"),
            ("Votre signature d'une pétition", "Compter les signatures", "Toujours, sans votre nom après la fermeture du compte", "Vous. Les autres ne voient que le nombre"),
            ("Le fait d'avoir voté à bulletin secret ou répondu à une consultation", "Empêcher de voter deux fois", "Jusqu'au dépouillement",
             "Pendant une séance, la liste de ceux qui ont voté. Le contenu n'est relié à personne"),
            ("Les documents versés, qui peuvent parler de vous", "Garder les papiers du groupe", "Selon le genre du document", "Les membres, ou les seules personnes qui tiennent les archives"),
            ("Si le groupe relie les demandes aux registres : qui a lu votre fiche, quoi et pourquoi, mais jamais les valeurs lues", "Vous montrer chaque lecture, et pouvoir l'examiner",
             duree(self.g.etat.echanges.conservation) if self.g.etat.echanges else "Selon les règles choisies", "Vous, et les personnes qui tiennent les registres ou organisent"),
            ("Ce que vous demandez à une IA, et ce qu'elle répond, si le groupe en utilise une", "Vous répondre",
             "Jusqu'à l'arrêt de l'app, ou jusqu'à ce que vous l'effaciez. Rien n'en est écrit sur le disque, sauf votre IA habituelle, gardée jusqu'à votre départ", "Personne d'autre que vous. Si une IA lit une demande que vous avez faite au groupe, cela se voit dans vos accès"),
        ]  # fmt: skip

    def _ce_qui_sort(self) -> str:
        if (ia := self.g.etat.ia) and ia.claude:
            return ("Tout reste sur l'ordinateur où l'app tourne, sauf ce que vous écrivez vous-même à Claude : votre question et les données publiques "
                    "qu'il lit partent chez Anthropic, sur internet. L'app ne lui donne ni les débats, ni les demandes, ni aucune fiche. Aucune page ne mesure ce que vous faites. ")  # fmt: skip
        return "Tout reste sur l'ordinateur où l'app tourne. Rien n'est envoyé ailleurs, et aucune page ne mesure ce que vous faites. "

    def vie_privee(self, compte: str | None) -> str:
        etat = self.g.etat
        r = etat.vie_privee
        lignes = "".join(
            f'<tr><th scope="row">{e(a)}</th><td>{e(b)}</td><td>{e(c)}</td><td>{e(d)}</td></tr>'
            for a, b, c, d in self._registre()
        )
        gardees = self.g.copies_gardees()
        corps = (
            f"<h1>Vie privée</h1><p>Le responsable de ces données est le groupe « {e(etat.nom)} ». {e(r.base) + '.' if r and r.base else ''}</p>"
            f"<p>{self._ce_qui_sort()}"
            "Le seul cookie sert à rester entré, douze heures au plus.</p>"
            '<h2>Ce qui est gardé</h2><div class="defile" tabindex="0" role="region" aria-label="Ce qui est gardé"><table class="mots">'
            '<tr><th scope="col">Quoi</th><th scope="col">Pourquoi</th><th scope="col">Combien de temps</th><th scope="col">Qui le voit</th></tr>'
            f"{lignes}</table></div>"
            "<p>Vos textes et vos votes publics peuvent révéler vos opinions. N'écrivez pas dans un débat ce que vous voudriez pouvoir effacer.</p>"
            f"<h2>Les sauvegardes</h2><p>Une copie du groupe est faite chaque jour où l'app est ouverte, et les {gardees} dernières sont gardées. "
            "Un compte fermé ou une fiche effacée y reste donc jusqu'à ce qu'elles soient remplacées, et est effacé à nouveau si le groupe repart de l'une d'elles.</p>"
            "<p>La personne qui tient l'ordinateur peut lire le fichier du groupe et ses copies : ils ne sont pas chiffrés.</p>"
        )
        if compte and self.g.m.personnes().get(compte):
            corps += (
                '<h2>Vos droits</h2><ul><li>Voir tout ce qui est gardé sur vous : <a href="/moi/donnees.json">télécharger mes données</a>.</li>'
                '<li>Corriger votre nom, retirer une clé, ou fermer votre compte : <a href="/moi">ma page</a>.</li>'
            )
            qui = [c for c in etat.mandats.titulaires(ORGANISER, self.g.m.aujourdhui()) if c in self.g.m.personnes()]
            corps += f"<li>Demander autre chose : {', '.join(qui)}.</li>"
        else:
            corps += (
                "<h2>Vos droits</h2><ul><li>Les membres voient, corrigent et effacent ce qui les concerne depuis leur page.</li>"
            )
        corps += f"<li>Vous plaindre : {e(r.autorite)}.</li>" if r and r.autorite else ""
        corps += f"</ul><p><small>Durées : {e(r.nom)}. {e(r.source)}.</small></p>" if r else "</ul>"
        return self.cadre("Vie privée", corps, compte)

    def accessibilite(self, compte: str | None) -> str:
        corps = (
            "<h1>Accessibilité</h1><p>Aucun audit complet n'a été fait. Voici ce qui a été vérifié, et ce qui ne l'a pas été.</p>"
            "<h2>Vérifié</h2><ul><li>Les pages de l'app passent un contrôle automatique (axe-core, règles WCAG 2.1 A et AA) sans erreur, en clair et en sombre. "
            "Un tel contrôle ne trouve qu'une partie des problèmes.</li>"
            "<li>Tout se fait au clavier, avec un repère visible sur l'élément choisi et un lien pour aller droit au contenu.</li>"
            "<li>Les pages tiennent sur un téléphone, sans défiler de côté, sauf les tableaux larges.</li></ul>"
            "<h2>Pas vérifié</h2><ul><li>L'usage avec un lecteur d'écran, par une personne qui s'en sert tous les jours.</li>"
            "<li>Le simulateur, qui montre des graphiques.</li>"
            "<li>Les fichiers que les membres versent.</li></ul>"
            "<p>Une page vous bloque ? Dites-le au groupe : "
            + (
                '<a href="/courrier/nouveau">lui écrire</a>.'
                if compte and self.g.courrier_prevu()
                else "à une personne qui l'organise."
            )
            + "</p>"
        )
        return self.cadre("Accessibilité", corps, compte)

    def sauvegardes(self) -> str:
        """For those who organise: whether the group would survive a broken machine."""
        copies = self.g.copies
        if copies is None:
            return ""
        faites = copies.liste()
        corps = "<h2>Sauvegardes</h2>"
        corps += (
            f"<p>Dernière copie : le {jour(copies.instant(faites[-1]).date())}.</p>"
            if faites
            else "<p>Aucune copie pour l'instant.</p>"
        )
        if self.g.alerte:
            corps += f'<p class="message">{e(self.g.alerte)}</p>'
        if copies.ailleurs is None:
            corps += "<p>Les copies sont sur le même disque que le groupe : s'il casse, tout est perdu. Relancez l'app avec <code>--copie DOSSIER</code> pour en garder aussi sur une clé ou un autre disque.</p>"
        return corps
