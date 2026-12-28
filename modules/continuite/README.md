# continuite

A town hall keeps working after a cyberattack: a box made beforehand, a log of the crisis, and a way back. No screen yet.

```
python lancer.py continuite                   # an invented municipality, attacked on 5 October 2026
python lancer.py continuite /tmp/essai        # the same, and keep its box to look at
python lancer.py continuite controler BOITIER [EMPREINTE]
python lancer.py continuite reprendre BOITIER CAHIER.toml NOUVEAU_DOSSIER AAAA-MM-JJ AUTEUR
```

| File | What it does |
|---|---|
| `boitier.py` | makes the box, checks it, starts again from it |
| `pages.py` | the page to print: first steps, whom to call, one part for each service |
| `crise.py` | the log: what was done and when, limits in hours, how long each service stopped |
| `reprise.py` | types in what was written on paper |
| `regles.py`, `regles/continuite/` | first steps, services, times: another body is another file |

## The box

`fabriquer` writes a folder to copy on a disk that is then unplugged:

- `A-LIRE.html`: opens in any browser, without network. Next numbers of the registers, children enrolled, last net pay, credits left,
  bills, blank forms.
- `donnees/`: a full copy of the municipality. `joints/`: any file given with `joindre`, such as a copy of the app.
- `programme/`: this code. A machine with Python and nothing else can read the box again.
- `cahier.toml`: the notebook to fill in.

Before it is kept, the copy is read back, and the program inside is run on it. `fabriquer` returns a fingerprint of 32 characters:
**write it on paper, away from the box**. Without it, `controler` finds damage and clumsy changes, not a box remade by an attacker.

## The way back

Slips have a number, a day and an author. `ressaisir` replays them by day on the municipality of the box, with the usual rules and
rights. A civil act whose paper number does not follow is refused, because one is missing. All slips go in, or none: correct and start
again. The same notebook does not go in twice.

During the outage each agent gets an advance. The real payslips are then made, and the difference is said: still due, or paid in excess.

## What to know before using it

- **No security specialist, archivist or public accountant has read it**, and no real town hall has tried it.
- **The box is not encrypted** and holds personal data. Keep it on an encrypted disk, in a locked drawer, and destroy the previous one.
- What was entered between the box and the attack is lost: `periode_a_refaire` says which days to look into.
- Entries typed in carry the day of the event, not the day of typing. The journal of the council says when the notebook went in.
- Times each service can stop are an example, and so is work on paper. The rules on handwritten civil acts were not found: ask the
  public prosecutor.
- Council sittings, leave, goods and notes in the margin have no slip: enter them by hand afterwards.
- `ressaisir` works on the files of `modules/commune`. A town hall kept in the app starts again from the app's own copy, and its slips
  are typed on its screens.

Sources are in `regles/continuite/fr-commune.toml`, read on 28 December 2026.
