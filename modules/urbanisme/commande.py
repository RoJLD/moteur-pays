"""`python lancer.py urbanisme project.toml`: does a project respect the plan, what must be asked, and what tax follows.

python lancer.py urbanisme tests/urbanisme/maison.toml
python lancer.py urbanisme tests/urbanisme/maison.toml detail   # every step, down to the article

The project file names a plan, a cadastre and a country's rules, then describes the project: see the example above.
"""

import tomllib
from datetime import date
from pathlib import Path

from modules.reglement import Irregularite
from modules.regles.commande import montant
from modules.urbanisme.autorisation import Droit, Formalite, Taxe, formalite, lire_droit, taxe
from modules.urbanisme.cadastre import lire_cadastre
from modules.urbanisme.plan import Avis, Projet, examiner, lire_plan, lire_projet, nombre

CONCLUSIONS = {
    True: "Le projet respecte le plan",
    False: "Le projet ne respecte pas le plan",
    None: "Aucune règle enfreinte, mais des points restent à vérifier",
}


def etudier(chemin: Path) -> tuple[Droit, Projet, Avis, Formalite, Taxe | None]:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    champs = {"plan", "cadastre", "droit", "jour", "projet"}
    if not champs <= set(fiche) <= champs | {"taxe"} or type(fiche["jour"]) is not date:
        raise ValueError(f"{chemin.name}: needs {', '.join(sorted(champs))}, and may hold `taxe`")
    ici, jour = chemin.parent, fiche["jour"]
    droit, projet = lire_droit(ici / fiche["droit"]), lire_projet(fiche["projet"], chemin.name)
    avis = examiner(lire_plan(ici / fiche["plan"]), lire_cadastre(ici / fiche["cadastre"]), projet, jour)
    f = formalite(droit, projet, avis)
    return droit, projet, avis, f, taxe(droit, fiche["taxe"], jour) if f.niveau and "taxe" in fiche else None


def presenter(droit: Droit, projet: Projet, avis: Avis, f: Formalite, t: Taxe | None, detail: bool = False) -> str:
    lignes = [f"{projet.nom}, sur {', '.join(projet.parcelles)} ({nombre(avis.terrain)} m²), au {avis.jour:%d/%m/%Y}", ""]
    lignes += [f"  {c.verdict:<10}  {c.regle} : {c.detail}   [{c.source}]" for c in avis.constats]
    lignes += ["", CONCLUSIONS[avis.conforme], ""]
    if f.demarche:
        lignes.append(
            f"À demander : {f.demarche.nom.lower()}, réponse en {f.demarche.delai.mois} mois une fois le dossier complet"
        )
        if f.architecte:
            lignes.append("Un architecte est obligatoire")
    else:
        lignes.append("Aucune autorisation à demander ; le plan s'applique quand même")
    if t:
        lignes.append(f"Taxe si le projet est autorisé ce jour : {montant(t.total)} €, en {t.versements} versement(s)")
        lignes += [f"  {qui} : {montant(x)} €" for qui, x in t.parts.items() if x]
    if detail:
        lignes += ["", "Calcul :", *(f"  {x}" for x in (*f.pourquoi, *(t.pourquoi if t else ())))]
    lignes += ["", "Ce calcul ne couvre pas :", *(f"  {x}" for x in droit.a_verifier)]
    return "\n".join([*lignes, "", "Aide à comprendre, pas une décision ni un certificat d'urbanisme"])


def lancer_urbanisme(options: list[str]) -> int:
    detail, options = "detail" in options, [o for o in options if o != "detail"]
    if len(options) != 1:
        print(__doc__)
        return 0 if not options else 2
    try:
        etude = etudier(Path(options[0]))
    except Irregularite as e:
        print(e)
        return 1
    print(presenter(*etude, detail=detail))
    return 0
