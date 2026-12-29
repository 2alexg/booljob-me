-- The localities seed (S1-09). Run with: pnpm supabase test db
begin;
create extension if not exists pgtap with schema extensions;
select * from no_plan();

select is((select count(*) from public.regions), 8::bigint, 'eight regions');
select is((select count(*) from public.localities), 1221::bigint, 'all populated localities');
select is(
  (select count(*) from public.localities
   where region_code is null or location is null or location_source is distinct from 'gov'
      or name_en is null or name_en = ''),
  0::bigint, 'every locality has a region, a government point and an English name');
select is(
  (select count(*) from public.localities l
   where not exists (select 1 from public.locality_aliases a where a.locality_id = l.id)),
  0::bigint, 'every locality has an alias');

-- Aliases are stored normalized (bool_api.locations.normalize_alias).
select is(
  (select l.name_en from public.locality_aliases a join public.localities l on l.id = a.locality_id
   where a.alias_normalized = v.alias),
  v.expected, v.alias)
from (values
  ('herzliya', 'Herzliyya'),
  ('הרצליה', 'Herzliyya'),
  ('herzliya pituach', 'Herzliyya'),
  ('tel aviv yafo', 'Tel Aviv-Yafo'),
  ('תא', 'Tel Aviv-Yafo')
) as v (alias, expected);

-- Independent WGS 84 points: catches swapped axes and a wrong grid conversion.
select ok(
  (select extensions.st_dwithin(
     l.location,
     extensions.st_setsrid(extensions.st_makepoint(v.lon, v.lat), 4326)::extensions.geography,
     5000)
   from public.localities l where l.id = v.id),
  v.name || ' is where it should be')
from (values
  (5000, 'Tel Aviv', 34.78, 32.08),
  (3000, 'Jerusalem', 35.21, 31.78),
  (4000, 'Haifa', 34.99, 32.80),
  (2600, 'Eilat', 34.95, 29.56),
  (2800, 'Kiryat Shmona', 35.57, 33.21)
) as v (id, name, lon, lat);

select is(
  (select count(*) from public.localities
   where not extensions.st_intersects(
     location, extensions.st_makeenvelope(34.2, 29.4, 35.95, 33.4, 4326)::extensions.geography)),
  0::bigint, 'every point is inside the country''s bounding box');

select * from finish();
rollback;
