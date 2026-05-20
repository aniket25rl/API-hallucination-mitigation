import ast
import re
from typing import Dict, List, Any


def _parse_set_like_text(text: str) -> List[str]:
    """
    Parse strings like:
      "Missing required params: {'Bucket', 'Key'}"
      "Invalid params: {'Foo'}"
    """
    m = re.search(r"\{.*\}", text)
    if not m:
        return []
    raw = m.group(0)
    try:
        value = ast.literal_eval(raw)
        if isinstance(value, set):
            return sorted(str(x) for x in value)
        if isinstance(value, (list, tuple)):
            return sorted(str(x) for x in value)
    except Exception:
        pass
    return []


def parse_issues(issues: List[str], target_api: str) -> Dict[str, Any]:
    parsed = {
        "target_api": target_api,
        "missing_required_params": [],
        "invalid_params": [],
        "wrong_target_call": False,
        "syntax_error": False,
        "other_issues": [],
    }

    for issue in issues:
        if "Missing required params:" in issue:
            parsed["missing_required_params"] = _parse_set_like_text(issue)
        elif "Invalid params:" in issue:
            parsed["invalid_params"] = _parse_set_like_text(issue)
        elif "Target API" in issue and "not called" in issue:
            parsed["wrong_target_call"] = True
        elif "not valid Python" in issue:
            parsed["syntax_error"] = True
        else:
            parsed["other_issues"].append(issue)

    return parsed