# institution

What every institution with members does: a journal, members, offices, general meetings, accounts to approve, and what waits.
`association/` and `cooperative/` build on it. It started as the common part of the two, taken out of `association/` without changing
what an association does.

| File | What it does |
|---|---|
| `statuts.py` | the fields that all statutes share, and their checks |
| `institution.py` | the class to build on; « What each kind adds » lists the methods a kind may fill in |

## A new kind

1. A class of statutes: its fields, the accounts it names (`COMPTES`), the rights it gives (`GESTES`).
2. A class on top of `Institution`. It must say how one joins (`_inscrire`, `_accueillir`). It may say who is up to date, what happens
   when someone leaves, where the result goes, which items its meeting decides (`POINTS`), and what waits.
3. A file of rules in `regles/`, an example, tests.

## Three institutions compared

| | Association | Cooperative | Municipality |
|---|---|---|---|
| Who belongs | members, by joining | members, by buying shares | councillors, by election; residents do not join |
| Who votes | one person, one vote | one person, one vote, whatever the shares | one councillor, one vote |
| Money comes from | fees, gifts | shares, sales | taxes, grants, services |
| A surplus | carried over | reserves, interest on shares, dividends on purchases | carried over, investment first |
| A decision takes effect | once the meeting is over | once the meeting is over | once published and sent |
| Built on `institution/` | yes | yes | no |

Lines of Python in the engine, without screens, blank lines and comments included: 708 shared, then 466 for an association and 428 for a
cooperative. Before the split, an association took 1,018 by itself.

## What this says about a factory of institutions

- **What repeats is here.** A cooperative reused registers, books, votes, offices and meetings as they were. Its registers are
  the very file of an association.
- **What differs is how money comes in and how a surplus goes out.** That was code each time, not a setting.
- **A municipality does not fit yet.** It has the same journal, notice, minutes and list of what waits, written a second time. But its acts
  wait to be published and sent before they bind anyone, and its members are elected from outside.
- **Next, if a factory is wanted:** pieces to pick for money (fees, gifts, shares, sales, taxes) and for the effect of a vote (at once, or
  after formalities). A new institution would then be a file that names its pieces. Nothing of this is built.
- **Screens are not covered.** `app/` still has pages written for each kind; a cooperative has none.
