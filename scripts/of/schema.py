"""Public JSON Schema subset used by the kernel artifacts (L0)."""
from __future__ import annotations

import functools
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from of.errors import die


PUBLIC_SCHEMA_FILES = (
    "order.schema.json",
    "state.schema.json",
    "packet.schema.json",
    "residual.schema.json",
    "residual.codex.schema.json",
    "session.schema.json",
    "wave-report.schema.json",
    "requirements.schema.json",
    "learning.schema.json",
)


SCHEMA_APPLICATORS = frozenset(
    {
        "type",
        "const",
        "enum",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
        "minItems",
        "uniqueItems",
        "items",
        "required",
        "additionalProperties",
        "properties",
        "patternProperties",
        "anyOf",
    }
)


SCHEMA_ANNOTATIONS = frozenset(
    {"$schema", "$id", "title", "description", "default"}
)


def _schema_types(value: Any) -> set[str]:
    kinds: set[str] = set()
    if value is None:
        kinds.add("null")
    if isinstance(value, bool):
        kinds.add("boolean")
    elif isinstance(value, int):
        kinds.update(("integer", "number"))
    elif isinstance(value, float):
        kinds.add("number")
    elif isinstance(value, str):
        kinds.add("string")
    elif isinstance(value, list):
        kinds.add("array")
    elif isinstance(value, dict):
        kinds.add("object")
    return kinds


class SchemaHomeHint:
    """Name the legal home when additionalProperties refuses a key.

    Reuses the same public-schema walk as validate_schema. Declared
    properties win; otherwise an additionalProperties:true descendant
    (residual.proposed_patch) is the open object. No new schema.
    """

    @staticmethod
    def index(
        schema: dict[str, Any], prefix: str
    ) -> tuple[dict[str, list[str]], list[str]]:
        declared: dict[str, list[str]] = {}
        open_paths: list[str] = []

        def walk(node: Any, path: str) -> None:
            if not isinstance(node, dict):
                return
            if node.get("additionalProperties") is True:
                open_paths.append(path)
            props = node.get("properties")
            if isinstance(props, dict):
                for key, child in props.items():
                    child_path = f"{path}.{key}"
                    declared.setdefault(str(key), []).append(child_path)
                    walk(child, child_path)
            items = node.get("items")
            if isinstance(items, dict):
                walk(items, f"{path}[]")

        walk(schema, prefix)
        return declared, open_paths

    @staticmethod
    def for_extras(
        extras: list[str],
        path: str,
        root: dict[str, Any],
        root_path: str,
    ) -> str:
        declared, open_paths = SchemaHomeHint.index(root, root_path)
        homes: list[str] = []
        for key in extras:
            named = [home for home in declared.get(key, []) if home != f"{path}.{key}"]
            if named:
                homes.extend(named)
                continue
            nearby = [
                home
                for home in open_paths
                if home == path or home.startswith(f"{path}.")
            ]
            homes.extend(f"{home}.{key}" for home in nearby)
        uniq: list[str] = []
        seen: set[str] = set()
        for home in homes:
            if home not in seen:
                seen.add(home)
                uniq.append(home)
        if not uniq:
            return ""
        return "did you mean " + ", ".join(uniq) + "?"


def validate_schema(
    value: Any,
    schema: dict[str, Any],
    path: str = "$",
    *,
    _root: dict[str, Any] | None = None,
    _root_path: str | None = None,
) -> list[str]:
    """Validate the Draft 2020-12 subset used by the public schemas."""
    errs: list[str] = []
    root = schema if _root is None else _root
    root_path = path if _root_path is None else _root_path
    declared = schema.get("type")
    allowed = {declared} if isinstance(declared, str) else set(declared or [])
    actual = _schema_types(value)
    if allowed and not actual.intersection(allowed):
        errs.append(f"{path} must be one of {sorted(allowed)}")
        return errs
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path} must equal {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path} must be one of {schema['enum']}")
    if isinstance(value, str):
        minimum = schema.get("minLength")
        if isinstance(minimum, int) and len(value) < minimum:
            errs.append(f"{path} must contain at least {minimum} characters")
        maximum = schema.get("maxLength")
        if isinstance(maximum, int) and len(value) > maximum:
            errs.append(f"{path} must contain at most {maximum} characters")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and re.search(pattern, value) is None:
            errs.append(f"{path} must match pattern {pattern!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and not math.isfinite(value):
            errs.append(f"{path} must be finite")
        else:
            if "minimum" in schema and value < schema["minimum"]:
                errs.append(f"{path} must be >= {schema['minimum']}")
            if "maximum" in schema and value > schema["maximum"]:
                errs.append(f"{path} must be <= {schema['maximum']}")
    if isinstance(value, list):
        minimum = schema.get("minItems")
        if isinstance(minimum, int) and len(value) < minimum:
            errs.append(f"{path} must contain at least {minimum} items")
        if schema.get("uniqueItems") is True:
            for index, item in enumerate(value):
                if any(item == previous for previous in value[:index]):
                    errs.append(f"{path} must contain unique items")
                    break
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                errs.extend(
                    validate_schema(
                        item,
                        item_schema,
                        f"{path}[{index}]",
                        _root=root,
                        _root_path=root_path,
                    )
                )
    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                errs.append(f"{path}.{key} is required")
        additional = schema.get("additionalProperties")
        if additional is False:
            extras = sorted(set(value) - set(properties))
            if extras:
                msg = f"{path} has unexpected properties: {extras}"
                hint = SchemaHomeHint.for_extras(extras, path, root, root_path)
                if hint:
                    msg = f"{msg} — {hint}"
                errs.append(msg)
        extra_schema = additional if isinstance(additional, dict) else None
        pattern_properties = schema.get("patternProperties")
        for key, child in value.items():
            child_schema = properties.get(key)
            if isinstance(child_schema, dict):
                errs.extend(
                    validate_schema(
                        child,
                        child_schema,
                        f"{path}.{key}",
                        _root=root,
                        _root_path=root_path,
                    )
                )
            elif extra_schema is not None:
                matched_pattern = False
                if isinstance(pattern_properties, dict):
                    matched_pattern = any(
                        isinstance(pat, str) and re.search(pat, key) is not None
                        for pat in pattern_properties
                    )
                if not matched_pattern:
                    errs.extend(
                        validate_schema(
                            child,
                            extra_schema,
                            f"{path}.{key}",
                            _root=root,
                            _root_path=root_path,
                        )
                    )
        if isinstance(pattern_properties, dict):
            for key, child in value.items():
                for pattern, child_schema in pattern_properties.items():
                    if not isinstance(child_schema, dict):
                        continue
                    if re.search(pattern, key) is None:
                        continue
                    errs.extend(
                        validate_schema(
                            child,
                            child_schema,
                            f"{path}.{key}",
                            _root=root,
                            _root_path=root_path,
                        )
                    )
    any_of = schema.get("anyOf")
    if isinstance(any_of, list) and any_of:
        saw_option = False
        matched = False
        for option in any_of:
            if not isinstance(option, dict):
                continue
            saw_option = True
            if not validate_schema(
                value, option, path, _root=root, _root_path=root_path
            ):
                matched = True
                break
        if saw_option and not matched:
            errs.append(f"{path} must match at least one anyOf schema")
    return errs


def schema_unknown_keywords(schema: Any, path: str = "$") -> list[str]:
    """Keywords in a public schema that validate_schema does not enforce."""
    if isinstance(schema, list):
        found: list[str] = []
        for index, item in enumerate(schema):
            found.extend(schema_unknown_keywords(item, f"{path}[{index}]"))
        return found
    if not isinstance(schema, dict):
        return []
    found = []
    for key, child in schema.items():
        if key not in SCHEMA_APPLICATORS and key not in SCHEMA_ANNOTATIONS:
            found.append(f"{path}.{key}")
        if key == "properties" and isinstance(child, dict):
            for prop, prop_schema in child.items():
                found.extend(
                    schema_unknown_keywords(
                        prop_schema, f"{path}.properties.{prop}"
                    )
                )
        elif key == "patternProperties" and isinstance(child, dict):
            for pattern, prop_schema in child.items():
                found.extend(
                    schema_unknown_keywords(
                        prop_schema, f"{path}.patternProperties.{pattern}"
                    )
                )
        elif key == "items" and isinstance(child, dict):
            found.extend(schema_unknown_keywords(child, f"{path}.items"))
        elif key == "anyOf" and isinstance(child, list):
            found.extend(schema_unknown_keywords(child, f"{path}.anyOf"))
        elif key == "additionalProperties" and isinstance(child, dict):
            found.extend(
                schema_unknown_keywords(child, f"{path}.additionalProperties")
            )
    return found


@lru_cache(maxsize=32)
@functools.lru_cache(maxsize=16)
def _load_public_schema_cached(filename: str) -> Any:
    path = Path(__file__).resolve().parents[2] / "schemas" / filename
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None


def _load_public_schema(filename: str) -> Any:
    return _load_public_schema_cached(filename)


def validate_public_schema(
    data: Any,
    filename: str,
    label: str,
) -> list[str]:
    schema = _load_public_schema(filename)
    if not isinstance(schema, dict):
        return [f"{label} schema must be an object"]
    return validate_schema(data, schema, label)


def require_public_schema(data: Any, filename: str, label: str) -> None:
    errs = validate_public_schema(data, filename, label)
    if errs:
        die(f"invalid {label}:\n  " + "\n  ".join(errs))