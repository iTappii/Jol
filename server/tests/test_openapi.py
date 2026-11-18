import json
from pathlib import Path

from app.api.openapi import simplify_nullable
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
COMMITTED = REPO_ROOT / "openapi" / "openapi.json"


def test_simplify_nullable_rewrites_anyof_and_required():
    schema = {
        "type": "object",
        "properties": {
            "a": {"type": "string"},
            "b": {"anyOf": [{"type": "integer"}, {"type": "null"}], "title": "B", "default": None},
            "c": {"anyOf": [{"$ref": "#/components/schemas/X"}, {"type": "null"}]},
        },
        "required": ["a", "b", "c"],
    }
    out = simplify_nullable(schema)
    assert out["required"] == ["a"]
    assert out["properties"]["b"] == {"type": "integer", "title": "B"}
    assert out["properties"]["c"] == {"$ref": "#/components/schemas/X"}


def test_ref_siblings_are_dropped():
    param = {"name": "lang", "schema": {"$ref": "#/components/schemas/Language", "default": "en"}}
    assert simplify_nullable(param)["schema"] == {"$ref": "#/components/schemas/Language"}


def test_schema_has_no_null_branches():
    text = json.dumps(app.openapi())
    assert '{"type": "null"}' not in text


def test_operation_ids_are_route_names():
    paths = app.openapi()["paths"]
    assert paths["/health"]["get"]["operationId"] == "getHealth"
    assert paths["/v1/places"]["get"]["operationId"] == "listPlaces"
    assert paths["/v1/places/{place_id}"]["get"]["operationId"] == "getPlace"
    assert "/v1/map/style.json" not in paths


def test_committed_schema_is_up_to_date():
    """The Swift client is generated from openapi/openapi.json — it must match the server.

    Fix with: python -m app.cli export-openapi ../openapi/openapi.json (then sync-openapi.sh).
    """
    current = json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    assert COMMITTED.exists(), "openapi/openapi.json missing"
    assert COMMITTED.read_text() == current, "openapi/openapi.json is stale"
