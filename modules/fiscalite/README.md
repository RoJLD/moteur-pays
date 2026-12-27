# fiscalite

Declaring, paying, correcting and contesting a tax; bringing goods in; choosing what to check; checking the administration. The screens are in `app/`.

```
python lancer.py fiscalite                      # the taxes it knows, and the examples, all invented
python lancer.py fiscalite entreprise           # a firm corrected on its VAT, that answers, then claims
python lancer.py fiscalite foyer                # a household that forgets its return
python lancer.py fiscalite colis                # what a parcel from outside the EU owes
python lancer.py fiscalite tirage               # which returns to check, and what a random draw tells
python lancer.py fiscalite controles            # ten worked examples published by the administrations
python lancer.py fiscalite chemin/fichier.toml  # your own file, in the format of exemples/
```

A tax account is private: keep your files in `donnees/`, which git ignores, and use codes rather than names.

| File | What it does |
|---|---|
| `impots.py` | a tax as data: form, due days, surcharges. The files are in `regles/impots/`, rates and scales in `packs/fr/regles/` |
| `compte.py` | the account: the list of what happened, from which what is owed on any day is worked out again |
| `douane.py` | customs value, duties, flat charges, VAT on entry, and who receives what |
| `controle.py` | returns to check, what a random draw says about everyone, and the audit of the administration |
| `epreuves.py` | the published examples |

## How an account works

1. `declarer`, then `payer`. Income tax waits for the administration's notice (`emettre`); what was withheld counts as paid in advance.
2. A missing return is asked for (`mettre_en_demeure`). Without an answer, the tax can be set from what is known.
3. `proposer` a correction, `observer`, `repondre_observations`, `recouvrer`. Asking for the money is refused while the time to answer runs or
   observations wait.
4. `relancer`, `commander`, `etaler`. What comes next, such as a seizure, is not done here.
5. `reclamer`, `decider`. What was never owed also takes its interest and surcharges away.
6. `remettre`. VAT itself is never waived, and a large waiver is decided higher up.

Corrections, answers and waivers carry a name and a reason. The program computes and refuses; it never decides about anyone.

## Checks at random

Checks chosen by criteria find more, but say nothing about everyone else: Insee could not extrapolate from tax audits without correcting
for this (*Estimation des montants manquants de versements de TVA*, 2022). So `choisir` draws a share at random first, from a seed that
can be published, and `mesurer` counts only that share. On our invented firms, taking every check as typical gives five times the true
gap. The margin around the random estimate is too short: it holds in 171 draws of 200, not 190, because a few returns hide most of the
money. The criteria are invented too.

## How far to trust it

The ten published examples are found again. They test the arithmetic, not whether the rules are complete. Two about income tax are played
on a VAT of the same amounts, since the scale of that year is not here. No tax lawyer or accountant has read these rules, taken from
official pages and not from the law itself.

- **Income tax**: this module's household pays by one notice, not in four parts. Reductions, credits and capital income are left out.
  The date is that of the paper return.
- **VAT**: monthly return, mainland rates. Not done: small firms that pay by instalments, the exemption below a threshold, trade inside
  the EU. The return is due on the 24th here, between the 15th and the 24th in fact. All the money goes to the State here, although
  social security and local authorities receive a share.
- **Corporate tax**: years that end on 31 December. Instalments are payments in advance: a late one is not penalised here. Past losses,
  groups and the exceptional contribution are left out.
- **Procedure**: no penalty for hidden activity, no ten-year reach for fraud, no guarantee asked during a claim, no interest paid to
  whoever is right, no court. The protection when the administration does not answer in 60 days is a choice made by whoever proposes the
  correction, since it depends on the size of the firm.
- **Customs**: six positions of the tariff, to show the calculation. No excise, anti-dumping duty, customs regime or export. That the flat
  charges enter the base of VAT is our reading of the rule, not something the page says.
