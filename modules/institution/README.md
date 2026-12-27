# institution

What every institution with members does, and a factory: a file of rules that names its pieces is enough to make a new one.

```
python lancer.py institution          # an invented café, made only from a file
python lancer.py institution caisse   # an invented fund, where a vote counts only once it is posted
```

| File | What it does |
|---|---|
| `statuts.py`, `institution.py` | what all share: a journal, members, offices, general meetings, accounts to approve, and what waits |
| `pieces/` | how money comes in, where the result of the year goes, and when a vote takes effect |
| `fabrique.py` | puts the pieces named by a file together |
| `exemple.py` | the café and the fund |

## The pieces

| Piece | What it adds |
|---|---|
| `cotisations` | fees by period, reminders, rates voted by the meeting |
| `dons` | gifts, and receipts for donors |
| `parts` | shares, given back when someone leaves |
| `ventes` | sales, to members and to others |
| `report` | the result is carried over |
| `partage` | a surplus goes to a reserve, to interest on shares, then to members by what they bought. Needs `parts` and `ventes` |
| `formalites` | a vote becomes a numbered act, and changes nothing until it is published, sent, or whatever is asked |

An institution takes `report` or `partage`, and any of the others. `association/` and `cooperative/` are made of the same pieces; the only
code a cooperative still adds is its review.

## When a vote takes effect

Without `formalites`, a decision is carried out when the minutes are recorded. With it, there are three steps, each one dated:
`conclure` makes the acts, `accomplir` notes each formality, and `executer` carries out an act once it is in force. `a_faire` says which
one is next. The formalities themselves are in a file of `regles/actes/`, the same as for a municipality.

- Elections count at once.
- A rate voted from 1 March and published on the 15th applies from the 15th.
- If the accounts change between the vote and the effect, the act is refused: cancel it (`annuler_acte`) and vote again.
- The act carries the code of who signs, not the name, so that a member can still be erased. Write the name on the copy you post.

## A new institution

Copy `regles/institutions/exemple-fr-cafe-associatif.toml` and change it (fields in `regles/README.md`). Then:

```python
from modules.institution.fabrique import creer, relire

x = creer("exemple-fr-cafe-associatif", "fr/mon_cafe")  # or the path of your file
x.ecrire(dossier)
x = relire(dossier, "exemple-fr-cafe-associatif", "fr/mon_cafe")
```

A piece that is missing is a file in `pieces/`, with two classes: the fields it reads, and what it does. « What each piece adds », in
`institution.py`, lists the methods it may fill in. Each one calls `super()`, so that pieces work together.

## Limits

- The factory checks that pieces fit together, not that the law allows them. Which legal form may sell, or share a surplus, is for whoever
  writes the file. Nobody with legal or accounting training has read the examples.
- No VAT and no tax on profits, though an association that sells may owe both.
- `partage` shares by purchases, which fits a cooperative of consumers, not one of workers.
- Before money comes in for a new year, open that year in the books: it opens by itself only when the last one is approved or its
  own budget is voted.
- `app/` composes an institution on forms, with fewer settings than a file has (`python -m app essai institution`).

## What does not fit yet: a municipality

It has the same journal, notice, minutes and list of what waits, written a second time in `commune/`. `formalites` now does for any
institution what its council does with its acts. Two differences are left: its money comes from taxes, grants and services, and its
councillors are elected from outside, while residents do not join.
