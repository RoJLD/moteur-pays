"""The pages that show what the State pays a commune, and why."""

from app.dotations import Fiche
from app.html import e, euros
from app.pages_comptes import _tableau
from packs.fr.dgf import Commune

LIMITES = (
    "Communes de métropole seulement. Outre-mer, d'autres règles s'appliquent. Les habitants sont comptés comme la loi le veut : "
    "chaque résidence secondaire en ajoute un."
)


def _nommee(x: Commune) -> str:
    return f"{e(x.nom)} ({x.code[:2]})"


class PagesDotations:
    def dotations(self, compte: str, mot: str, trouvees: list[Commune], combien: int) -> str:
        corps = (
            "<h1>Dotations de l'État aux communes</h1><p>Ce que l'État verse à une commune, part par part, et pourquoi.</p>"
            '<form method="get" action="/dotations" role="search">'
            f"{self.champ('nom', 'Nom ou code Insee de la commune', mot)}<p><button>Chercher</button></p></form>"
        )
        if mot and not combien:
            corps += f'<p class="message" role="status">Aucune commune de métropole ne s\'appelle « {e(mot)} ».</p>'
        elif trouvees:
            suite = f" Voici les {len(trouvees)} premières : précisez le nom." if combien > len(trouvees) else ""
            corps += f'<h2>{combien} communes</h2><p role="status">Laquelle ?{suite}</p><ul class="liste">'
            corps += "".join(
                f'<li><a href="/dotations/{x.code}">{_nommee(x)}</a><br><small>{euros(int(x["habitants"]))[:-2]} habitants</small></li>'
                for x in trouvees
            )
            corps += "</ul>"
        return self.cadre("Dotations aux communes", f"{corps}<p><small>{LIMITES}</small></p>", compte, ici="/calculs")

    def dotation(self, compte: str, f: Fiche) -> str:
        x = f.commune
        habitants = euros(int(x["habitants"]))[:-2]
        ecart = f.par_habitant - f.par_habitant_taille
        sens = "autant" if abs(ecart) < 1 else f"{euros(round(abs(ecart)))} de {'plus' if ecart > 0 else 'moins'}"
        corps = f"<h1>{_nommee(x)}</h1><p>En {f.annee}, l'État lui a versé <b>{euros(round(f.total))}</b>"
        corps += f", soit {euros(round(f.par_habitant))} par habitant : {sens} que la moyenne des communes de sa taille.</p>" if x["habitants"] else ".</p>"  # fmt: skip
        lignes = [[nom, euros(round(verse)), euros(round(calcule))] for nom, verse, calcule, _ in f.parts]
        total = ["Total", euros(round(f.total)), euros(round(sum(c for _, _, c, _ in f.parts)))]
        corps += _tableau(["Part", "Versé", "Recalculé"], lignes, total, f"Dotations de {f.annee}")
        corps += "<p><small>« Recalculé » est ce que trouve l'app en appliquant elle-même la formule de la loi.</small></p>"
        corps += '<h2>Pourquoi</h2><ul class="liste">'
        corps += "".join(f"<li><b>{e(nom)}</b><br>{e(dit)}</li>" for nom, _, _, dit in f.parts) + "</ul>"
        signe = "gagnerait" if f.solde > 0 else "perdrait"
        effet = f"Elle {signe} {euros(round(abs(f.solde)))}" if abs(f.solde) >= 0.5 else "Pour elle, rien ne changerait"
        part = f", soit {100 * abs(f.solde) / x['recettes']:.2f}".replace(".", ",") + "\u00a0% de ses recettes" if x["recettes"] > 0 and abs(f.solde) >= 0.5 else ""  # fmt: skip
        corps += f"<h2>Et si ?</h2><p>Un essai : {e(f.essai)}.</p><p>{effet}{part}. Personne ne réagit dans cet essai : ce n'est pas une prévision.</p>"
        corps += f'<p><small>{habitants} habitants. {LIMITES}</small></p><p><small>{e(f.source)}</small></p><p><a href="/dotations">Chercher une autre commune</a></p>'
        return self.cadre(f"{x.nom} : dotations", corps, compte, ici="/calculs")
