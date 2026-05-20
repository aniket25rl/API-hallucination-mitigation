from typing import Dict, Any, List


def build_repair_prompt(
    original_prompt: str,
    original_completion: str,
    issue_info: Dict[str, Any],
    allowed_params: List[str],
    suggested_replacements: Dict[str, str] = None,
) -> str:
    suggested_replacements = suggested_replacements or {}

    lines = []
    lines.append("# REPAIR TASK")
    lines.append("# The previous boto3 call was invalid.")
    lines.append("# Fix it using the validation feedback below.")
    lines.append("# Output exactly ONE Python expression for the RHS of `response =`.")
    lines.append("# Do NOT write `response =` again.")
    lines.append("# Do NOT include explanation, comments, or markdown.")
    lines.append("# IMPORTANT: parameter names must EXACTLY match ALLOWED_PARAMS.")
    lines.append("# IMPORTANT: parameter names are case-sensitive.")
    lines.append("")

    lines.append("TARGET_API: {0}".format(issue_info["target_api"]))
    lines.append("MISSING_REQUIRED_PARAMS: {0}".format(issue_info["missing_required_params"]))
    lines.append("INVALID_PARAMS: {0}".format(issue_info["invalid_params"]))
    lines.append("WRONG_TARGET_CALL: {0}".format(issue_info["wrong_target_call"]))
    lines.append("SYNTAX_ERROR: {0}".format(issue_info["syntax_error"]))
    lines.append("ALLOWED_PARAMS: {0}".format(allowed_params))
    lines.append("SUGGESTED_PARAM_REPLACEMENTS: {0}".format(suggested_replacements))
    lines.append("")
    lines.append("# Previous generated expression:")
    lines.append("# {0}".format(original_completion.strip().replace("\n", " ")))
    lines.append("")
    lines.append(original_prompt)

    return "\n".join(lines)