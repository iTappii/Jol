from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.schemas import AppConfig, CurrencyRate, OfflineRegion
from app.core.config import get_settings
from app.map.style import build_style
from app.models.enums import Currency, Language

router = APIRouter(tags=["config"])

#: Areas cached on the device for use without network (SSOT §10): the city with the
#: mountains (Medeu, Shymbulak, BAO) in detail, the long excursions as an overview.
OFFLINE_REGIONS = [
    OfflineRegion(id="almaty", min_lat=42.98, min_lon=76.70, max_lat=43.42, max_lon=77.20,
                  min_zoom=9, max_zoom=15),
    OfflineRegion(id="excursions", min_lat=42.80, min_lon=76.70, max_lat=43.60, max_lon=79.40,
                  min_zoom=7, max_zoom=11),
]


@router.get("/config", name="getAppConfig", response_model=AppConfig)
def get_app_config() -> AppConfig:
    """Everything the app needs before showing the map."""
    s = get_settings()
    return AppConfig(
        style_url=f"{s.api_public_url.rstrip('/')}/v1/map/style.json",
        map_center_lat=43.2389,
        map_center_lon=76.9455,
        map_zoom=11.5,
        offline_regions=OFFLINE_REGIONS,
        currency_rates=[
            CurrencyRate(currency=Currency.KZT, kzt_per_unit=1.0),
            CurrencyRate(currency=Currency.USD, kzt_per_unit=s.kzt_per_usd),
            CurrencyRate(currency=Currency.EUR, kzt_per_unit=s.kzt_per_eur),
            CurrencyRate(currency=Currency.RUB, kzt_per_unit=s.kzt_per_rub),
        ],
    )


@router.get("/map/style.json", include_in_schema=False)
def get_map_style(lang: Language = Language.en) -> JSONResponse:
    return JSONResponse(
        build_style(get_settings(), lang), headers={"Cache-Control": "public, max-age=3600"}
    )
