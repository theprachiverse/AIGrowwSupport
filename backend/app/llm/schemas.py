"""Pydantic model -> strict JSON schema for `output_config.format` (additionalProperties: false everywhere)."""

from typing import Any

from pydantic import BaseModel, ConfigDict

# JSON-schema keywords the structured-output endpoint may reject. Length limits are enforced by validators instead.
_STRIP = {"minLength", "maxLength", "minItems", "maxItems", "minimum", "maximum", "pattern", "default", "title",
          "examples", "exclusiveMinimum", "exclusiveMaximum", "format"}  # fmt: skip


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")  # -> additionalProperties: false in the schema


def _walk(node: Any) -> Any:
    if isinstance(node, dict):
        out = {k: _walk(v) for k, v in node.items() if k not in _STRIP or k == "properties"}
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
