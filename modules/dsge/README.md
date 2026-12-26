# dsge

The circuit's measures in a model where households and firms look ahead. A DSGE model starts from what people want (consume
smoothly, work less, sell more) and lets them foresee what follows, debt repaid included. It covers France, whose euro partners
do not react.

```
python lancer.py dsge                                    # seven measures beside the circuit
python lancer.py dsge tva=-0.5 prestations=0.5           # several at once
python lancer.py dsge fonctionnement financement=travail # who pays the debt back: forfait, travail or depenses
python lancer.py dsge tva part_contraints=0.2            # another choice for this run
python lancer.py dsge choix                              # the 21 choices, their ranges and sources
python lancer.py dsge controles
```

40 % of households spend all they earn, the others save. Prices and wages move slowly. The ECB answers to French inflation only
for France's weight in the euro area. Sizes come from the accounts read by `circuit/`; choices are in `hypotheses/dsge.toml`,
mostly those of Mélèze, Insee's model of the same kind.

`resolution.py` solves it without any library and refuses assumptions that give no stable path, or several.

## How far to trust it

28 of 41 published figures are found within 0.3 point of GDP, in Mélèze and in EAGLE run at the ECB. None was used to set it.
What fails:

- the long run of taxes on capital (1.4 % of GDP against 2.3 and 3.3) and, against EAGLE, of taxes on labour (0.5 against 1.2);
- the first year of tax changes against Mélèze, which reacts faster than EAGLE too;
- public spending, 0.3 point below EAGLE for two years.

Its hypotheses are strong: everybody understands the whole programme, nobody is unemployed (hours adjust), debt is always repaid,
and effects are proportional to amounts. In `reforme` and in the simulator, each step of a reform surprises on the day it starts.
Public capital is productive here, which Mélèze leaves out: it drives the long run of public investment.
