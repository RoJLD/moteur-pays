# association

An association from day to day: who is a member, who paid, what the general meeting decides, and the accounts it approves. It ties
`registres/`, `comptabilite/` and `deliberation/` together. Its screens are in `app/`.

```
python lancer.py association     # an invented association, over a year
```

| File | What it does |
|---|---|
| `statuts.py` | reads the statutes, a file of `regles/associations/` |
| `association.py` | the class, made of the pieces `cotisations`, `dons` and `report`; members, meetings, offices and `a_faire` (what waits, and by when) come from `institution/` |
| `exemple.py` | the invented year |

## What it takes care of

- **Members.** `adherer`, `quitter`, `effacer`. `empechement` says in plain words why someone cannot vote yet: fee to pay, joined too
  recently, too young.
- **Fees.** `renouveler` calls the next ones, at the fee of that day, and hands back the members whose fee no longer fits, such as
  someone who turned 18. A fee can be paid in parts, excused, cancelled or paid by a cheque that comes back.
- **General meeting.** The agenda holds decisions, not only titles: the accounts, a budget, new fees, an election. Once voted, `conclure`
  carries them out. A budget that could not be voted is refused when the notice is sent, not on the day. The accounts approved are
  those sent with the notice: if they changed since, the meeting cannot open.
- **Offices.** Each gives rights, in the books too. Elections are carried out last, so whoever leaves still closes their year. An
  officer keeps the office until replaced; `a_faire` says when the term is over.
- **Receipts for gifts.** `etablir_recu` gives the figures of the yearly receipt, not the official form, and only if the statutes' file
  says that the association may issue them.

Every action happens as a whole or not at all. What happened is a chain of entries which holds codes, never names: names stay in the
registers, where they can be erased while the accounts remain. `ecrire` saves it in a folder; keep it in `donnees/`, which git ignores.

## Limits

- The statutes given are an example to replace by yours, and no lawyer has read this. A change of statutes voted by the
  meeting does not change the file: someone does.
- Nothing is sent: no notice, no reminder, no declaration to the authorities. It says what is due.
- It is meant for a few hundred members: with 500, recording a payment takes about 0.02 s, more as the year goes on.
- Not here: signing, gifts in kind, employees, several associations in a federation.
