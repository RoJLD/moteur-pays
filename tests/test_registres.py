import json
from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import Champ, luhn
from modules.registres.exemple import derouler
from modules.registres.registres import ACTIVE, CLOSE, EFFACEE, Registres, lire_registres
from modules.registres.regles import ReglesRegistres, lire_regles_registres
from modules.reglement import Irregularite

DOSSIER = RACINE / "regles" / "registres"
FICHIERS = sorted(DOSSIER.glob("*.toml"))
J = date(2027, 1, 11)


def registres(nom="exemple-petite-institution"):
    return Registres(lire_regles_registres(DOSSIER / f"{nom}.toml"))


def personne(r, nom="Exemple", **options):
    return r.inscrire(J, "personnes", {"nom": nom, "prenom": "Lou"}, "s", **options)


def adresse(r, voie="3 rue des Tilleuls"):
    return r.inscrire(J, "adresses", {"voie": voie, "localite": "Exempleville", "pays": "FR"}, "s")


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    r = lire_regles_registres(chemin)
    assert {"personnes", "organisations", "adresses", "biens"} <= set(r.registres)
    assert r.registres["personnes"].personnel


def test_what_is_true_and_what_was_known_are_two_questions():
    r, codes = derouler()
    avril = date(2027, 4, 1)
    assert [x.vers for x in r.liens(codes["lou"], avril, "habite")] == [codes["place"]]
    assert [x.vers for x in r.liens(codes["lou"], avril, "habite", su_le=avril)] == [codes["rue"]]


def test_a_correction_does_not_undo_what_changed_since():
    r = registres()
    p = personne(r, "Exmple")
    r.changer(date(2027, 6, 1), p, {"nom": "Modèle"}, "s", "Mariage")
    r.changer(date(2027, 7, 1), p, {"nom": "Exemple"}, "s", "Faute de frappe", depuis=J)
    assert [v["nom"] for _, v in r.historique(p)] == ["Exemple", "Modèle"]
    assert r.lire(p, J, su_le=date(2027, 6, 30))["nom"] == "Exmple"
    r.changer(date(2027, 7, 2), p, {"contact": "x"}, "s", "Ajout")
    r.changer(date(2027, 7, 3), p, {"contact": ""}, "s", "Retrait")
    assert "contact" not in r.lire(p, date(2027, 7, 3))
    with pytest.raises(Irregularite, match="Nom d'usage"):
        r.changer(date(2027, 7, 3), p, {"nom": ""}, "s", "x")
    with pytest.raises(Irregularite, match="pas active"):
        r.changer(date(2027, 7, 3), p, {"nom": "A"}, "s", "x", depuis=date(2026, 1, 1))


def test_the_same_person_entered_twice_is_noticed():
    r = registres()
    p = personne(r, "Le Goff-Éxemple")
    with pytest.raises(Irregularite, match=p):
        personne(r, "LE GOFF EXEMPLE")
    assert personne(r, "le goff exemple", distincte=True) != p
    assert r.chercher("personnes", J, "goff-ex")[0] == p


def test_an_official_number_belongs_to_one_record_and_is_checked():
    r = registres("fr-association")
    siret = "732 829 320 00074".replace(" ", "")
    a = r.inscrire(J, "organisations", {"nom": "A", "siret": siret}, "s")
    b = r.inscrire(J, "organisations", {"nom": "B"}, "s")
    with pytest.raises(Irregularite, match=f"déjà porté par {a}"):
        r.changer(J, b, {"siret": siret}, "s", "x")
    with pytest.raises(Irregularite, match="faute de frappe"):
        r.changer(J, b, {"siret": siret[:-1] + "5"}, "s", "x")
    with pytest.raises(Irregularite, match="14 chiffres"):
        r.changer(J, b, {"siret": "732 829 320 00074"}, "s", "x")
    r.changer(J, a, {"siret": ""}, "s", "Numéro d'une autre", depuis=J)  # once corrected, its owner can have it
    r.changer(J, b, {"siret": siret}, "s", "x")


def test_check_digits():
    assert luhn("73282932000074") and not luhn("73282932000047") and not luhn("7328²")
    poste = Champ("s", "Siret", cle="luhn", cle_sauf=("356000000",))
    assert poste.erreur("35600000000011") is None


def test_links():
    r = registres()
    p, a, b = personne(r), adresse(r), adresse(r, "8 place du Marché")
    lien = r.lier(J, "habite", p, a, "s")
    with pytest.raises(Irregularite, match="un seul à la fois"):
        r.lier(J, "habite", p, b, "s")
    with pytest.raises(Irregularite, match="ne relie pas"):
        r.lier(J, "habite", a, p, "s")
    r.delier(date(2027, 3, 1), lien, "s", "Départ")
    r.lier(date(2027, 3, 1), "habite", p, b, "s")
    assert [x.vers for x in r.liens(p, date(2027, 2, 28))] == [a]
    assert [x.vers for x in r.liens(p, date(2027, 3, 1))] == [b]
    assert [x.de for x in r.liens(b, date(2027, 3, 1))] == [p]
    r.clore(date(2027, 4, 1), b, "s", "Immeuble démoli")
    assert r.liens(p, date(2027, 4, 1)) == []
    with pytest.raises(Irregularite, match="pas active"):
        r.lier(date(2027, 4, 2), "habite", p, b, "s")


def test_a_good_has_owners_with_shares():
    r = registres()
    bien = r.inscrire(J, "biens", {"nature": "terrain", "designation": "Jardin partagé"}, "s")
    for nom, part in (("A", 60), ("B", 40)):
        r.lier(J, "appartient", bien, personne(r, nom), "s", valeurs={"part": part})
    assert sum(x.valeurs["part"] for x in r.liens(bien, J, "appartient")) == 100


def test_a_record_is_kept_for_its_time_then_erased_with_its_links_and_the_journal_holds():
    r, codes = derouler()
    lou = codes["lou"]
    assert r.etat(lou, date(2027, 12, 30)) == ACTIVE and r.etat(lou, date(2027, 12, 31)) == CLOSE
    assert r.a_effacer(date(2030, 12, 30)) == [] and r.a_effacer(date(2030, 12, 31)) == [lou]
    with pytest.raises(Irregularite, match="30/12/2030"):
        r.effacer(date(2028, 1, 1), lou, "s")
    tete = r.tete
    r.effacer(date(2028, 1, 1), lou, "s", demande=True)
    tout = json.dumps([r.journal, r.contenus], ensure_ascii=False)
    assert "Lou" not in tout and "Déménagement" not in tout and codes["rue"] + '"' in tout
    assert r.etat(lou, date(2028, 1, 1)) == EFFACEE and r.verifier(tete) == []
    assert r.liens(codes["rue"], date(2027, 2, 1)) == [] and r.a_effacer(date(2031, 1, 1)) == []
    with pytest.raises(Irregularite, match="effacée"):
        r.lire(lou, J)


def test_an_open_record_is_not_erased():
    r = registres()
    with pytest.raises(Irregularite, match="Clore"):
        r.effacer(J, personne(r), "s", demande=True)


def test_the_seal_does_not_let_anyone_guess_a_name():
    r = registres()
    personne(r)
    personne(r, distincte=True)
    assert r.journal[0]["scelle"] != r.journal[1]["scelle"]


def test_what_is_kept_can_be_read_again(tmp_path):
    r, codes = derouler()
    chemin = tmp_path / "registres.json"
    r.ecrire(chemin)
    lus = lire_registres(chemin, r.regles)
    assert lus.journal == r.journal and lus.historique(codes["lou"]) == r.historique(codes["lou"])
    assert [f.name for f in tmp_path.iterdir()] == ["registres.json"]


def changer_un_contenu(brut):
    brut["contenus"]["4"]["valeurs"]["nom"] = "Autre"


def changer_une_ecriture(brut):
    brut["journal"][1]["auteur"] = "autre"


def cacher_un_contenu(brut):
    del brut["contenus"]["4"]


@pytest.mark.parametrize("fraude", [changer_un_contenu, changer_une_ecriture, cacher_un_contenu])
def test_a_change_behind_its_back_shows(tmp_path, fraude):
    r, _ = derouler()
    chemin = tmp_path / "registres.json"
    r.ecrire(chemin)
    brut = json.loads(chemin.read_text(encoding="utf-8"))
    fraude(brut)
    chemin.write_text(json.dumps(brut), encoding="utf-8")
    with pytest.raises(Irregularite, match="altérés"):
        lire_registres(chemin, r.regles)


def test_cutting_the_end_shows_with_the_published_fingerprint():
    r, _ = derouler()
    court = Registres(r.regles, r.journal[:-1], {k: v for k, v in r.contenus.items() if k < len(r.journal)})
    assert court.verifier() == [] and "coupée" in court.verifier(r.tete)[0]


CHAMP = {"code": "a", "nom": "A"}


@pytest.mark.parametrize(
    ("registre", "message"),
    [
        ({"personnel": True, "conservation": {"mois": 1}, "champs": [CHAMP]}, "why it is kept"),
        ({"personnel": True, "champs": [CHAMP | {"raison": "x"}]}, "how long"),
        ({"champs": [CHAMP], "uniques": ["b"]}, "unknown field b"),
        ({"champs": [CHAMP, CHAMP]}, "twice"),
        ({"champs": [CHAMP | {"type": "liste", "champs": [CHAMP]}]}, "a list belongs"),
        ({"champs": [CHAMP | {"cle": "md5"}]}, "unknown check"),
        ({"champs": [CHAMP | {"format": "x"}]}, "go together"),
    ],
)
def test_wrong_rules_are_refused(registre, message):
    with pytest.raises(ValueError, match=message):
        ReglesRegistres("x", "y", {"a": {"nom": "A"} | registre}, {})


def test_a_link_to_an_unknown_register_is_refused():
    with pytest.raises(ValueError, match="unknown register b"):
        ReglesRegistres("x", "y", {"a": {"nom": "A", "champs": [CHAMP]}}, {"l": {"nom": "L", "de": ["a"], "vers": ["b"]}})
