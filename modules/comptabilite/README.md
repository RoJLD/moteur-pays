# comptabilite

The budget and the books of a small institution: an association, a municipality, any group with its own rules. Its screens are in `app/`.

```
python lancer.py comptes                          # the examples, all invented
python lancer.py comptes association
python lancer.py comptes commune registre.jsonl   # also save the register
python lancer.py comptes chemin/vers/fichier.toml # your own file, in the format of exemples/
```

Real books hold private matters: keep your file in `donnees/`, which git ignores, and use codes rather than names for people.

| File | What it does |
|---|---|
| `regles.py`, `regles/` | the chart of accounts, the shape of the budget and the controls of one kind of body, as data |
| `budget.py` | why a budget cannot be voted: a section out of balance, a loan repaid by another |
| `livre.py` | the register: budget, commitments, bills, payments, closing. Entries are chained and never erased |
| `etats.py` | budget carried out, accounts of the year, balance sheet, legal dates, and the same money as flows of `socle/grand_livre.py` |
| `tresorerie.py` | cash today, cash ahead, late bills, matching with the bank |
| `commande.py`, `exemples/` | a file that lists what happened, played in order |

## From the vote to the closing

1. `ouvrir` a year, then `voter` its budget. `modifier` changes it by a new vote, `virer` within what the assembly delegated.
2. `engager` when ordering, `ordonner` when the bill comes and the service is done, `regler` when paying. A small association can
   go straight to `comptant`. Income follows the same path.
3. `ecrire` takes any other entry. Its effect on the budget is found from its accounts.
4. `mettre_de_cote` keeps what was given for a project and not spent yet.
5. `cloturer`, then `affecter` the result. Open commitments go to the next year with their credits.

Amounts are whole numbers of the smallest unit, so nothing is ever rounded. An operation has the day it belongs to, and the day it
was written: a December bill can be entered in January.

## Another body, another country

Add a file to `regles/`. `exemple-caisse-commune.toml` shows a body without any law, with letters for accounts, a currency without
cents and a year from April to March. The code knows no account number and no threshold.

| Field | What it sets |
|---|---|
| `natures`, `comptes` | the kind and the name of accounts, by prefix; the longest one applies |
| `sections`, `chapitres` | the budget: what must balance, and which accounts each chapter holds |
| `limitatif` | an expense beyond its chapter is refused; otherwise it is only reported |
| `paires`, `couvertures` | chapters that mirror each other; expenses that some income must cover |
| `avant_vote`, `virements` | what may be spent before the vote; what the executive may move alone |
| `separation`, `decouvert` | whoever orders cannot pay; whether cash may go below zero |
| `affectation`, `dedies` | where a surplus goes first; money tied to a project |
| `flux` | how accounts read as flows between sectors |

`Comptes(..., autorise=...)` asks who may do what before each entry. It takes a function. `app/` checks the rights of
`modules/droits` that bear the same names before calling.

## How far to trust it

This is not certified accounting software, and no accountant or public finance officer has read it.

- The French charts are extracts, with shortened wording. Rules come from official guides, read in December 2026, not all from
  the code itself. Which account faces an expense, and which loan accounts count as principal, are our reading.
- Municipalities: one main budget. Not done: annex budgets, multi-year authorisations, sales of assets, prior-year orders
  cancelled, petty cash officers, a different share of credits to move in each section, and the official file formats (Totem,
  PES). The public accountant keeps the official books: this prepares and checks, it does not replace them.
- Associations: no depreciation schedule, no VAT, no payroll, no tax receipt. Equipment bought for a project is not taken off
  the money set aside for it.
- The chained register shows a change; it does not prevent one. Publish its last fingerprint elsewhere.
