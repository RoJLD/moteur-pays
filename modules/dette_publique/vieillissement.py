"""What ageing does to the debt once no target deficit is written any more, read in modules/generations.

The baseline keeps the primary balance of the last targeted year. Ageing is shown beside it and never inside: the targets already
hold what ageing costs until then, and the published figures the baseline is checked against leave it out afterwards.
"""

from modules.dette_publique.dynamique import Annee, Reglages, projeter
from modules.dette_publique.parametres import ORIGINE, Parametres
from modules.dette_publique.scenarios import RACINE, base


def ajouts(nom_pack: str, annees: tuple[int, ...], depuis: int) -> tuple[float, ...]:
    """Change of the primary balance since `depuis`, share of GDP: negative when ageing costs more than it brings."""
    from modules.generations.modele import lire_choix  # generations starts from this engine's own baseline
    from modules.generations.modele import projeter as par_age

    p = par_age(nom_pack, lire_choix())
    return tuple((p[a].solde_primaire - p[depuis].solde_primaire) / 100 if a > depuis else 0.0 for a in annees)


def avec_vieillissement(nom_pack: str, fin: int | None = None, p: Parametres = ORIGINE) -> list[Annee] | None:
    """The baseline with the cost of ageing added. None for a country without accounts by age."""
    if not (RACINE / "packs" / nom_pack / "generations").is_dir():
        return None
    depart, t = base(nom_pack, fin, p)
    depuis = max((a for a, vise in zip(t.annees, t.deficit_vise, strict=True) if vise is not None), default=t.annees[0])
    return projeter(depart, t, Reglages(solde_an=ajouts(nom_pack, t.annees, depuis)))
