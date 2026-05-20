from typing import Dict, Any, List


def build_api_card(target_api: str, aws_index: Dict[str, Any]) -> str:
    """
    Build a compact API contract block for the target API.
    """
    if target_api not in aws_index:
        raise KeyError("Target API not found in aws_index: {0}".format(target_api))

    spec = aws_index[target_api]

    required = spec.get("required_params", []) or []
    optional = spec.get("optional_params", []) or []

    lines: List[str] = []
    lines.append("# API CONTRACT")
    lines.append("Target API: {0}".format(target_api))
    lines.append("Required parameters:")
    if required:
        for p in required:
            lines.append("- {0}".format(p))
    else:
        lines.append("- None")

    lines.append("Optional parameters:")
    if optional:
        # keep it compact; too many optional params will bloat the prompt
        max_optional = 12
        shown = optional[:max_optional]
        for p in shown:
            lines.append("- {0}".format(p))
        if len(optional) > max_optional:
            lines.append("- ...")
    else:
        lines.append("- None")

    lines.append("Rules:")
    lines.append("- Call exactly the target API above.")
    lines.append("- Include every required parameter.")
    lines.append("- Do not invent parameter names.")
    lines.append("- Output exactly one Python expression for the RHS of response =")
    lines.append("")

    return "\n".join(lines)