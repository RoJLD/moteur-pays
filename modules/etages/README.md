# Levels

What sits between two levels of government: regions and their State, countries and their union. A level holds three things
and no behaviour of the economy: the addition of its members' accounts, the money that goes up and down, and the rules that
bind the members.

```
python lancer.py etages             # the State cuts its grants to the regions by 10 %
python lancer.py etages controles   # the four checks
```

`etage.py` knows no country, no kind of member and no grant. A level is described in a folder of `packs/`, by an
`etage.toml`: who the members are, who is above them, the kinds of transfer, the rule and its source, and the module that
reads the members' accounts. For France, `packs/fr/etages.py` reads regions and departments with the rules of
`packs/fr/local`. A scenario of `scenarios/etages/` names the level and the share cut of each kind of transfer.

No behaviour is modelled: a member that receives less is read as it stands. There is no published table of trade between
French regions, so what a region's spending does to activity, there or next door, is not computed.

## What the first run gave

Fourteen regions, main budgets of 2025: 31.4 billion euros of current receipts, of which the State hands over 15.9 billion
as a share of VAT, 1.1 billion as grants and 0.9 billion as contributions.

Written before the run: a cut of 10 % of the grants puts no region under the rule, costs each mainland region under 1 % of
its current receipts, and more in Guadeloupe and La Réunion. It held: 0.04 % in Île-de-France to 0.58 % in
Hauts-de-France, 1.05 % in Guadeloupe and 1.12 % in La Réunion, and every region still covers its current spending and
the principal it repays.

One thing was settled after a first look, and is said here. Read whole, account 16 had Hauts-de-France repaying more
than it saves. 169 million of it was a cash line drawn and paid back within the year (account 16449): it is now left out
of the principal repaid, with accrued interest, for every member.

What the run shows beyond the hypothesis: grants are no longer the lever. The share of VAT is fourteen times larger. A
cut of 6 % of it would bring the net savings of Hauts-de-France to zero; for the other mainland regions it takes 15 to
32 %.

## The share of VAT, and the departments

A cut of 10 % of the regions' share of VAT leaves Hauts-de-France alone unable to cover the principal it repays with its
savings, and no region in deficit on current spending. That was not a blind guess: the first run had shown each region's
margin.

The same cut on the 95 departments was written blind: more than a quarter would no longer cover their principal, fewer
than five would fall into deficit on current spending. It held: 28 of 95, and one. Ten departments do not cover it before
any cut.

```
python lancer.py etages scenarios/etages/tva-moins-10.toml
python lancer.py etages scenarios/etages/departements-tva-moins-10.toml
```

## The same level between the States and the Union

A level also carries what members pay upward. `packs/monde/etages/ue` describes the 27 member States under the European
Union: what each pays into the budget of 2026, by kind, from the ledger of `packs/organisations/ue`, and the 3 % deficit
rule. A State's own receipts, spending and GDP are those its engine projects for the year; only France, Germany and Italy
have one in euros, so the rule is read on three members of 27.

```
python lancer.py etages scenarios/etages/ue-ressource-rnb-plus-10.toml
```

Written before the run: a rise of 10 % of the resource based on national income costs each of the three 0.06 to 0.08
point of GDP of deficit, within 0.01 point of each other, and Italy stays under 3 %. It held: 0.068 to 0.070 point, and
Italy goes from 2.90 to 2.97 %. Written too: it would take a rise of more than 50 % to take Italy past 3 %. **It did not
hold**: 15 % is enough.

What is missing is named: what each State gets back from the Union is not in the repository, so nothing comes down in
this level, and nothing says what the Union does with the money.

## Checks, written before the first run

1. **Addition.** The regions read one by one give back, account by account, the total of the regions already frozen in
   `packs/fr/local`. Judges the sources.
2. **Mirror.** What the State says it pays the regions is what the regions say they receive from it. Judges the sources.
3. **Off.** With no cut, every region has the figures of its own accounts. Judges the calculation.
4. **Another member.** Departments take the regions' place without a change to the level's code. Judges the calculation.

For the regions, three pass. The mirror is incomplete and says why: the State's budget in `packs/fr/budget` has one line for all local
authorities together, 45.2 billion euros, and does not say what goes to regions. Regions say they receive 17.9 billion of
current transfers from the State.

## Limits

- The rule read is that loans pay for investment only. The source asks for "own resources" to repay the principal and does
  not list them: here savings alone count, which is the harder reading.
- Main budgets only. Corsica, Martinique and Guyana are single authorities with a department's tasks too, and are left out.
- One year, 2025. Accounts are those of the year as closed, not the budget as voted.
- Money that members pay each other is counted on both sides when they are added up.

For the Union, two pass: the 27 members add up to the published total of 184.5 billion euros, and with no change each
keeps its accounts. The mirror has one source only, and no other kind of member is named.
