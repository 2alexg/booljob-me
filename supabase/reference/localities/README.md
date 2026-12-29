# Localities reference data

Inputs for the localities seed (S1-09). `api/scripts/build_localities.py` turns
them into a SQL migration.

| File | What it is |
| :-- | :-- |
| `cbs_localities_2023.csv` | Trimmed snapshot of the CBS localities file. Do not edit; refresh with `--fetch` |
| `regions.csv` | Product regions |
| `region_rules.csv` | CBS area → region. The most specific rule wins: `locality`, then `natural_area`, then `sub_district` |
| `aliases.csv` | Hand-written spellings per locality, separated by `\|`. They win over generated ones |

**Source:** Israel Central Bureau of Statistics, "יישובים בישראל – קובצי יישובים",
2023 edition, from [data.gov.il](https://data.gov.il/dataset/localities-in-israel)
(open licence). Points are the CBS coordinates (Israeli TM grid, EPSG:2039),
converted to WGS 84 by PostGIS. No OpenStreetMap or Google data is used.

Only places with residents are included. Tribe entries, abandoned sites,
industrial zones and statistical areas in the CBS file are skipped.

## Changing the data

An applied migration must never be edited. After it has been merged, write a new one:

```bash
pnpm supabase migration new localities_update   # repo root
cd api && uv run python -m scripts.build_localities --out ../supabase/migrations/<new file>
```

Then point `MIGRATION` in the script at the new file. The SQL upserts, and drops
aliases that are no longer in the inputs. It never deletes localities.
