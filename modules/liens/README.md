# liens

What is not linked yet: engines that should read one another, results that no page shows, institutions without money,
descriptions that one country has and the others lack.

```
python lancer.py liens              # the first lines of each family
python lancer.py liens moteurs      # one family in full
python lancer.py liens tout         # everything
```

Every run of the tests on GitHub writes the short list in its summary.

| Family | Where it comes from |
|---|---|
| `moteurs` | `attendus.toml`, checked against the code |
| `leviers` | measures of `hypotheses/leviers.toml` that a reform refuses; public revenue that the map's simulator leaves out |
| `pages` | imports of the screens, the map and the app; links between the pages |
| `carte` | levels that open no other, and what each level says is not published |
| `ecritures` | modules that write ledger entries that no engine and no screen reads |
| `institutions` | the packs: no flow of money, no power, no date or source |
| `pays` | the folders and rules of each country |
| `aveux` | limits already written in the READMEs of `modules/`, quoted |

## The links between engines

No program can guess what an engine ought to receive, so `attendus.toml` says it, one entry per link, with its reason and two
judgements from 1 to 3: how much the answer would change, how much work it takes.

- **To declare a link made**, add `preuve`: the file, the module it imports, the name. The tests fail when a proof stops being true.
- **A link made without being declared** shows at the end of the list, as something to revise. It fails nothing.
- **A new engine** goes in `moteurs`, with what it should receive.

## How far to trust it

- A proof says that the result is imported, not that it is used well, nor that it changes the answer.
- `effet` and `travail` are opinions. A link that was tried and left out says so in its reason.
- An institution without money is not always a gap: the Constitutional Council is paid through a budget line that names no one.
- `aveux` looks for a few English phrases. It misses limits said otherwise, and keeps some sentences that are no gap.
