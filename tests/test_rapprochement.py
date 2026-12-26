from packs.format import ICI, lire_pack
from packs.rapprochement import rapprocher


def test_every_level_of_france_is_set_beside_its_accounts():
    fr = lire_pack(ICI / "fr")
    lignes = rapprocher(fr, (ICI / "fr" / "rapprochement.toml").read_text(encoding="utf-8"))
    assert {x.secteur for x in lignes} == {"S1311", "S1313", "S1314"}
    for x in lignes:
        # The books read so far hold less than the whole level, and the reasons say what is missing.
        assert 0.5 * x.comptes < x.budgets < x.comptes and x.raisons, x
