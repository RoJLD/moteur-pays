# faillites

About 7,000 firms stand for the two million of eight sectors. They sell to each other, borrow, and fail when their cash runs out. A
failure leaves its suppliers with unpaid bills and lost orders, and its bank with a loss; a competitor then takes its place.

```
python lancer.py faillites                                    # an ordinary year, then five shocks side by side
python lancer.py faillites demande=-3                         # final demand 3 % lower, for good
python lancer.py faillites demande:construction=-10           # in one sector: who else falls
python lancer.py faillites taux=2 banques=1                   # dearer loans, banks that lose a point of own funds
python lancer.py faillites monde=recession                    # one of hypotheses/mondes
python lancer.py faillites reforme=reformes/tva-contre-prime.toml  # activity, wages, prices and levies on firms
python lancer.py faillites sensibilites                       # two minutes
python lancer.py faillites choix
python lancer.py faillites controles
```

- `modele.py`: draws the firms (`packs/fr/entreprises`) and their customers (input-output table of `branches`), then runs quarters.
- `lecture.py`: averages eight draws, measures what chains add by switching them off, compares with published figures.

Runs with and without a shock share the same luck. Results are averages of eight draws, and the spread is shown: a gap of two or
three points may be chance. That is why the simulator page does not show them.

## How far to trust it

Failures by sector are fitted, one figure each: the share of micro firms out of cash that their owners save, or close without a court.
In real estate that share is 97 %, a sign that small property companies do not live by their margin as others do.

Of four figures left aside, three are found: failures of small and medium firms, jobs in failing firms, and the rise of failures in
2009. The fourth is not: failing firms here carry 1.8 % of loans to firms, against 0.5 % published. Bank losses are overstated.

Chains add little here, one point or two of a rise of eight. The Banque de France also finds few failing firms exposed to late
payments, 8 in 100. Late payment itself, short of failure, is not in the model, nor are groups, trade credit insurance or State aid.

- Most behaviours are choices, not measures: see `hypotheses/faillites.toml`. The speed at which firms cut staff matters most.
- Jobs lost do not reduce demand again: the circuit already counts it.
- A reform reaches firms by four ways, all read in the circuit: activity, what work costs, selling prices, corporate tax. Every firm
  gets the national figure, though a cut of contributions on low wages helps hotels more than offices. Its effect on failures has no
  published figure to stand against; the controls above are of runs without a reform and did not move.
- A cut of corporate tax saves almost no one here: a firm about to fail makes no profit to tax.
- A loss of own funds by banks is brutal: refused firms find no other lender.
