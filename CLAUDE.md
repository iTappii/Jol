# Jol

Before any work, read the product SSOT — it is the source of truth and overrides old code and docs:

@JOL_SSOT.md

- The code currently in this repo comes from the previous Jol project. Do not rely on its logic;
  only the map approach (OpenStreetMap + MapLibre) is carried over.
- No ORM. Raw, parameterized SQL on PostgreSQL; migrations are plain `.sql` files.
- When a product decision changes, update `JOL_SSOT.md` (including its decision log) first.
