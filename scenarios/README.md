# scenarios

One parameter file per trial, its hypothesis written before the run. Failed trials are kept.

`branches/` holds trials on the 38 branches: `nom`, `hypothese`, `pack`, an optional `annee`, then one section or more. Branch codes
are in `socle/branches.py`.

| Section | What it changes |
|---|---|
| `[demande]` | demand addressed to a branch, in millions of the national currency |
| `[prix_importations]` | import prices by product, `0.1` for 10 % dearer |
| `[taxe_carbone]` | `prix` per tonne, `gaz` (`GHG` or `CO2`), `menages`, `exonerees`, `frontieres` |
| `[reglages]` | `repercussion` (share of costs passed on, 1 by default), `tva` (0), `alignees` (home producers that charge the world price) |
