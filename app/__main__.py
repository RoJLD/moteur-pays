"""Run the app on this machine.

python -m app                       # the group kept in donnees/groupe.db, created on the first run
python -m app chemin/groupe.db      # a group kept elsewhere
python -m app essai                 # an invented group, gone when the app stops
Add --port 8001 to use another port than 8000.
"""

import argparse
import secrets
import threading
from pathlib import Path

from app.exemple import groupe_invente
from app.groupe import Groupe
from app.magasin import Magasin
from app.serveur import serveur


def main() -> None:
    a = argparse.ArgumentParser(prog="python -m app", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("base", nargs="?", default="donnees/groupe.db")
    a.add_argument("--port", type=int, default=8000)
    options = a.parse_args()
    essai, fondation = None, None
    if options.base == "essai":
        groupe, essai = groupe_invente()
    else:
        chemin = Path(options.base)
        chemin.parent.mkdir(parents=True, exist_ok=True)
        groupe = Groupe(Magasin(chemin))
        if erreurs := groupe.m.verifier():
            raise SystemExit(f"{chemin} a été modifié hors de l'app. {erreurs[0]}")
        fondation = None if groupe.etat.nom else secrets.token_urlsafe(16)
    try:
        s = serveur(groupe, options.port, fondation, essai)
    except OSError as e:
        raise SystemExit(f"Le port {options.port} est déjà pris. Essayez --port {options.port + 1}") from e
    print(f"Ouvrez http://localhost:{options.port}/{f'fonder#{fondation}' if fondation else ''}")
    print("Ctrl+C pour arrêter.", flush=True)
    threading.Thread(target=s.RequestHandlerClass.app.simulateur, daemon=True).start()
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        s.server_close()


if __name__ == "__main__":
    main()
