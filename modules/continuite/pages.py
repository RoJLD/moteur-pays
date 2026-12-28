"""The page of the box: what to do first, whom to call, then one part for each service with the lists and forms it needs on paper.

One file, without script, image or link to anything else. It prints one part to a page.
"""

from collections.abc import Iterable, Mapping
from datetime import date
from html import escape as e

from modules.commune.commune import Commune
from modules.commune.services import en_mots
from modules.comptabilite.regles import DEPENSE
from modules.continuite.regles import ReglesContinuite, ServiceAMaintenir
from modules.registres.champs import DATE

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:auto;padding:1rem;color:#111;background:#fff}
h1{font-size:1.7rem}h2{margin-top:2.5rem;border-bottom:2px solid #111}h3{margin-top:1.5rem}
table{border-collapse:collapse;width:100%;margin:.5rem 0}th,td{border:1px solid #555;padding:.35rem .5rem;text-align:left;vertical-align:top}
.garde{border:3px solid #a40000;padding:.5rem 1rem}.vide{height:1.8rem;min-width:7rem}.case{width:3rem}
@media print{h2{break-before:page;margin-top:0}tr{break-inside:avoid}body{font-size:12px;max-width:none;padding:0}}
"""


def _jour(j: date | None) -> str:
    return f"{j:%d/%m/%Y}" if j else ""


def _table(titres: Iterable[str], lignes: Iterable[Iterable[str]], vide: str = "Rien à ce jour.") -> str:
    lignes = [list(x) for x in lignes]
    if not lignes:
        return f"<p>{e(vide)}</p>"
    corps = "".join("<tr>" + "".join(f"<td>{e(str(x))}</td>" for x in ligne) + "</tr>" for ligne in lignes)
    return f"<table><thead><tr>{''.join(f'<th scope=col>{e(t)}</th>' for t in titres)}</tr></thead><tbody>{corps}</tbody></table>"


def _duree(heures: int) -> str:
    return f"{heures // 24} jours" if heures > 72 and heures % 24 == 0 else f"{heures} heure{'s' if heures > 1 else ''}"


class _Page:
    def __init__(self, c: Commune, r: ReglesContinuite, jour: date, noms: Mapping[str, str]):
        self.c, self.r, self.jour, self.noms = c, r, jour, noms

    def nom(self, code: str) -> str:
        """The code stays beside the name: it is what a slip needs."""
        nom = self.noms.get(code) or self.c.nom(code)
        return code if nom == code else f"{nom} ({code})"

    def argent(self, unites: int) -> str:
        return self.c.comptes.regles.ecrire_montant(unites)

    def service(self, s: ServiceAMaintenir) -> str:
        feuilles = "".join(getattr(self, f"_{f}")() for f in s.feuilles)
        genres = f"<p>À noter ensuite dans le cahier : {e(', '.join(s.genres))}.</p>" if s.genres else ""
        return f"<h2>{e(s.nom)}</h2><p>Peut s'arrêter {_duree(s.heures)} au plus.</p><p><strong>{e(s.papier)}.</strong></p>{feuilles}{genres}"

    # --- One method for each sheet of `regles.FEUILLES`

    def _taches(self) -> str:
        taches = [(_jour(limite), quoi) for limite, quoi in self.c.a_faire(self.jour)]
        return "<h3>Ce qui était en attente</h3>" + _table(("Avant le", "Quoi"), taches)

    def _numeros(self) -> str:
        c, an = self.c, self.jour.year
        suite = [(r.nom, c.etat_civil.prochain(k, an)) for k, r in c.etat_civil.regles.registres.items()]
        for code, lettres in c.actes.regles.types.items():
            rang = 1 + sum(a["type"] == code and a["decide_le"][:4] == str(an) for a in c.actes.actes().values())
            suite.append((f"Acte de la mairie, {code}", f"{lettres}-{an}-{rang:03}"))
        note = f"<p>D'après la copie du {_jour(self.jour)}. En {an + 1}, chaque suite repart de 1.</p>"
        return "<h3>Prochains numéros</h3>" + note + _table(("Registre", "Prochain numéro"), suite)

    def _formulaires(self) -> str:
        blocs = []
        for r in self.c.etat_civil.regles.registres.values():
            lignes = "".join(
                f"<tr><th scope=row>{e(x.nom)}{'' if x.obligatoire else ' (facultatif)'}</th><td>{self._aide(x)}</td>"
                "<td class=vide></td></tr>"
                for x in r.champs
            )
            delai = f"<p>Déclaration : {r.delai.jours} jours au plus.</p>" if r.delai and r.delai.jours else ""
            entete = "<tr><th scope=row>Numéro, jour et officier</th><td></td><td class=vide></td></tr>"
            blocs.append(f"<h3>Brouillon : {e(r.nom)}</h3>{delai}<table><tbody>{entete}{lignes}</tbody></table>")
        return "<p>Ces brouillons ne remplacent pas l'acte : ils servent à la saisie, après la reprise.</p>" + "".join(blocs)

    @staticmethod
    def _aide(x) -> str:
        return e("jour/mois/année" if x.type == DATE else " ou ".join(x.choix) if x.choix else x.attendu or "")

    def _inscrits(self) -> str:
        c, blocs = self.c, []
        for code, s in c.regles.regles_services.services.items():
            if s.reservable:
                prises = sorted((le, f) for (k, le), f in c.services.reservations.items() if k == code and le >= self.jour)
                blocs.append(
                    f"<h3>{e(s.nom)} : réservations</h3>"
                    + _table(("Jour", "Famille"), [(_jour(j), self.nom(f)) for j, f in prises])
                )
                continue
            inscrits = sorted(
                (self.nom(p), self.nom(f)) for f, x in c.services.familles.items() for p in x.inscrits.get(code, ())
            )
            lignes = "".join(f"<tr><td>{e(p)}</td><td>{e(f)}</td>{'<td class=case></td>' * 5}</tr>" for p, f in inscrits)
            jours = "".join("<th scope=col>…/…</th>" for _ in range(5))
            tranches = next(t for depuis, t in reversed(c.services.tarifs[code]) if depuis <= self.jour)
            prix = ", ".join(f"{k} : {v}" for k, v in en_mots(c.comptes.regles, s, tranches).items())
            liste = f"<table><thead><tr><th scope=col>Personne</th><th scope=col>Famille</th>{jours}</tr></thead><tbody>{lignes}</tbody></table>"
            blocs.append(f"<h3>{e(s.nom)} : inscrits</h3><p>{e(prix)}.</p>{liste if inscrits else '<p>Personne.</p>'}")
        return "".join(blocs)

    def _elus(self) -> str:
        c, lignes = self.c, []
        for m in c.etat.mandats:
            if m.actif(self.jour) and (f := c.regles.fonctions.get(m.role)):
                lignes.append((self.nom(m.personne), f.nom))
        pouvoirs = [
            (c.regles.delegations[k].nom, "sans plafond" if p is None else f"jusqu'à {self.argent(p)}")
            for k, p in c.etat.delegations.items()
        ]
        return (
            "<h3>Qui fait quoi</h3>" + _table(("Personne", "Fonction"), lignes)
            + "<h3>Ce que le maire décide seul, par délégation</h3>" + _table(("Pouvoir", "Limite"), pouvoirs, "Aucune délégation.")
        )  # fmt: skip

    def _paie(self) -> str:
        lignes = []
        for c in self.c.personnel.presents(self.jour):
            faits = self.c.personnel.dossiers[c.code].bulletins
            dernier = faits[max(faits)] if faits else None
            net = self.argent(dernier["net"]) if dernier else "jamais payé : à calculer"
            lignes.append((self.nom(c.personne), c.code, c.emploi, f"{max(faits):%m/%Y}" if faits else "", net, ""))
        titres = ("Agent", "Contrat", "Emploi", "Dernier mois payé", "Dernier net", "Versé")
        return "<h3>Dernier net connu de chaque agent</h3>" + _table(titres, lignes)

    def _factures(self) -> str:
        dues = sorted((f for f in self.c.comptes.factures.values() if f.reste), key=lambda f: f.echeance or date.max)
        lignes = [
            (
                _jour(f.echeance),
                "à payer" if f.sens == DEPENSE else "à recevoir",
                f.numero,
                self.nom(f.tiers),
                f.libelle,
                self.argent(f.reste),
            )
            for f in dues
        ]
        return "<h3>Factures en cours</h3>" + _table(("Échéance", "Sens", "Numéro", "Tiers", "Objet", "Reste"), lignes)

    def _credits(self) -> str:
        c = self.c.comptes
        annee = next((a for a, x in c.exercices.items() if x.debut <= self.jour <= x.fin), None)
        if annee is None or not c.exercices[annee].vote:
            return "<h3>Crédits</h3><p>Aucun budget voté pour ce jour.</p>"
        chapitres = sorted({p[1] for p in c.exercices[annee].credits if p[0] == DEPENSE})
        lignes = [
            (k, c.regles.chapitres[k].nom, self.argent(c.disponible(annee, k)))
            for k in chapitres
            if c.regles.chapitres[k].execute
        ]
        return f"<h3>Crédits encore disponibles en {annee}</h3>" + _table(("Chapitre", "Nom", "Disponible"), lignes)


def page(c: Commune, r: ReglesContinuite, jour: date, nom: str, noms: Mapping[str, str], contacts: Mapping[str, str]) -> str:
    p = _Page(c, r, jour, noms)
    gestes = [(str(n), g.nom, f"{_duree(g.heures)} au plus" if g.heures else "", r.appuis[g.appui].nom if g.appui else "", "")
              for n, g in enumerate(r.gestes, 1)]  # fmt: skip
    appels = [(a.nom, contacts.get(k) or a.telephone or "à écrire ici :") for k, a in r.appuis.items()]
    services = [(s.nom, _duree(s.heures)) for s in sorted(r.services, key=lambda s: s.heures)]
    return "".join(
        [
            (f"<!doctype html><html lang=fr><head><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>Boîtier de continuité, {e(nom)}</title><style>{STYLE}</style></head><body><main>"),
            f"<h1>{e(nom)} : continuer sans l'informatique</h1><p>Situation au {_jour(jour)}.</p>",
            ("<div class=garde><p><strong>Données personnelles : à garder sous clé, à détruire quand le boîtier suivant est fait.</strong></p>"
            "<p>Ne brancher ce disque sur aucune machine touchée par l'attaque.</p></div>"),
            "<h2>D'abord</h2>",
            _table(("", "Quoi", "Délai", "Qui appeler", "Fait à"), gestes),
            "<p>Les heures comptent à partir du moment où l'attaque est constatée. L'écrire ici : ................................</p>",
            "<h3>Qui appeler</h3>",
            _table(("Qui", "Comment"), appels),
            "<h3>Ce qui doit repartir, dans l'ordre</h3>",
            _table(("Service", "Peut s'arrêter"), services),
            ("<h3>Règle commune</h3><p>Une fiche papier par acte, numérotée de 1 en 1, avec le jour et la personne. "
            "Garder le code écrit entre parenthèses. Une fiche gâchée garde son numéro et porte « annulée ».</p>"),
            *(p.service(s) for s in sorted(r.services, key=lambda s: s.heures)),
            ("<h2>Revenir à la normale</h2><ol><li>Attendre une machine saine, réinstallée, avec Python 3.11 ou plus.</li>"
            "<li>Copier ce dossier dessus, garder le disque débranché.</li>"
            "<li>Dans le dossier « programme » de la copie : <code>python lancer.py continuite controler ..</code>, suivi de l'empreinte "
            "notée sur papier.</li>"
            f"<li>Retrouver ce qui a été saisi après le {_jour(jour)} et avant l'attaque : ce dossier ne le connaît pas.</li>"
            "<li>Recopier les fiches dans cahier.toml, puis <code>python lancer.py continuite reprendre .. ../cahier.toml "
            "../../commune-reprise JOUR AUTEUR</code>.</li>"
            "<li>Corriger les fiches refusées et recommencer : rien n'entre tant qu'il en reste une.</li></ol>"),
            "</main></body></html>\n",
        ]
    )  # fmt: skip
