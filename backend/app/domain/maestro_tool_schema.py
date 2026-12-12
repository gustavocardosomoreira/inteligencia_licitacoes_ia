"""Prepare and validate transport-independent Maestro tool contracts."""

import inspect
import json
from copy import deepcopy
from functools import lru_cache, wraps
from pathlib import Path

from app.domain.maestro_acervo import falha


@lru_cache(maxsize=1)
def contracts():
    return json.loads(
        Path(__file__).with_name("maestro_tool_contracts.schemas.json").read_text(encoding="utf-8")
    )


def tool_schema(name, direction="input"):
    """Inline local references so each provider receives a self-contained schema."""
    definitions = contracts()["$defs"]

    def resolve(value):
        if isinstance(value, dict):
            if "$ref" in value:
                target = definitions
                for segment in value["$ref"].removeprefix("#/$defs/").split("/"):
                    target = target[segment.replace("~1", "/").replace("~0", "~")]
                return resolve(target)
            return {key: resolve(item) for key, item in value.items()}
        if isinstance(value, list):
            return [resolve(item) for item in value]
        return value

    return resolve(definitions[f"{name}_{direction}"])


def _normalize_json_numbers(value):
    # JSON Schema treats integral floats as integers. The SDK may deliver
    # all JSON numbers as floats, including page limits and page numbers.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: _normalize_json_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_json_numbers(item) for item in value]
    return value


def prepare_tool(fn):
    from jsonschema import Draft202012Validator

    schema = tool_schema(fn.__name__)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    signature = inspect.signature(fn)

    # The canonical contract uses explicit nulls. Publish nullable, optional
    # filters with omission as an equivalent provider-facing representation.
    # This avoids forcing the model to manufacture a null for every filter.
    public_schema = deepcopy(schema)
    nullable = {
        name for name, field in schema.get("properties", {}).items()
        if any(branch.get("type") == "null" for branch in field.get("anyOf", []))
    }
    for name in nullable:
        field = public_schema["properties"][name]
        field["default"] = None
        explanation = "Omita quando não se aplicar; null JSON também é aceito."
        field["description"] = " ".join(filter(None, [field.get("description"), explanation]))
    public_schema["required"] = [
        name for name in schema.get("required", []) if name not in nullable
    ]
    if "busca" in nullable:
        # An empty search box and an omitted filter mean the same thing. Keep
        # real search terms literal, including words such as None and null.
        public_schema["properties"]["busca"] = {
            "type": "string", "default": "",
            "description": "Texto literal para filtrar. Omita ou use texto vazio para consultar todos os registros.",
        }

    @wraps(fn)
    def validated(*args, **kwargs):
        try:
            bound = signature.bind_partial(*args, **kwargs)
            for name in nullable:
                bound.arguments.setdefault(name, None)
            if "busca" in nullable and bound.arguments["busca"] == "":
                bound.arguments["busca"] = None
            # Some providers serialize absent optional IDs as literal strings.
            # These reserved spellings cannot be valid opaque references.
            for name in nullable & {"continuacao_itens", "arquivo_pai", "alvo"}:
                value = bound.arguments[name]
                if isinstance(value, str) and value.lower() in {"none", "null"}:
                    bound.arguments[name] = None
            page = bound.arguments.get("pagina")
            if isinstance(page, dict) and isinstance(page.get("continuacao"), str):
                if page["continuacao"].lower() in {"none", "null"}:
                    bound.arguments["pagina"] = {**page, "continuacao": None}
            bound.apply_defaults()
        except TypeError:
            return falha("entrada_invalida", "Confira os parâmetros da ferramenta.", [])
        error = next(validator.iter_errors(dict(bound.arguments)), None)
        if error is not None:
            field = ".".join(str(part) for part in error.absolute_path)
            return falha("entrada_invalida", "Valor incompatível com o contrato da ferramenta.", [field] if field else [])
        for name, value in bound.arguments.items():
            bound.arguments[name] = _normalize_json_numbers(value)
        return fn(*bound.args, **bound.kwargs)

    validated.input_schema = public_schema
    return validated
