"""Model registry for the component-only OpenAPI document (ADR-013)."""

from pydantic.json_schema import models_json_schema

from .common import Money, PageQuery, Problem


def openapi_document() -> dict:
    _, schema = models_json_schema(
        [(Money, "serialization"), (PageQuery, "validation"), (Problem, "serialization")],
        ref_template="#/components/schemas/{model}",
    )
    return {
        "openapi": "3.1.0",
        "info": {"title": "KINO HTTP contracts", "version": "1.0.0"},
        "paths": {},
        "components": {"schemas": schema["$defs"]},
    }
