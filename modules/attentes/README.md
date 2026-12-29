# Expected, then published

`python lancer.py attentes` sets what the engine expected of France's public accounts beside what came out.

An expectation is a file of `attentes/fr/`, written before the publication with everything needed to compute it again: the
starting point, the assumptions, who made them, and the margin. It is never changed. `ecrire_nouveau` refuses to write over
one, and the checks of a pull request fail when it modifies or deletes one. A better model or a better assumption makes a new
expectation for a later figure, not a new version of this one.

## The yearly accounts (`comptes.py`)

The gap on the debt splits exactly between: the year before as revised, growth, interest, the rest of the deficit, and what
the debt gained outside the deficit, which the engine supposes to be zero. France's deficit is not ours: it comes from the
Senate's report, so a gap there is not the engine's.

The engine is judged on interest, given everything published, rates included. Tried on the past it misses by 0 to 12 bn EUR a
year, most in 2021 to 2023: until 29 December 2026 it did not know that part of the debt follows prices. The expectation for 2026
was frozen before that and keeps its 72.9 bn EUR of interest, where the engine now gives 80; the message says what prices
explain.

Margins are what eight past years out of ten did not exceed: 1.3 point of GDP for a debt supposed to rise by the deficit
alone, and 0.2 for a deficit judged on three quarters, since three quarters of 2026 were out when it was frozen. Few years,
so an order of magnitude. The error on growth is not counted in the first.

Insee gives the debt ratio before the year's GDP, which is then read from it, within 0.05 %. The annual accounts replace the
quarterly ones as soon as the ECB has them, so the comparison can move a little in the following months.

## The State's monthly budget (`budget.py`)

One file per month. The rule: last year's total since January, plus the lead or delay already seen this year. It knows neither
the budget that was voted nor a tax moved from one month to another; the comparison names the lines that made the gap. The
margin is what the same rule did not exceed on eight past years out of ten, for the same month foreseen from the same one:
4 to 16 bn EUR, the largest in June and December. The balance is the State's alone, in its own accounts, not the public
deficit of the national accounts.

Totals (Insee) and detail (ministry of finance) may come out on different days: the message then says that the detail is
missing. Once both are out, the workflow freezes the next month: `python lancer.py attentes figer`.

## Keeping it going

For the next year, once its calibration is ready: `comptes.figer(2027, {cause: author}, "when it comes out")`.

`.github/workflows/donnees.yml` reads both sources every working day, three times because GitHub may drop a scheduled run. Started
from another branch than main, it is a rehearsal: its pull request goes to that branch. When a figure meets its expectation, the pull request it opens
starts with the comparison.
