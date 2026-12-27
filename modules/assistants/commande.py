"""`python lancer.py assistant`: ask an AI about the public data and the engine, or have it draft a text.

python lancer.py assistant chercher pension de réversion         # search the public data, without any AI
python lancer.py assistant "Que rapporte un point de TVA ?"      # with Claude: an account is needed, and each question is billed
python lancer.py assistant local=qwen3:4b "Que rapporte un point de TVA ?"   # with a model of your own machine, through Ollama
python lancer.py assistant local=qwen3:4b rediger "Rendre les transports gratuits le dimanche"
"""

from modules.assistants.acces import lire_regles_assistants
from modules.assistants.assistant import Assistant, Ecrit
from modules.assistants.modeles import choisir
from modules.assistants.public import chercher
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

REGLES = RACINE / "regles" / "assistants" / "exemple-institution.toml"


def afficher_preuves(x: Ecrit) -> None:
    if x.citations:
        print("\nSources")
    for c in x.citations:
        print(f"  {c.source} : « {' '.join(c.extrait.split())} »" + ("" if c.retrouvee else "  [INTROUVABLE dans cette source]"))
    if x.chiffres_a_verifier:
        print(f"\nChiffres absents de ce que l'IA a lu, à vérifier : {', '.join(x.chiffres_a_verifier)}")
    print(f"\n{x.mention}. {x.jetons.lus} jetons lus, {x.jetons.ecrits} écrits.")


def lancer_assistant(options: list[str]) -> int:
    local = next((o.removeprefix("local=") for o in options if o.startswith("local=")), None)
    options = [o for o in options if not o.startswith("local=")]
    rediger = options[:1] == ["rediger"]
    demande = " ".join(options[1:] if options[:1] in (["rediger"], ["chercher"]) else options)
    if not demande:
        print(__doc__)
        return 2
    if options[0] == "chercher":
        for x in chercher(demande):
            print(f"{x.source}, ligne {x.ligne}\n" + "\n".join(f"    {y}" for y in x.extrait.split("\n")) + "\n")
        return 0
    try:
        regles = lire_regles_assistants(REGLES)
        assistant = Assistant(regles, choisir(regles, local))
        if rediger:
            r = assistant.rediger(demande)
            print(f"{r.texte.en_markdown()}\nExposé des motifs\n{r.expose}")
        else:
            r = assistant.repondre(demande)
            print(r.texte)
    except Irregularite as e:
        print(e)
        return 1
    afficher_preuves(r)
    return 0
