"""MapLibre style for our Protomaps (OSM) vector tiles, in the JoL "warm guide" palette.

Layer and field names follow the Protomaps basemap schema (v4): earth, landcover, landuse,
water, roads, buildings, boundaries, places, pois; names in `name`, `name:en`, `name:ru`.
"""

from app.core.config import Settings
from app.models.enums import Language

BG = "#FBF4E8"
TEXT = "#2B2118"
TEXT_2 = "#6B5A4A"
LINE = "#E6D8BF"
SAND = "#EBDDC3"
OLIVE_SOFT = "#DCE6D3"
WATER = "#BFD8DC"
ROAD_MAJOR = "#FFFFFF"
ROAD_HIGHWAY = "#F6DDD0"

FONT_REGULAR = ["Noto Sans Regular"]
FONT_MEDIUM = ["Noto Sans Medium"]


def _name(lang: Language) -> list:
    return ["coalesce", ["get", f"name:{lang.value}"], ["get", "name:en"], ["get", "name"]]


def build_style(settings: Settings, lang: Language) -> dict:
    tiles = (
        f"{settings.tiles_public_url.rstrip('/')}/{settings.tiles_archive}/{{z}}/{{x}}/{{y}}.mvt"
    )
    name = _name(lang)
    src = "protomaps"

    def fill(layer_id: str, source_layer: str, color: str, flt: list | None = None,
             minzoom: int = 0, opacity: float = 1) -> dict:
        layer = {
            "id": layer_id, "type": "fill", "source": src, "source-layer": source_layer,
            "minzoom": minzoom, "paint": {"fill-color": color, "fill-opacity": opacity},
        }
        if flt:
            layer["filter"] = flt
        return layer

    def road(layer_id: str, kinds: list[str], color: str, widths: list, minzoom: int = 0) -> dict:
        return {
            "id": layer_id, "type": "line", "source": src, "source-layer": "roads",
            "minzoom": minzoom,
            "filter": ["in", ["get", "kind"], ["literal", kinds]],
            "layout": {"line-cap": "round", "line-join": "round"},
            "paint": {
                "line-color": color,
                "line-width": ["interpolate", ["exponential", 1.6], ["zoom"], *widths],
            },
        }

    layers = [
        {"id": "background", "type": "background", "paint": {"background-color": SAND}},
        fill("earth", "earth", BG),
        fill("landcover-forest", "landcover", OLIVE_SOFT,
             ["in", ["get", "kind"], ["literal", ["forest", "grassland", "farmland"]]],
             opacity=0.6),
        fill("landuse-park", "landuse", OLIVE_SOFT,
             ["in", ["get", "kind"], ["literal", [
                 "park", "forest", "wood", "nature_reserve", "national_park", "grass",
                 "garden", "meadow", "scrub", "golf_course", "cemetery"]]]),
        fill("landuse-urban", "landuse", "#F3E8D4",
             ["in", ["get", "kind"], ["literal", [
                 "residential", "commercial", "retail", "industrial", "school", "university",
                 "hospital"]]], opacity=0.7),
        fill("landuse-glacier", "landuse", "#FFFFFF",
             ["in", ["get", "kind"], ["literal", ["glacier", "bare_rock", "scree"]]],
             opacity=0.5),
        fill("water", "water", WATER),
        {
            "id": "boundaries", "type": "line", "source": src, "source-layer": "boundaries",
            "paint": {"line-color": TEXT_2, "line-opacity": 0.4, "line-dasharray": [3, 2],
                      "line-width": 1},
        },
        road("roads-path", ["path"], LINE, [14, 0.5, 18, 2], minzoom=14),
        road("roads-minor", ["minor_road", "other"], ROAD_MAJOR, [12, 0.5, 18, 10], minzoom=12),
        road("roads-major", ["major_road"], ROAD_MAJOR, [7, 0.6, 18, 16]),
        road("roads-highway", ["highway"], ROAD_HIGHWAY, [5, 0.8, 18, 20]),
        fill("buildings", "buildings", LINE, minzoom=14, opacity=0.8),
        {
            "id": "roads-label", "type": "symbol", "source": src, "source-layer": "roads",
            "minzoom": 14,
            "filter": ["in", ["get", "kind"], ["literal", ["major_road", "minor_road", "highway"]]],
            "layout": {"symbol-placement": "line", "text-field": name, "text-font": FONT_REGULAR,
                       "text-size": 12},
            "paint": {"text-color": TEXT_2, "text-halo-color": BG, "text-halo-width": 1.5},
        },
        {
            "id": "water-label", "type": "symbol", "source": src, "source-layer": "water",
            "minzoom": 11, "filter": ["has", "name"],
            "layout": {"text-field": name, "text-font": FONT_REGULAR, "text-size": 12},
            "paint": {"text-color": "#4F7B83", "text-halo-color": BG, "text-halo-width": 1.2},
        },
        {
            "id": "peaks", "type": "symbol", "source": src, "source-layer": "pois",
            "minzoom": 11, "filter": ["==", ["get", "kind"], "peak"],
            "layout": {
                "text-field": ["format", "▲ ", {}, name, {}],
                "text-font": FONT_REGULAR, "text-size": 11,
            },
            "paint": {"text-color": TEXT_2, "text-halo-color": BG, "text-halo-width": 1.2},
        },
        {
            "id": "places-neighbourhood", "type": "symbol", "source": src, "source-layer": "places",
            "minzoom": 12, "filter": ["==", ["get", "kind"], "neighbourhood"],
            "layout": {"text-field": name, "text-font": FONT_REGULAR, "text-size": 12,
                       "text-transform": "uppercase", "text-letter-spacing": 0.08},
            "paint": {"text-color": TEXT_2, "text-halo-color": BG, "text-halo-width": 1.5},
        },
        {
            "id": "places-locality", "type": "symbol", "source": src, "source-layer": "places",
            "filter": ["==", ["get", "kind"], "locality"],
            "layout": {
                "text-field": name, "text-font": FONT_MEDIUM,
                "text-size": ["interpolate", ["linear"], ["zoom"], 6, 11, 12, 16],
            },
            "paint": {"text-color": TEXT, "text-halo-color": BG, "text-halo-width": 2},
        },
    ]
    return {
        "version": 8,
        "name": f"JoL warm ({lang.value})",
        "glyphs": settings.map_glyphs_url,
        "sources": {
            src: {
                "type": "vector",
                "tiles": [tiles],
                "minzoom": 0,
                "maxzoom": 15,
                "attribution": "© OpenStreetMap contributors, Protomaps",
            }
        },
        "layers": layers,
    }
