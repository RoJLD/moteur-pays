"""An invented association: a member moves, a mistake is corrected, the member leaves and is erased when the time comes.

python -m modules.registres.exemple
"""

from datetime import date

from modules.dette_publique.scenarios import RACINE
from modules.registres.registres import Registres
from modules.registres.regles import lire_regles_registres

SECRETARIAT = "secrétariat"


def derouler() -> tuple[Registres, dict[str, str]]:
    r = Registres(lire_regles_registres(RACINE / "regles" / "registres" / "exemple-petite-institution.toml"))
    jour = date(2027, 1, 11)
    club = r.inscrire(jour, "organisations", {"nom": "Les Amis du parc"}, SECRETARIAT)
    rue, place = (
        r.inscrire(jour, "adresses", {"voie": voie, "localite": "Exempleville", "pays": "FR"}, SECRETARIAT)
        for voie in ("3 rue des Tilleuls", "8 place du Marché")
    )
    lou = r.inscrire(jour, "personnes", {"nom": "Exemple", "prenom": "Lou"}, SECRETARIAT)
    r.lier(jour, "fait_partie", lou, club, SECRETARIAT)
    foyer = r.lier(jour, "habite", lou, rue, SECRETARIAT)
    # In May, the association learns of a move that took place in March.
    r.delier(date(2027, 5, 3), foyer, SECRETARIAT, "Déménagement", le=date(2027, 3, 1))
    r.lier(date(2027, 5, 3), "habite", lou, place, SECRETARIAT, depuis=date(2027, 3, 1))
    r.clore(date(2027, 12, 31), lou, SECRETARIAT, "Fin de l'adhésion")
    return r, {"lou": lou, "rue": rue, "place": place, "club": club}


def main() -> None:
    r, codes = derouler()
    lou, avril = codes["lou"], date(2027, 4, 1)

    def adresse(**options) -> str:
        return r.lire(r.liens(lou, avril, "habite", **options)[0].vers, avril)["voie"]

    print(f"Adresse au 1er avril 2027 : {adresse()}")
    print(f"Celle que l'on croyait connaître ce jour-là : {adresse(su_le=avril)}")
    for jour in (date(2028, 1, 1), date(2030, 12, 31)):
        print(f"À effacer au {jour:%d/%m/%Y} : {'la fiche de Lou' if r.a_effacer(jour) else 'rien'}")
    r.effacer(date(2030, 12, 31), lou, SECRETARIAT)
    print(
        f"Fiche de Lou : {r.etat(lou, date(2031, 1, 1))}. Journal : {len(r.journal)} écritures, {len(r.contenus)} encore lisibles"
    )
    print(f"Contrôle du journal : {'; '.join(r.verifier()) or 'rien à signaler'}")


if __name__ == "__main__":
    main()
