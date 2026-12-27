# commune

A municipality from day to day: its council, its acts, its budget, its civil registers and its everyday services. The screens are in `app/`.

```
python lancer.py commune     # an invented municipality, from March to October 2026
```

| File | What it does |
|---|---|
| `commune.py` | sittings, elections, acts, what they change, what the mayor decides alone, and what waits (`a_faire`) |
| `etat_civil.py`, `regles/etat_civil/` | births, unions, deaths, notes in the margin, copies |
| `services.py`, `regles/quotidien/` | canteen, after-school care, a hall to book, and the bills |
| `regles.py`, `regles/communes/` | seats, functions, delegations, and the names of the other rule files |
| `exemple.py` | the invented municipality |

Books come from `comptabilite`, votes and acts from `deliberation`, staff, goods and letters from `agents`. No rule of a country is in
the code: another country, or a larger municipality, is another file.

## From a vote to its effect

1. **Notice.** `convoquer` tries every decision on a copy. An unbalanced budget or a grant without credits is refused before the vote.
2. **Vote.** `ouvrir_seance` gives a sitting of `deliberation`. `conclure` checks its minutes; each adopted item becomes a numbered act.
   Its words are written from the figures, so what was voted is what will be carried out.
3. **Formalities.** `accomplir` notes that the act was published, then sent. Until both are done it binds nobody.
4. **Effect.** `executer` enters the budget, closes the accounts, creates the posts, sets the prices, commits the grant. It refuses if
   the figures moved since the vote.

Elections count at once and need no act: their minutes are enough. `accomplir` records what people did; it publishes and sends nothing.

Items: `discussion`, `compte_rendu`, `deliberation`, `budget`, `modification`, `comptes`, `emplois`, `tarifs`, `subvention`,
`delegations`, `election_maire`, `election_adjoints`.

## Safeguards

- The mayor stays out of the vote on the accounts, and an interested councillor (`retraits`) out of the item.
- Whoever pays the bills cannot order them, nor set the wages.
- The mayor decides alone only what the council delegated, up to its ceiling. Each decision waits to be told to the council.
- An act of the civil registers is never rewritten: a note is added. An extract leaves out parents, and says when notes exist.
- An action goes through whole or not at all. Every file is chained, and the council's journal shows a file older than the others.
- Names of families and children are codes. A family that uses nothing can be erased after `conservation`.

## What to know before using it

**Nobody from a town hall, a prefecture or a court has read it.** The civil registers here are a working copy: the signed register, its
duplicate and the national exchanges (COMEDEC, INSEE) stay as they are. So do the public accountant's books.

Not covered: the election of the council itself, equal numbers of women and men on lists (the lists are not checked), acts exempt from
being sent to the State, votes on tax rates, public contracts, town planning (see `urbanisme`), recognitions of children, unions
registered as Pacs, cemetery plots, social aid. The exempt acts are held to the same two formalities as the others.

Sources are in each rule file. Articles of the municipal code cited beyond the pages read on 26 December 2026 were not checked again.
