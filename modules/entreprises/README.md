# Businesses

What an administration does with businesses, from the first question to the budget: `python -m modules.entreprises.exemple`.

| File | What it answers |
|---|---|
| `modules/demarches/guichet.py` | what to do before and after opening, with whom, by which day; the first day one can open |
| `inspection.py` | an inspection: the ceiling of the fine, the right to answer, who decides, what is owed |
| `concurrence.py` | which mergers must be notified, and the last day to answer |
| `propriete.py` | what a trademark or a patent costs, how long it lasts |
| `statistique.py` | totals by activity that give away nobody's figures |

The law is in `regles/entreprises/`, the register in `regles/registres/exemple-entreprises.toml`. Fees and fines are claims
(`modules/versements/creance.py`), and end in the ledger under INPI or the State.

Limits. No lawyer has read these rules, and several figures come from secondary sites, named in each file. The desk covers a few
common cases, not every regulated trade; the time each step takes is our estimate. Licences are records of the register, with no
quota by town. The amount of the Acre is not calculated. Mergers leave out overseas thresholds and commitments. Statistics protect
one table at a time.
