# reformes

One reform per file. `python lancer.py reforme` sets them side by side; give it a file to read one in full: cost, activity,
debt, winners and losers, what a DSGE model and each school of thought would say, and typical cases when rules are given.

It is the format of `plans/` with four settings more, so any plan can be read as a reform.

| Setting | What it does |
|---|---|
| `nom`, `hypothese`, `ecrite_le` | required: the reform, and what is expected of it |
| `[[mesures]]` | not needed when `regles` is there; `levier`, `montant`, `debut`, `annees`, `fin`, as in `plans/README.md`: positive improves the public balance |
| `part` | who gets or pays a benefit or a household tax: `actuelle`, `uniforme`, `modestes`, `aises`, `revenu`, `retraites`, `patrimoine`; or 5 numbers, euros per consumption unit in each fifth |
| `[reactions]` | values that replace those of `hypotheses/circuit.toml` for this reform |
| `cas` | case files for `modules/regles`, each naming the rules before and after |
| `regles` | changes to the country's own taxes and benefits, read on typical households, and costed; examples in `regles/` |

Retirement age is not in the circuit yet: `python lancer.py plans` reads it.

A `part` changes who gains, not the effect on activity: the circuit gives every household the same reaction.

What new `regles` cost is computed by `modules/foyers` and added to `mesures`, from the first full year. An official estimate can
correct it: type the difference in `mesures`.

`python lancer.py ecran` builds `sorties/simulateur.html`, where the same reform is composed with sliders and the figures of the
law. It costs changed rules on the same sample. Its answers are those of the commands, and it gives back the file to put here. It leaves out reforms with `[reactions]`.
