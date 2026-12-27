"""Run the app on this machine.

python -m app                       # the group kept in donnees/groupe.db, created on the first run
python -m app chemin/groupe.db      # a group kept elsewhere
python -m app essai                 # an invented group, gone when the app stops
python -m app essai institution     # the same with nothing in it, to compose an institution and try it
python -m app --restaurer COPIE     # start again from a copy; the present file is set aside
Add --port 8001 to use another port than 8000, and --copie DOSSIER to also copy the group each day to another disk.
"""

import argparse
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from app.exemple import groupe_a_composer, groupe_invente
from app.groupe import Groupe
from app.magasin import Magasin
from app.sauvegarde import SauvegardeImpossible, Sauvegardes
from app.serveur import serveur
from modules.reglement import Irregularite


def _entretenir(groupe: Groupe) -> None:
    """Every day the app is open, and as soon as it starts."""
    fait = None
    while True:
        if groupe.etat.nom and fait != (jour := groupe.m.aujourdhui()):
            groupe.entretenir()
            fait = jour
        time.sleep(600)


def _restaurer(copies: Sauvegardes, copie: Path) -> None:
    try:
        ecarte = copies.restaurer(copie)
    except (SauvegardeImpossible, Irregularite, OSError) as e:
        raise SystemExit(str(e)) from e
    print(f"Le groupe repart de {copie}.")
    if ecarte:
        print(f"L'ancien fichier est gardé ici : {ecarte}. Supprimez-le quand il ne servira plus.")
    print("Ce qui s'est passé depuis cette copie est à refaire : vérifiez les rôles, et les clés des appareils perdus.")


def main() -> None:
    a = argparse.ArgumentParser(prog="python -m app", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("base", nargs="?", default="donnees/groupe.db")
    a.add_argument("quoi", nargs="?", choices=["institution"], help="avec essai")
    a.add_argument("--port", type=int, default=8000)
    a.add_argument("--copie", type=Path, metavar="DOSSIER")
    a.add_argument("--restaurer", type=Path, metavar="COPIE")
    options = a.parse_args()
    essai, fondation = None, None
    if options.quoi and options.base != "essai":
        a.error("« institution » suit « essai »")
    if options.base == "essai":
        groupe, essai = groupe_a_composer() if options.quoi else groupe_invente()
    else:
        chemin = Path(options.base)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        copies = Sauvegardes(chemin, chemin.parent / "sauvegardes", options.copie)
        if options.restaurer:
            return _restaurer(copies, options.restaurer)
        try:
            magasin = Magasin(chemin)
            magasin.reserver()
            groupe = Groupe(magasin)
            erreur = next((f"{chemin} a été modifié hors de l'app. {x}" for x in groupe.controler()), None)
        except sqlite3.Error as e:
            if "locked" in str(e):
                raise SystemExit("Ce groupe est déjà ouvert dans une autre fenêtre") from e
            raise SystemExit(f"{chemin} est abîmé : {e}. {copies.reprise()}") from e
        if erreur or copies.manque(magasin):
            debut = erreur or f"Il manque dans {chemin} des événements que la dernière sauvegarde contient."
            raise SystemExit(f"{debut} {copies.reprise()}")
        groupe.copies = copies
        fondation = None if groupe.etat.nom else secrets.token_urlsafe(16)
    try:
        s = serveur(groupe, options.port, fondation, essai)
    except OSError as e:
        raise SystemExit(f"Le port {options.port} est déjà pris. Essayez --port {options.port + 1}") from e
    print(f"Ouvrez http://localhost:{options.port}/{f'fonder#{fondation}' if fondation else ''}")
    print("Ctrl+C pour arrêter.", flush=True)
    threading.Thread(target=_entretenir, args=(groupe,), daemon=True).start()
    threading.Thread(target=s.RequestHandlerClass.app.simulateur, daemon=True).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        s.server_close()


if __name__ == "__main__":
    main()
