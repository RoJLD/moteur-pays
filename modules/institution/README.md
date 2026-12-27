# institution

What every institution with members does, and a factory: a file of rules that names its pieces is enough to make a new one.

```
python lancer.py institution     # an invented café, made only from a file
```

| File | What it does |
|---|---|
| `statuts.py`, `institution.py` | what all share: a journal, members, offices, general meetings, accounts to approve, and what waits |
| `pieces/` | how money comes in, and where the result of the year goes |
| `fabrique.py` | puts the pieces named by a file together |
| `exemple.py` | the café, over a year |

## The pieces

| Piece | What it adds |
|---|---|
| `cotisations` | fees by period, reminders, rates voted by the meeting |
| `dons` | gifts, and receipts for donors |
| `parts` | shares, given back when someone leaves |
| `ventes` | sales, to members and to others |
| `report` | the result is carried over |
| `partage` | a surplus goes to a reserve, to interest on shares, then to members by what they bought. Needs `parts` and `ventes` |

An institution takes `report` or `partage`, and any of the others. `association/` and `cooperative/` are made of the same pieces; the only
code a cooperative still adds is its review.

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
- `app/` has no screen for an institution made this way.

## What does not fit yet: a municipality

It has the same journal, notice, minutes and list of what waits, written a second time in `commune/`. Three things differ: its money comes
from taxes, grants and services; its councillors are elected from outside, and residents do not join; its acts bind no one until they are
published and sent. The last one calls for a second kind of piece, for the effect of a vote: at once, or after formalities. It is not built.
