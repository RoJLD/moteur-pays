# packs/fr

France, the first country pack: its data extracts, its coded legislation, its calibration. Each extract keeps its source,
licence, extraction date and digest. What is true of France only lives here.

| File | Holds |
|---|---|
| `extraits/` | the frozen extracts; `manifeste.json` gives source, licence, date and digest |
| `calibrage.toml` | the projection's starting assumptions, each with its source |
| `publies.toml` | figures read on the publishers' pages, used only to check the rest |

The extracts come from the ECB Data Portal, which redistributes the accounts compiled by Insee and Banque de France.
They are a stopgap until a data service collects these series: only `packs/bce.py` would change.
