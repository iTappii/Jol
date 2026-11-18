"""OpenAPI schema tuned for swift-openapi-generator.

FastAPI/Pydantic describe `X | None` as `anyOf: [X, {type: null}]` and keep such fields in
`required`. The Swift generator turns that into awkward wrapper types. We rewrite each
nullable to plain `X` and drop it from `required`, so Swift sees an ordinary Optional.
"""

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

_NULL = {"type": "null"}


def _is_nullable(schema: Any) -> bool:
    return (
        isinstance(schema, dict)
        and isinstance(schema.get("anyOf"), list)
        and _NULL in schema["anyOf"]
    )


def _strip_null(schema: dict) -> dict:
    """{anyOf: [X, null], title, default} -> {**X, title} (single non-null branch only)."""
    rest = [s for s in schema["anyOf"] if s != _NULL]
    out = {k: v for k, v in schema.items() if k != "anyOf"}
    if out.get("default", "missing") is None:
        out.pop("default")
    if len(rest) == 1:
        out.update(rest[0])
    else:
        out["anyOf"] = rest
    return out


def simplify_nullable(node: Any) -> Any:
    if isinstance(node, list):
        return [simplify_nullable(n) for n in node]
    if not isinstance(node, dict):
        return node

    node = dict(node)
    props = node.get("properties")
    if isinstance(props, dict) and isinstance(node.get("required"), list):
        nullable = {name for name, s in props.items() if _is_nullable(s)}
        node["required"] = [r for r in node["required"] if r not in nullable]
        if not node["required"]:
            node.pop("required")

    if _is_nullable(node):
        node = _strip_null(node)

    # `$ref` with sibling keys (title, default) is legal in 3.1 but not every generator reads
    # it the same way; the referenced schema already carries everything Swift needs.
    if isinstance(node.get("$ref"), str) and len(node) > 1:
        return {"$ref": node["$ref"]}

    return {k: simplify_nullable(v) for k, v in node.items()}


def install_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict:
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        app.openapi_schema = simplify_nullable(schema)
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
