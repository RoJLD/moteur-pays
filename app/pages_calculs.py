"""The pages of the calculations. They say each time where the rule was read, what is left out, and that nothing is kept."""

from app.calculs import CALCULS, THEMES, Resultat
from app.html import e
from app.pages_comptes import _tableau
from app.saisie import champs_html

AVERTIR_CALCULS = (
    "Règles françaises, lues en décembre 2026. Aucun professionnel ne les a relues. Un calcul n'est pas une décision."
)


class PagesCalculs:
    def calculs(self, compte: str) -> str:
        corps = f'<h1>Calculs</h1><p class="message">{AVERTIR_CALCULS}</p><p>Rien de ce que vous tapez dans ces pages n\'est gardé.</p>'
        for theme in THEMES:
            lignes = "".join(
                f'<li><a href="/calculs/{k}">{e(c.titre)}</a><br><small>{e(c.aide)}</small></li>'
                for k, c in CALCULS.items()
                if c.theme == theme
            )
            corps += f'<h2>{e(theme)}</h2><ul class="liste">{lignes}</ul>'
        corps += '<h2>Collectivités</h2><ul class="liste"><li><a href="/dotations">Dotations de l\'État aux communes</a><br><small>Ce que l\'État verse à une commune de France, part par part, et pourquoi.</small></li></ul>'
        return self.cadre("Calculs", corps, compte, ici="/calculs")

    def calcul(self, compte: str, jeton: str, code: str, saisie=None, lignes=None, resultat: Resultat | None = None, message=None) -> str:  # fmt: skip
        c = CALCULS[code]
        corps = f'<h1>{e(c.titre)}</h1><p>{e(c.aide)}</p><p class="message">{AVERTIR_CALCULS}</p>'
        if resultat:
            corps += f'<div class="lavis" role="status" id="resultat"><h2>Résultat</h2>{self._resultat_calcul(resultat)}</div>'
        corps += self.formulaire(f"/calculs/{code}#resultat", jeton, champs_html(c.champs(), saisie, lignes) + "<p>", "Calculer", True)  # fmt: skip
        corps += "<p>Rien n'est gardé ni envoyé.</p>"
        corps += "".join(f"<p>{e(x)}</p>" for x in c.limites)
        corps += f'<p><small>{e(c.source().rstrip("."))}.</small></p><p><a href="/calculs">Calculs</a></p>'
        return self.cadre(c.titre, corps, compte, message, "/calculs")

    @staticmethod
    def _resultat_calcul(r: Resultat) -> str:
        corps = "".join(f"<p>{e(x)}</p>" for x in r.phrases)
        etapes = "".join(f"<li><b>{e(quoi)}</b><br>{e(dit)}{f'<br><small>{e(petit)}</small>' if petit else ''}</li>" for quoi, dit, petit in r.etapes)  # fmt: skip
        corps += f'<ul class="liste">{etapes}</ul>' if etapes else ""
        for titre, entetes, lignes in r.tableaux:
            corps += f"<h3>{e(titre)}</h3>{_tableau(entetes, lignes, nom=titre)}"
        points = "".join(f"<li>{e(x)}</li>" for x in r.a_savoir)
        return corps + (f"<h3>À savoir, et à vérifier ailleurs</h3><ul>{points}</ul>" if points else "")
