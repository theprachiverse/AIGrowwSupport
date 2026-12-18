"""Pydantic model -> strict JSON schema for `output_config.format` (additionalProperties: false everywhere)."""

from typing import Any

from pydantic import BaseModel, ConfigDict

# JSON-schema keywords the structured-output endpoint may reject. Length limits are enforced by validators instead.
_STRIP = {"minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "pattern", "default", "title",
          "examples", "exclusiveMinimum", "exclusiveMaximum", "format"}  # fmt: skip

# Keywords whose value is a mapping of NAMES to sub-schemas. The names are user data (a model field called `title` or
# `default` is legal), so they must never be filtered like keywords.
_NAME_MAPS = {"properties", "$defs", "definitions", "patternProperties"}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")  # -> additionalProperties: false in the schema


def _walk(node: Any) -> Any:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k in _STRIP:
                continue
            out[k] = (
                {name: _walk(sub) for name, sub in v.items()} if k in _NAME_MAPS and isinstance(v, dict) else _walk(v)
            )
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}))
        return out
    if isinstance(node, list):
        return [_walk(v) for v in node]
    return node


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = _walk(model.model_json_schema())
    for d in schema.get("$defs", {}).values():
        d.setdefault("additionalProperties", False)
    return schema
