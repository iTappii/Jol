"""Route generation (SSOT §4): pure Python, no database and no network.

The API layer turns database rows into `PlaceInfo` / `TripInput`, calls `generate_plan` and stores
the result. Keeping this package free of SQLAlchemy and HTTP makes the algorithm unit-testable.
"""
