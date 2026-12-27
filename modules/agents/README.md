# agents

The staff of an association or a municipality, their pay, what the body owns, and the letters it receives. The screens are in `app/`, but for letters.

```
python lancer.py agents     # two invented employers, in 2026
```

| File | What it does |
|---|---|
| `paie.py`, `regles/paie/`, `legislation/` | a payslip, from the gross wage to what each body receives |
| `personnel.py` | posts, contracts, leave, unpaid absences, the payroll of a month and its bills in the books |
| `patrimoine.py`, `regles/patrimoine/` | goods, their loss of value, safety checks, inventory |
| `courrier.py` | letters received, who answers and by when |
| `journal.py` | what all of them write in: a chain whose contents can be erased |

**Do not pay anyone with this yet.** No payroll professional has read it, and nothing is declared to anybody (in France, the DSN).

## Pay

- Three kinds: an employee of an association who is not a cadre, a territorial civil servant, a contract agent of a municipality.
- Bases are counted since January, less what earlier months already took. A bonus, an absence or a low month then corrects ceilings and
  reductions by itself.
- Rates are known for 2026 only. A payslip for 2027 is refused until its rates are written: nothing is carried over in silence.
- `preparer` shows a payslip, `payer` establishes those of the month, all or none, and `comptabiliser` enters one bill for the staff and
  one per body. The books get totals, never a person.
- An established payslip does not change. A mistake is corrected on the next one.

Checked: private pay gives, within a few cents, the net wage and the cost that `packs/fr/regles/` gives, itself compared with OpenFisca.
Public pay finds the lowest wage, the differential allowance and the family supplements that official pages publish. **Not checked: whole
public payslips**, for lack of an official example.

Not covered, and most of it is refused: overtime, cadres, apprentices, sick pay and maternity, leave paid out when someone goes, civil
servants under 28 hours, collective agreements, local transport tax, short contracts' tax allowance, elected members' allowances,
garnishments. Tax on wages uses 2026 thresholds read on unofficial sites. The split of the employer's reduction between funds is worked
out from the general rule.

## Leave

Days are earned by month worked, or known for the year. Sick leave, which earns fewer days in the private sector, days for splitting leave
and time savings accounts are left out. Someone else must always grant a leave.

## Goods

Value is lost in equal parts by day, and adds up to the price to the cent. A municipality enters it in its budget chapters. Selling a good
there is refused: those entries are shared with the public accountant and are not covered. Terms and checks are usual ones, to verify.

## What stays private

The chain holds codes, days and sealed fingerprints. Wages, tax rates and children are in the contents, which `effacer` removes once the
term has passed. A reason for an absence is never asked. The file itself is not encrypted: keep it in `donnees/`, which git ignores, and
give few people the right to read it.
