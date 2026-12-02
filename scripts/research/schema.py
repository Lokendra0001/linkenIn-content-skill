"""Validate step documents against the JSON Schemas in schemas/."""

from __future__ import annotations

import json
from functools import lru_cache

from jsonschema import Draft202012Validator

from scripts.utils.run_paths import SKILL_ROOT

SCHEMAS_DIR = SKILL_ROOT / "schemas"
SCHEMA_PATH = SCHEMAS_DIR / "research.schema.json"


@lru_cache(maxsize=None)
def _validator(schema_file: str, definition: str | None) -> Draft202012Validator:
    schema = json.loads((SCHEMAS_DIR / schema_file).read_text())
    if definition:
        schema = {"$schema": schema["$schema"], "$defs": schema["$defs"], "$ref": f"#/$defs/{definition}"}
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_document(doc, definition: str | None = None, schema_file: str = "research.schema.json") -> list[str]:
    """Errors for a document against a schema's root (definition=None) or a named $defs entry."""
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(_validator(schema_file, definition).iter_errors(doc),
                            key=lambda e: list(e.absolute_path))][:50]
