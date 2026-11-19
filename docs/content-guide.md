# Content guide: the ~150 places (phase 1)

Goal: ~150 places in Almaty and the excursions, each **complete** (all editorial fields) and
**published**. Only published places reach the app.

## 1. Load candidates

```bash
docker compose exec api python -m app.cli seed-dishes          # 9 dishes, RU + EN
docker compose exec api python -m app.cli import-osm seed      # curated core (data/places_seed.yaml)
docker compose exec api python -m app.cli import-osm discover  # drafts from OSM to choose from
```

Imports never overwrite what you edited: they only fill empty fields. Unresolved seed entries are
listed at the end — fix their `match`/`near` in `places_seed.yaml` or set `osm: way/<id>`.

## 2. Edit in the admin (`/admin` → Content → Places)

| Field | How to fill |
|---|---|
| Name EN / RU | as a tourist would search for it |
| Description EN / RU | 2–4 sentences: what it is, why go, one practical tip |
| Category, weather type | indoor / outdoor / mixed drives the weather logic (SSOT §5) |
| Segment | economy / mid / premium (SSOT §4) |
| Avg check, entry price | ₸ per person; entry 0 = free |
| Opening hours | OSM syntax: `Mo-Fr 09:00-18:00; Sa,Su 10:00-16:00`, `Tu-Su 10:00-19:00; Mo off`, `24/7` |
| Visit duration | minutes a typical visit takes |
| Altitude, remoteness | altitude for mountain places; remoteness 0 (city) … 1 (far from roads). **Altitude decides which weather the place is judged by** (phase 4): the forecast is read per grid square and 400 m altitude band, so Medeu (~1700 m) and Shymbulak (~2300 m) get their own forecast, not the city's. A mountain place without an altitude is treated as the city. At 1500 m and above, or with the tag `mountains`, the card shows mountain safety warnings |
| Day trip | ticked for Charyn, Kolsai, Kaindy, Issyk — takes a whole day |
| Tags | comma-separated: nature, city, food, history, nightlife, quiet, mountains, views, culture, shopping, family, sport, religion. Special tags drive the route generator: `top` puts the place into the "Top Almaty" route, `overnight` marks day trips that need a night away (Kolsai, Kaindy), `rink` gives the place the ice-rink weather table (frost is good, heat and storm close it: Medeu) |
| Photos | one per line: an S3 key like `places/medeu-1.jpg` (upload in MinIO console, bucket `jol`) or a full URL you have rights to |
| Dishes | for restaurants and cafés: which of the onboarding dishes they serve |

The list column **completeness** shows how many fields are missing (hover for names).

## 3. Check progress

```bash
docker compose exec api python -m app.cli places-report
```

It also flags food places whose segment disagrees with their average check under the SSOT §4
thresholds — if many disagree, the thresholds (not the places) probably need changing in the SSOT.
