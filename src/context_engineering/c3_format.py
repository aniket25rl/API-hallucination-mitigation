def build_c3_output_instruction(target_api: str) -> str:
    return (
        "# OUTPUT FORMAT (STRICT JSON):\n"
        "# Output exactly one JSON object.\n"
        "# The JSON object must have exactly two keys: \"api\" and \"kwargs\".\n"
        "# \"api\" must be the exact target API string.\n"
        "# \"kwargs\" must be a JSON object mapping parameter names to Python expressions as strings.\n"
        "# Do not include markdown fences.\n"
        "# Do not include explanation.\n"
        "# Example:\n"
        "# {\"api\": \"" + target_api + "\", \"kwargs\": {\"Bucket\": \"bucket\", \"Key\": \"key\"}}\n"
    )