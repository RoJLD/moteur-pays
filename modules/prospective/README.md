# prospective

France until 2070 in several futures: a climate, a population and a productivity put together. For each, the effort public finances
would need, and what a reform changes.

```
python lancer.py prospective                                     # seven worlds side by side
python lancer.py prospective climat=transition productivite=ia   # a world of your own; what is not named stays central
python lancer.py prospective pieces                              # each piece alone, and which of the three matters most
python lancer.py prospective reforme=reformes/prime-doublee.toml
python lancer.py prospective tout_va_mal depense_tenue=1         # public spending that does not follow activity down
python lancer.py prospective choix                               # where every piece comes from
python lancer.py prospective controles
```

Every piece and every world is a few lines of `hypotheses/prospective.toml`: change one, or add your own.

- **Climate** has three effects: activity lost, public money for the transition, and duties on fuels nobody burns any more.
- **Pensions, care, school and debt** come from `generations`, year by year and age by age. Pensions follow prices, so they weigh more
  when activity is lost.
- **Effort** is what must be found every year, in taxes or savings, for the debt of 2070 to be that of 2025. It grows over ten years
  from 2028 and comes on top of what is planned for 2026 and 2027.

## How far to trust it

No world is a forecast, and none is said to be likelier than another.

- With 3.6 % of GDP lost and spending that does not follow, the primary balance of 2050 falls by 1.8 points, as at the French Treasury.
- The transition adds 16 points of debt by 2040. Pisani-Ferry and Mahfouz wrote 25: this check fails, and stays shown.
- Strong damages apply a world figure to France. It is a choice, and it decides the ranking: climate explains 81 % of the differences
  between worlds with it, 46 % without it.
- The Treasury compares +2 °C with +1.5 °C, not with today's climate. The loss is probably larger than the one used here.
- Whether public spending follows activity down matters as much as the climate itself: in the worst world it moves the effort from 7
  to 14 points of GDP. The default, half, is a choice.

What it leaves out:

- Interest rates that rise with debt or with the climate, and what higher taxes do to activity. Debts of 300 % of GDP and more would
  not happen as shown: they say how much would have to change.
- Sudden shocks, such as a heatwave year or a crisis. Losses here grow smoothly.
- Links between pieces: a warmer world could also move people, and a transition could speed up invention.
- What adapting to the climate costs and saves.

The simulator page shows these results with their limits beside them (`python lancer.py ecran`).
