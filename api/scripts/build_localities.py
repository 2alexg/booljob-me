"""Build the localities seed migration from supabase/reference/localities/.

uv run python -m scripts.build_localities            # rewrite MIGRATION
uv run python -m scripts.build_localities --report   # also list dropped aliases
uv run python -m scripts.build_localities --fetch    # refresh the CBS snapshot first
"""

import argparse
import csv
import itertools
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import httpx

from bool_api.locations import normalize_alias

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "supabase/reference/localities"
SNAPSHOT = DATA / "cbs_localities_2023.csv"
MIGRATION = REPO / "supabase/migrations/20261229100000_localities_seed.sql"

API = "https://data.gov.il/api/3/action/datastore_search"
RESOURCE = "d47a54ff-87f0-44b3-b33a-f284c0c38e5a"
CBS_FIELDS = {
    "code": "סמל יישוב",
    "name_he": "שם יישוב",
    "name_en": "שם יישוב באנגלית",
    "district": "שם מחוז",
    "sub_district": "סמל נפה",
    "natural_area": "אזור טבעי",
    "population": "סך הכל אוכלוסייה 2023 - ארעי",
    "itm": "קואורדינטות",
}
# Two places sharing a name this close together are one place to a job seeker.
SAME_PLACE_METERS = 5000


@dataclass(frozen=True)
class Locality:
    code: int
    name_he: str
    name_en: str
    district: str
    sub_district: str
    natural_area: str
    population: int
    easting: int
    northing: int


def fetch() -> None:
    response = httpx.get(API, params={"resource_id": RESOURCE, "limit": 5000}, timeout=60)
    response.raise_for_status()
    result = response.json()["result"]
    records = result["records"]
    if len(records) != result["total"]:
        raise RuntimeError(f"got {len(records)} of {result['total']} records")
    rows = [
        {k: str(r[f] if r[f] is not None else "").strip() for k, f in CBS_FIELDS.items()}
        for r in records
        if r[CBS_FIELDS["population"]]
    ]
    rows.sort(key=lambda r: int(r["code"]))
    with SNAPSHOT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(CBS_FIELDS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read(name: str) -> list[dict[str, str]]:
    with (DATA / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _clean(name: str) -> str:
    """CBS marks some names with an asterisk and has stray spaces around hyphens."""
    return re.sub(r"\s*-\s*", "-", " ".join(name.replace("*", "").split()))


def load_localities() -> list[Locality]:
    out = []
    for r in _read(SNAPSHOT.name):
        if len(r["itm"]) != 12:
            raise ValueError(f"unexpected coordinates for {r['name_he']}: {r['itm']}")
        out.append(
            Locality(
                code=int(r["code"]),
                name_he=_clean(r["name_he"]),
                name_en=_clean(r["name_en"]),
                district=r["district"],
                sub_district=r["sub_district"],
                natural_area=r["natural_area"],
                population=int(r["population"]),
                easting=int(r["itm"][:6]),
                northing=int(r["itm"][6:]),
            )
        )
    return out


def assign_regions(localities: list[Locality]) -> dict[int, str]:
    known = {r["code"] for r in _read("regions.csv")}
    rules: dict[tuple[str, str], str] = {}
    for r in _read("region_rules.csv"):
        value = normalize_alias(r["value"]) if r["match"] == "locality" else r["value"]
        if r["region"] not in known:
            raise ValueError(f"unknown region {r['region']}")
        rules[(r["match"], value)] = r["region"]
    used = set()
    out = {}
    for loc in localities:
        for key in (
            ("locality", normalize_alias(loc.name_he)),
            ("natural_area", loc.natural_area),
            ("sub_district", loc.sub_district),
        ):
            if key in rules:
                out[loc.code] = rules[key]
                used.add(key)
                break
        else:
            raise ValueError(f"no region rule for {loc.name_he}")
    if unused := set(rules) - used:
        raise ValueError(f"region rules that match nothing: {sorted(unused)}")
    return out


# CBS transliteration → spellings people use. Each may or may not apply.
_EN_RULES: list[tuple[str, str]] = [
    (r"\bqiryat\b", "kiryat"),
    (r"\bkefar\b", "kfar"),
    (r"\bkafar\b", "kafr"),
    (r"\bbet\b", "beit"),
    (r"\ben\b", "ein"),
    (r"\bbene\b", "bnei"),
    (r"\bganne\b", "ganei"),
    (r"\bmizpe\b", "mitzpe"),
    (r"\bmaale\b", "maaleh"),
    (r"\bshe(?=[flmr])", "sh"),
    (r"\bge(?=l)", "g"),
    (r"q", "k"),
    (r"kh", "ch"),
    (r"iyy", "iy"),
    (r"iya\b", "ia"),
    (r"([bdfgklmnprstz])\1", r"\1"),
    (r"w", "v"),
]


def english_variants(name: str, name_he: str = "") -> set[str]:
    out = {normalize_alias(name)}
    if "צ" in name_he:
        out |= {re.sub(r"(?<!t)z", "tz", v) for v in out}
    for pattern, replacement in _EN_RULES:
        out |= {re.sub(pattern, replacement, v) for v in out}
    return out


def _distance(a: Locality, b: Locality) -> float:
    return math.hypot(a.easting - b.easting, a.northing - b.northing)


def build_aliases(localities: list[Locality]) -> tuple[dict[str, int], dict[str, list[str]]]:
    """Return (alias → locality code, dropped ambiguous alias → names)."""
    by_code = {loc.code: loc for loc in localities}
    by_name = {normalize_alias(loc.name_he): loc.code for loc in localities}
    manual: dict[str, set[int]] = defaultdict(set)
    official: dict[str, set[int]] = defaultdict(set)
    generated: dict[str, set[int]] = defaultdict(set)

    for r in _read("aliases.csv"):
        code = by_name.get(normalize_alias(r["locality"]))
        if code is None:
            raise ValueError(f"aliases.csv: no locality named {r['locality']}")
        for alias in r["aliases"].split("|"):
            manual[normalize_alias(alias)].add(code)
    if clash := {a: c for a, c in manual.items() if len(c) > 1 or not a}:
        raise ValueError(f"aliases.csv: empty or claimed by two localities: {clash}")

    for loc in localities:
        for name in (loc.name_he, loc.name_en):
            official[normalize_alias(name)].add(loc.code)
            # "מרחביה (קיבוץ)" is also known without the part in brackets.
            short = re.sub(r"\(.*?\)", " ", name)
            generated[normalize_alias(short)].add(loc.code)
        for name in (loc.name_en, re.sub(r"\(.*?\)", " ", loc.name_en)):
            for variant in english_variants(name, loc.name_he):
                generated[variant].add(loc.code)

    for alias, codes in manual.items():
        for code in official.get(alias, set()) - codes:
            if _distance(by_code[code], by_code[min(codes)]) > SAME_PLACE_METERS:
                raise ValueError(f"aliases.csv: {alias} is the official name of another locality")

    aliases: dict[str, int] = {}
    dropped: dict[str, list[str]] = {}
    for tier in (manual, official, generated):
        for alias, codes in tier.items():
            if not alias or alias in aliases or alias in dropped:
                continue
            places = sorted((by_code[c] for c in codes), key=lambda p: (-p.population, p.code))
            if all(
                _distance(a, b) <= SAME_PLACE_METERS for a, b in itertools.combinations(places, 2)
            ):
                aliases[alias] = places[0].code
            else:
                dropped[alias] = [p.name_he for p in places]
    return aliases, dropped


def _q(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def render() -> str:
    localities = load_localities()
    regions = assign_regions(localities)
    aliases, _ = build_aliases(localities)
    region_rows = ",\n".join(
        f"  ({_q(r['code'])}, {_q(r['name_he'])}, {_q(r['name_en'])})" for r in _read("regions.csv")
    )
    locality_rows = ",\n".join(
        f"  ({loc.code}, {_q(loc.name_he)}, {_q(loc.name_en)}, {_q(loc.district)}, "
        f"{_q(regions[loc.code])}, {loc.easting}, {loc.northing})"
        for loc in localities
    )
    alias_rows = ",\n".join(
        f"  ({_q(alias)}, {code})"
        for alias, code in sorted(aliases.items(), key=lambda kv: (kv[1], kv[0]))
    )
    # S608: trusted, checked-in inputs, and every string goes through _q.
    return f"""\
-- Localities, regions and spelling variants (design doc §5.C).
-- GENERATED by api/scripts/build_localities.py from supabase/reference/localities/.
-- Do not edit by hand. Source: Israel Central Bureau of Statistics, localities
-- file 2023 (data.gov.il). See the README there.

insert into public.regions (code, name_he, name_en) values
{region_rows}
on conflict (code) do update
  set name_he = excluded.name_he, name_en = excluded.name_en;

-- Points come in the Israeli TM grid (EPSG:2039) and are stored as WGS 84.
insert into public.localities
  (id, name_he, name_en, district, region_code, location, location_source)
select
  v.id, v.name_he, v.name_en, v.district, v.region_code,
  extensions.st_transform(
    extensions.st_setsrid(extensions.st_makepoint(v.easting, v.northing), 2039), 4326
  )::extensions.geography,
  'gov'
from (values
{locality_rows}
) as v (id, name_he, name_en, district, region_code, easting, northing)
on conflict (id) do update
  set name_he = excluded.name_he, name_en = excluded.name_en, district = excluded.district,
      region_code = excluded.region_code, location = excluded.location,
      location_source = excluded.location_source;

-- alias_normalized is the output of bool_api.locations.normalize_alias.
delete from public.locality_aliases;
insert into public.locality_aliases (alias_normalized, locality_id) values
{alias_rows};
"""  # noqa: S608


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--out", type=Path, default=MIGRATION)
    args = parser.parse_args()
    if args.fetch:
        fetch()
    args.out.write_text(render(), encoding="utf-8")
    aliases, dropped = build_aliases(load_localities())
    print(f"{args.out.name}: {len(aliases)} aliases, {len(dropped)} ambiguous ones dropped")
    if args.report:
        for alias, names in sorted(dropped.items()):
            print(f"  {alias}: {', '.join(names)}")


if __name__ == "__main__":
    main()
