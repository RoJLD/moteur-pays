# cooperative

A cooperative shop from day to day: members buy shares, the shop sells, and the meeting shares out the surplus. Members, offices,
meetings and accounts come from `institution/`. It has no screen in `app/`.

```
python lancer.py cooperative     # an invented shop, over a year
```

| File | What it does |
|---|---|
| `statuts.py` | reads the statutes, a file of `regles/cooperatives/` |
| `cooperative.py` | the review; shares, sales and the surplus are the pieces `parts`, `ventes` and `partage` of `institution/` |
| `exemple.py` | the invented year |

## What it takes care of

- **Shares.** Paid in full the day they are taken. More shares give no more votes.
- **Leaving.** Shares are given back at the price paid, less a part of the losses that the reserves do not absorb. A refund waits when it
  would take the capital below its floor.
- **Sales.** To a member, whose purchases count, or to another customer. `a_faire` warns when too much is sold to others.
- **The surplus.** `repartir` makes good past losses, fills the reserve, then pays interest on shares and dividends on purchases. The rest
  stays in the cooperative. It refuses a rate above the ceiling, and dividends on what other customers brought in. The members vote on
  the exact amounts sent with the notice.

## Limits

- The statutes are an example, and no lawyer or accountant has read this. The law was read in a version of November 2016, because
  Légifrance refuses automatic reading: check what changed since.
- The legal ceiling on interest changes every year and is not read here. The example's 3 % is its own choice.
- The day a refund is due, and how losses fall on whoever leaves, are for the statutes: this is our reading of article 18.
- No VAT, no stock count, no corporate tax, no tax on interest paid. Without them the surplus shown is not the real one.
- It fits a cooperative of consumers. One of workers shares by work done, with other rules.
- The legal form (SA, SAS, SARL) adds rules of its own, such as who runs it and when an auditor is needed. None is here.
- What each member buys is personal data. Enter totals, by month or quarter, rather than each receipt.
