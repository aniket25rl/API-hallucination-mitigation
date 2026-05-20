import json
import re
from typing import Dict, Any, Tuple, List


def strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json|python)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def extract_json_object(text: str) -> str:
    """
    Try to extract the first top-level JSON object from model output.
    """
    text = strip_fences(text)

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("No JSON object found in model output")

    return text[start:end + 1]


def parse_c3_output(text: str) -> Tuple[str, Dict[str, str]]:
    raw = extract_json_object(text)
    obj = json.loads(raw)

    if not isinstance(obj, dict):
        raise ValueError("C3 output is not a JSON object")

    if "api" not in obj or "kwargs" not in obj:
        raise ValueError("C3 JSON must contain 'api' and 'kwargs'")

    api = obj["api"]
    kwargs = obj["kwargs"]

    if not isinstance(api, str):
        raise ValueError("'api' must be a string")

    if not isinstance(kwargs, dict):
        raise ValueError("'kwargs' must be a JSON object")

    # Require string values so they can be used as Python expressions
    normalized_kwargs: Dict[str, str] = {}
    for k, v in kwargs.items():
        if not isinstance(k, str):
            raise ValueError("All kwarg keys must be strings")
        if not isinstance(v, str):
            raise ValueError("All kwarg values must be strings representing Python expressions")
        normalized_kwargs[k] = v

    return api, normalized_kwargs


def build_python_rhs_from_c3(api: str, kwargs: Dict[str, str]) -> str:
    if kwargs:
        args = ", ".join("{0}={1}".format(k, v) for k, v in kwargs.items())
        return "{0}({1})".format(api, args)
    return "{0}()".format(api)


def validate_c3_target(api: str, target_api: str) -> List[str]:
    issues = []
    if api != target_api:
        issues.append("Target API {0} not called".format(target_api))
    return issues