# Grants shared among many

Who gets what, member by member, and who gains or loses when an envelope moves. For France, the general operating grant of
the State to each commune in 2025.

```
python lancer.py dotations                    # 500 million euros move from the flat grant to the equalising ones
python lancer.py dotations commune=Angers     # one commune: what it gets, and what the scenario changes
python lancer.py dotations controles          # the three checks
```

`repartition.py` knows no country and no grant. `packs/fr/dotations/niveau.toml` names the kinds, the accounts each is
written on and the sizes to read communes by; a scenario of `scenarios/dotations/` says which envelope moves, and by how
much.

Here an envelope moves in proportion to what each gets today: nobody enters a grant or leaves it, and the guarantees and
ceilings that slow real changes are not in. The next section but one follows the law instead.

## What the first run gave

34 853 communes, 12.6 billion euros: 6.60 of flat grant, 4.95 of rural and urban solidarity, 0.75 of national equalisation.
Twenty more, with no inhabitants or no receipts published, share 1.1 million and are left out.

Written before the run, when only the totals were known. **Two parts of six held.**

- 40 to 60 % of communes lose: yes, 56 %.
- Fewer than a hundred lose more than 1 % of their current receipts: **no, 1 277**, most of them very small.
- Communes under 2 000 inhabitants gain together: **no**, they lose 4 million, and those under 200 lose most, 0.19 %.
- Those of 2 000 to 9 999 lose: **no**, they gain 11 million.
- Those of 10 000 and more gain: **no**, they lose 7 million, because the 42 largest lose 27.
- Half of what is gained goes to fewer than 300 communes: yes, 131.

What it shows: the 500 million mostly come back to those they were taken from, and 187 change hands. Moving money towards
the equalising grants helps the middle sizes and a hundred poorer towns; it takes from the largest cities and from the
smallest villages, whose flat grant for each inhabitant is high.

## The legal formula

```
python lancer.py dotations formule                    # 300 million more for the equalising grants, by the law's own rules
python lancer.py dotations formule commune=Angers     # one commune: computed against paid
python lancer.py dotations formule controles          # every commune, computed against paid
```

`regles/dotations/fr-dgf-2025.toml` holds the rates, read in the four technical notes the interior ministry wrote for 2025.
`packs/fr/dotations/formule/` holds what the formula reads of each of the 34 746 communes of mainland France, and what each
was paid. `packs/fr/dgf.py` applies the one to the other. `partage.py`, which knows no country, shares an envelope by
weight between a floor and a ceiling, and so finds the value of a point: the notes' own values are never an input.

Written before any amount was compared. **Three parts of five held.**

- Each part comes within 1 % of what was paid for at least 95 % of communes: yes, from 98.7 % (urban solidarity) to 100 %
  (rural market towns, all 4 218 of them within two euros).
- The values of a point come within 0.5 % of the ministry's: yes. The widest gap is 0.22 %, and 13 of 15 are within 0.001 %.
- The national grant is the hardest to compute: **no**, it is right to the euro. The urban grant is the hardest.
- The rural "péréquation" part is the easiest: **no**, the market towns' part is.
- The conditions of entry to the market towns' part point to the right communes in more than 98 % of cases: yes, in all.

Three rules were not in the notes, or not so, and were learnt from the gaps:

- The notes say a commune's rural grant moves by at most -10 % or +20 % a year. In fact each of its four parts is held that
  way, then the whole is held under +20 %.
- A commune born of a merger that year is held by no bound in the rural and national grants, but its members' urban grants
  are added up and kept.
- A large rural commune is counted, for the rural grant, as if it had 10 000 inhabitants and belonged to the size below.

What is still wrong: guarantees that last several years, whose first year is not published (11 communes of the urban grant,
1.1 million euros left out); the communes that split during the year; a handful that levy no direct tax.

### Half a billion does not pass

The first scenario moved 500 million from the flat grant to the equalising ones, in proportion. By the law, that money has
to come from the skimming (*écrêtement*) of the flat grant of wealthier communes, capped at 1 % of each one's receipts.
**The 500 million cannot be taken that way**: with everyone at the ceiling it yields 456 million, 342 more than in 2025.
The scenario is kept, and says so when run. Its hypothesis had seen the ceiling, not that it would stop everything.

With 300 million, **four parts of six held**:

- Between 30 and 50 % of communes lose: yes, 34 %, against 56 % with the 500 in proportion.
- None loses more than 1 % of its receipts: yes, the worst is 0.93 %.
- Those under 2 000 inhabitants gain together: yes, 25 million. In proportion they lost 4.
- Those of 2 000 to 9 999 lose: **no**, they gain 8. Those of 10 000 and more gain: **no**, they lose 33.
- More than 150 million change hands: yes, 197.
- More than half of the communes skimmed meet the 1 % ceiling: yes, 13 891 of 17 670, against 961 in 2025.

What it shows: the law's formula takes from towns of 10 000 to 50 000 inhabitants and gives to the countryside, where the
proportional shortcut said the reverse of the smallest communes. The value of a point of the skimming goes from 12 to 181
euros: at that level it no longer weighs wealth, it takes 1 % from nearly all it touches.

## Checks

1. **Addition.** Communes one by one, those left out included, give the total frozen in `packs/fr/local`.
2. **Conservation.** What all gain and lose adds up to what the envelopes move by.
3. **No change.** With envelopes that do not move, nobody gains or loses.

Those are for the shortcut. For the formula: amounts computed against amounts paid, values of a point against the notes',
and envelopes against what is handed out.

## Limits

One year, main budgets, as paid. Groupings of communes get a part of the same grant, read in `modules/etages`, not here.
Inhabitants are those of the ministry of finance's individual accounts. Nobody reacts. The formula covers mainland France
in 2025 only; overseas communes share a quota by other rules. Two rural communes are let into the urban grant because they
were paid, and the list of large rural communes is the ministry's, not ours. The code of law itself was not read: its site
refuses automated readers. The ministry's file states no licence: it is reused as public information, source and date given.
