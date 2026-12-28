# Communes together

Several municipalities of `modules/commune`, the grouping they form, and the prefecture that reads the acts of all.

```
python lancer.py collectivites     # three invented communes hand a swimming pool to their grouping, from April to December 2026
```

| File | What it does |
|---|---|
| `sieges.py` | seats of each commune by population, and whether enough communes agree |
| `groupement.py`, `regles/groupements/` | delegates, what is put to the communes, their answers, what is handed over, the yearly compensation |
| `legalite.py`, `regles/legalite/` | acts received, the time left to go to court, documents missing, observations, referrals, late budgets |
| `exemple.py` | the invented communes |

No rule of a country is in the code. The money real groupings and communes pay each other is in `modules/etages`, and the
State's grants to each commune in `modules/dotations`.

## From a proposal to the money

1. **Vote.** The grouping's council adopts a text written from the figures. Its register refuses one that was not voted.
2. **Consultation.** Once the act is binding the communes are told, and time runs. An answer is an act read in the commune's
   own register: a council that says no must vote that no, since a motion merely rejected leaves no act and counts as silence.
3. **Issue.** Accepted as soon as enough communes agree, refused once they no longer can. For a transfer silence is
   agreement; for the evaluation of charges it is not.
4. **Effect.** A transfer needs the order of the State's representative. The compensation then falls by the charges agreed,
   and can turn into a payment by the commune.

## What the prefecture may do

It reads and it asks; only the authority withdraws its act and only a court cancels it. Time runs from the day an act came
complete. A missing document stops it, observations restart it once, silence for two months is a refusal. An act nobody read
in time is counted as such in `bilan`.

## Checked

The rule for seats gives the 72 seats of the example published by the prefecture of Ardèche for a grouping of 48 communes
and 15 944 inhabitants. Its communes are not named there: the sizes used in the test are invented to fit.

## What to know before using it

**Nobody from a grouping, a prefecture or a court has read it**, and Légifrance could not be reached: rules come from
prefectures' leaflets, public sites and one translation, named in each rule file with what was not reread.

Not covered: seats shared by a local agreement; competences the law gives to groupings without asking; giving a competence
back; staff and buildings that follow a competence; charges set by the prefect when communes do not agree; free or one-sided
revision of the compensation; the solidarity grant; metropolises; acts that need not be sent; urgent suspension by the court;
what the audit chamber then proposes. The compensation is computed but not entered in the communes' books. No screen yet.
