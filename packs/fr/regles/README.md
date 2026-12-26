# French taxes and benefits

The rules in force in September 2026, with the Smic of December, written as dated formulas for `modules/regles`. Every figure
carries its article and the page where it was read: `python lancer.py cas-types sources`.

| File | What it holds |
|---|---|
| `commun.toml` | what is known of a person and a household, Smic, social security ceiling |
| `cotisations.toml` | gross wage to net wage, and to the employer's cost, general reduction included |
| `impot.toml` | income tax due in 2026: scale, children's shares and their cap, allowances |
| `prestations.toml` | family benefits, back-to-school allowance, RSA, prime d'activité, minimum pension |
| `cas_types.toml` | fifteen typical households |

A reform is a file of the same shape, holding only what changes: see `reformes/regles/`.

**Read in official pages, not in the law.** Légifrance answers automated readers with a refusal, so article numbers come from the
tax administration, the family and pension branches, Cleiss, Drees and service-public. Three figures of the prime
d'activité (base amount, full bonus, hours at which it is reached) come from an unofficial calculator; OpenFisca gives the same
results.

**Checked against OpenFisca-France** on 28 cases, within 1 EUR a month; 2.5 EUR a year for income tax, rounded at another step;
3 EUR for the prime d'activité, where OpenFisca counts family benefits before the CRDS. OpenFisca is never installed with this
repository: only its answers are kept, in `tests/openfisca/`.

Not covered: housing benefit, disability benefit, child support benefit, surtax on high incomes, tax credits, capital income,
managers' and civil servants' contributions, employers' local transport and training taxes. Benefits that look back over past
months or years take this month's income as unchanged. The rate for work accidents varies by employer: 2.08 % is a placeholder.
RSA is given whatever the age, although it starts at 25 for most people.
