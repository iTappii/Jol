"""A small invented Almaty for the generator tests: coordinates are close to the real ones, but
nothing depends on them being exact."""

from datetime import date

from app.domain.hours import try_parse
from app.domain.trip.config import get_route_config
from app.domain.trip.types import DayWeather, PlaceInfo, Point, TripInput
from app.domain.trip.weather import climate_normal

CFG = get_route_config()
_next_id = iter(range(1, 10_000))


def place(name, lat, lon, category, weather, segment="mid", tags=(), hours="09:00-20:00",
          rating=4.0, entry=0, check=None, visit=60, day_trip=False, dishes=(), altitude=None):
    return PlaceInfo(
        id=next(_next_id), name_en=name, name_ru=name + " (ru)", point=Point(lat, lon),
        category=category, weather_type=weather, segment=segment, tags=frozenset(tags),
        avg_check_kzt=check, entry_price_kzt=entry, hours=try_parse(hours), visit_min=visit,
        rating=rating, is_day_trip=day_trip, dish_ids=frozenset(dishes), altitude_m=altitude,
    )


def almaty() -> dict[str, PlaceInfo]:
    P = {}

    def add(key, *a, **k):
        P[key] = place(key, *a, **k)

    # mountains (outdoor)
    add("medeu", 43.157, 77.058, "activity", "outdoor", tags=["mountains", "sport", "top"],
        rating=4.8, entry=3000, visit=120, hours="24/7", altitude=1700)
    add("shymbulak", 43.128, 77.081, "ski_resort", "outdoor", segment="premium",
        tags=["mountains", "nature", "views", "top"], rating=4.7, entry=8000, visit=180,
        hours="09:00-18:00", altitude=2260)
    add("kok-tobe", 43.233, 76.977, "viewpoint", "outdoor", tags=["views", "city", "top"],
        rating=4.5, entry=2500, hours="10:00-23:00", altitude=1100)
    add("big-lake", 43.051, 76.985, "nature", "outdoor", segment="economy",
        tags=["nature", "mountains", "quiet"], rating=4.6, visit=120, hours="24/7",
        altitude=2500)
    # city outdoor
    add("panfilov", 43.2588, 76.9528, "park", "outdoor", segment="economy",
        tags=["city", "history"], rating=4.4, hours="24/7")
    add("ascension", 43.2587, 76.9538, "religious", "mixed", segment="economy",
        tags=["history", "religion", "culture"], rating=4.6, hours="07:00-19:00")
    add("republic-sq", 43.2380, 76.9450, "monument", "outdoor", segment="economy",
        tags=["city", "history"], rating=4.2, hours="24/7")
    add("first-pres-park", 43.2200, 76.9550, "park", "outdoor", segment="economy",
        tags=["nature", "city", "family"], rating=4.3, hours="24/7")
    add("green-bazaar", 43.2615, 76.9560, "market", "mixed", segment="economy",
        tags=["city", "food", "shopping"], rating=4.4, hours="08:00-19:00")
    # indoor
    add("museum-art", 43.2517, 76.9468, "museum", "indoor", segment="economy",
        tags=["culture", "history"], rating=4.5, entry=1500, hours="Mo off; Tu-Su 10:00-18:00")
    add("museum-central", 43.2340, 76.9550, "museum", "indoor", segment="economy",
        tags=["history", "culture"], rating=4.7, entry=2000, hours="10:00-18:00")
    add("opera", 43.2575, 76.9395, "theatre", "indoor", segment="mid", tags=["culture", "city"],
        rating=4.7, entry=6000, visit=150, hours="Tu-Su 10:00-21:00")
    add("mega", 43.2030, 76.8930, "mall", "indoor", tags=["shopping", "city", "family"],
        rating=4.2, hours="10:00-22:00")
    add("dostyk-plaza", 43.2330, 76.9560, "mall", "indoor", segment="premium",
        tags=["shopping", "city"], rating=4.3, hours="10:00-22:00")
    add("aquarium", 43.2290, 76.9300, "attraction", "indoor", tags=["family"], rating=3.9,
        entry=3500, hours="10:00-20:00")
    # excursions
    add("charyn", 43.355, 79.080, "nature", "outdoor", segment="mid",
        tags=["nature", "quiet", "views"], rating=4.8, entry=1500, visit=180, hours="24/7",
        day_trip=True, altitude=600)
    add("kolsai", 42.941, 78.326, "nature", "outdoor", segment="mid",
        tags=["nature", "mountains", "quiet", "overnight"], rating=4.8, visit=180, hours="24/7",
        day_trip=True, altitude=1800)
    # food
    add("navat", 43.2370, 76.9510, "restaurant", "indoor", segment="mid", check=7000,
        rating=4.6, hours="10:00-23:00", dishes=[1, 2])  # 1 = beshbarmak, 2 = plov
    add("plov-house", 43.2450, 76.9300, "restaurant", "indoor", segment="economy", check=3000,
        rating=4.3, hours="10:00-22:00", dishes=[2])
    add("lagman-cafe", 43.2500, 76.9500, "cafe", "indoor", segment="economy", check=2500,
        rating=4.1, hours="09:00-21:00", dishes=[3])  # 3 = lagman
    add("fine-dining", 43.2400, 76.9480, "restaurant", "indoor", segment="premium", check=18000,
        rating=4.8, hours="12:00-23:00")
    add("evening-grill", 43.2420, 76.9440, "restaurant", "indoor", segment="mid", check=8000,
        rating=4.4, hours="17:00-24:00", dishes=[4])  # opens only for dinner
    add("kok-cafe", 43.2340, 76.9760, "cafe", "indoor", segment="mid", check=5000, rating=4.0,
        hours="10:00-22:00")
    add("coffee", 43.2560, 76.9500, "cafe", "indoor", segment="economy", check=1800, rating=4.2,
        hours="08:00-22:00")
    add("bar", 43.2410, 76.9460, "bar", "indoor", segment="mid", check=6000, rating=4.2,
        tags=["nightlife"], hours="18:00-02:00")
    add("shymbulak-cafe", 43.1285, 77.0805, "cafe", "indoor", segment="premium", check=9000,
        rating=4.1, hours="09:00-17:00")
    return P


def weather(*conditions: str) -> list[DayWeather]:
    """One DayWeather per condition name, built from typical numbers."""
    table = {
        "clear": dict(t_max=22, t_min=12, precip_prob=5, wind_ms=3),
        "cloudy": dict(t_max=18, t_min=9, precip_prob=35, wind_ms=4),
        "rain": dict(t_max=14, t_min=8, precip_prob=80, wind_ms=5),
        "heat": dict(t_max=36, t_min=22, precip_prob=0, wind_ms=2),
        "frost": dict(t_max=-12, t_min=-22, precip_prob=10, wind_ms=2),
        "storm": dict(t_max=20, t_min=12, precip_prob=90, wind_ms=15, code=95),
    }
    from app.domain.trip.types import Condition

    return [
        DayWeather(source="forecast", condition=Condition(c), **table[c]) for c in conditions
    ]


def trip(days=3, **kw) -> TripInput:
    kw.setdefault("start_date", date(2026, 6, 2))  # a Tuesday
    kw.setdefault("segment", "mid")
    return TripInput(days=days, **kw)


def climate_days(month: int, days: int) -> list[DayWeather]:
    return [climate_normal(CFG, month)] * days
