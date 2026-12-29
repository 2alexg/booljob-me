"""The localities seed: normalization, regions, and what real spellings resolve to."""

import pytest

from bool_api.locations import normalize_alias
from scripts.build_localities import (
    MIGRATION,
    assign_regions,
    build_aliases,
    load_localities,
    render,
)

LOCALITIES = load_localities()
CODES = {loc.code: loc for loc in LOCALITIES}
ALIASES, DROPPED = build_aliases(LOCALITIES)
REGIONS = assign_regions(LOCALITIES)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Tel  Aviv - Yafo ", "tel aviv yafo"),
        ("Be'er Sheva", "beer sheva"),
        ("Be’er Sheva", "beer sheva"),
        ("ת״א", "תא"),
        ('ת"א', "תא"),
        ("קריית גת", "קרית גת"),
        ("קרית-גת", "קרית גת"),
        ("פתח תקווה", "פתח תקוה"),
        ("הֶרְצְלִיָּה", "הרצליה"),
        ("Tël Avív", "tel aviv"),
        ("Kinneret (Moshava)", "kinneret moshava"),
        ("---", ""),
        ("", ""),
    ],
)
def test_normalize_alias(raw: str, expected: str) -> None:
    assert normalize_alias(raw) == expected


# CBS locality codes, written by hand.
@pytest.mark.parametrize(
    ("raw", "code"),
    [
        # Design doc "done when" cases.
        ("Herzliya", 6400),
        ("הרצליה", 6400),
        ("Herzliya Pituach", 6400),
        ("Tel Aviv-Yafo", 5000),
        ("ת״א", 5000),
        # Common spellings on job boards.
        ("Tel Aviv", 5000),
        ("Jerusalem", 3000),
        ("Haifa", 4000),
        ("Petah Tikva", 7900),
        ("Petach Tikva", 7900),
        ("פתח תקוה", 7900),
        ("Kfar Saba", 6900),
        ("Ra'anana", 8700),
        ("Beer Sheva", 9000),
        ("ראשל״צ", 8300),
        ("Bnei Brak", 6100),
        ("קרית גת", 2630),
        ("Yokneam", 240),
        ("נצרת עילית", 1061),
        ("Modiin", 1200),
        ("Safed", 8000),
        ("Eilat", 2600),
    ],
)
def test_spellings_resolve(raw: str, code: int) -> None:
    assert ALIASES[normalize_alias(raw)] == code


@pytest.mark.parametrize("raw", ["Israel", "ישראל", "Remote", "מרכז", "Center", "North", "צפון"])
def test_non_localities_do_not_resolve(raw: str) -> None:
    assert normalize_alias(raw) not in ALIASES


def test_every_official_name_resolves_to_its_own_locality() -> None:
    wrong = [
        (loc.name_he, name)
        for loc in LOCALITIES
        for name in (loc.name_he, loc.name_en)
        if ALIASES.get(normalize_alias(name)) != loc.code
    ]
    # Two villages 'Zohar' are far apart, so their English name is left out.
    assert sorted(wrong) == [("זוהר", "Zohar"), ("צוחר", "Zohar")]
    assert DROPPED == {"zohar": ["צוחר", "זוהר"]}


def test_aliases_are_already_normalized() -> None:
    assert [a for a in ALIASES if normalize_alias(a) != a] == []


@pytest.mark.parametrize(
    ("code", "region"),
    [
        (5000, "center"),
        (7900, "center"),
        (6400, "sharon"),
        (7400, "sharon"),
        (6500, "sharon"),
        (1247, "sharon"),
        (8300, "shfela"),
        (1200, "shfela"),
        (3000, "jerusalem"),
        (4000, "haifa"),
        (2710, "haifa"),
        (7300, "north"),
        (70, "south"),
        (2600, "south"),
        (3570, "judea_samaria"),
    ],
)
def test_regions(code: int, region: str) -> None:
    assert REGIONS[code] == region


def test_every_region_is_large_enough_to_stay_anonymous() -> None:
    residents: dict[str, int] = {}
    for loc in LOCALITIES:
        residents[REGIONS[loc.code]] = residents.get(REGIONS[loc.code], 0) + loc.population
    assert len(residents) == 8
    assert min(residents.values()) > 400_000


def test_migration_matches_its_inputs() -> None:
    assert MIGRATION.read_text(encoding="utf-8") == render()
