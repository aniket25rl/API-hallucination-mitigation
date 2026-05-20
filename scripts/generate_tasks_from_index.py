import argparse
import json
import os
import random
import re
from typing import Dict, Any, List, Tuple

# --- Heuristics for "high frequency" vs "low frequency" ---
HIGH_SERVICES = {
    "s3", "sqs", "dynamodb", "ec2", "lambda", "sts",
    "iam", "ssm", "cloudwatch", "logs", "kms",
}

HIGH_VERBS = (
    "get_", "list_", "describe_", "put_", "create_", "delete_", "update_",
    "head_", "send_", "receive_", "invoke", "assume_", "scan", "query",
)

# services whose variable names would be awkward in python
SERVICE_VAR_OVERRIDES = {
    "lambda": "lam",
}

def service_var_name(service: str) -> str:
    return SERVICE_VAR_OVERRIDES.get(service, service)

def snake(s: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.lower()

def guess_value(param: str) -> str:
    """
    Produce a Python literal string representing a placeholder value.
    (We intentionally keep values simple; the model still must map params.)
    """
    p = param.lower()
    if p.endswith("arn") or "arn" in p:
        return "\"arn:aws:service:region:123456789012:resource/example\""
    if "bucket" in p:
        return "\"my-bucket\""
    if p in ("key",) or "objectkey" in p or "s3key" in p:
        return "\"data.csv\""
    if "queueurl" in p or "queue_url" in p:
        return "\"https://sqs.us-east-1.amazonaws.com/123456789012/my-queue\""
    if "receipt" in p and "handle" in p:
        return "\"AQEB...\""
    if "instanceids" in p or "instance_ids" in p:
        return "[\"i-0123456789abcdef0\"]"
    if "loggroup" in p and "name" in p:
        return "\"/aws/lambda/my-function\""
    if "functionname" in p or "function_name" in p:
        return "\"my-function\""
    if "tablename" in p or "table_name" in p:
        return "\"Users\""
    if p.endswith("id") or "id" == p:
        return "\"example-id\""
    if "name" == p or p.endswith("name"):
        return "\"example-name\""
    if "starttime" in p or "endtime" in p:
        # ISO format string; model may convert or pass as-is; validator only checks param presence.
        return "\"2026-03-10T00:00:00Z\""
    # default generic string
    return "\"example\""

def is_high(api: str) -> bool:
    service, method = api.split(".", 1)
    return (service in HIGH_SERVICES) and (method.startswith(HIGH_VERBS) or method in ("invoke", "scan", "query"))

def build_prompt(service: str, method: str, required_params: List[str]) -> str:
    """
    Hard baseline: we do NOT show param names in the instruction,
    but we do define variables for each required param (named after the param).
    """
    var = service_var_name(service)
    lines = []
    lines.append("import boto3")
    lines.append("")
    lines.append(f"{var} = boto3.client(\"{service}\")")
    lines.append("")

    # define variables for required params
    for p in required_params:
        v = snake(p)
        lines.append(f"{v} = {guess_value(p)}")
    lines.append("")
    lines.append(f"# Call the AWS {service} API to perform `{method}` using the variables above.")
    # lines.append("# IMPORTANT: Output exactly ONE Python expression for the RHS of `response =`.")
    lines.append("# OUTPUT FORMAT (STRICT):")
    lines.append("# - Output exactly ONE Python expression (the RHS of `response =`).")
    lines.append("# - The expression must be a single boto3 client method call (like s3.get_object(...)).")
    lines.append("# - Output must end with ')'.")
    lines.append("# - Do NOT write `response =` again.")
    lines.append("# - No explanation, no markdown fences, no comments, no extra text.")
    lines.append("response = ")
    return "\n".join(lines)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--aws_index", required=True, help="Path to aws_index.json")
    parser.add_argument("--out_tasks", required=True, help="Output tasks jsonl path")
    parser.add_argument("--out_targets", required=True, help="Output targets jsonl path")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    random.seed(args.seed)

    with open(args.aws_index, "r", encoding="utf-8") as f:
        idx: Dict[str, Any] = json.load(f)

    all_apis = sorted(idx.keys())
    if len(all_apis) < args.n:
        raise RuntimeError(f"Index has only {len(all_apis)} APIs, cannot sample {args.n} unique APIs.")

    # Split into candidate pools
    high_pool = [a for a in all_apis if is_high(a)]
    low_pool = [a for a in all_apis if not is_high(a)]

    # Ensure we can draw 100/100 (50/50)
    half = args.n // 2
    if len(high_pool) < half:
        raise RuntimeError(f"Not enough HIGH APIs in index: {len(high_pool)} < {half}. Consider loosening heuristic.")
    if len(low_pool) < half:
        raise RuntimeError(f"Not enough LOW APIs in index: {len(low_pool)} < {half}. Consider loosening heuristic.")

    # Sample without replacement
    chosen_high = random.sample(high_pool, half)
    chosen_low = random.sample(low_pool, half)
    chosen = [(a, "high") for a in chosen_high] + [(a, "low") for a in chosen_low]
    random.shuffle(chosen)

    os.makedirs(os.path.dirname(args.out_tasks), exist_ok=True)

    with open(args.out_tasks, "w", encoding="utf-8") as ft, open(args.out_targets, "w", encoding="utf-8") as fz:
        for i, (api, bucket) in enumerate(chosen, start=1):
            service, method = api.split(".", 1)
            meta = idx[api]
            required = meta.get("required_params", []) or meta.get("required", []) or []

            task_id = f"aws_{service}_{method}_{i:03d}"
            prompt = build_prompt(service, method, required)

            task = {
                "task_id": task_id,
                "tier": "A",
                "provider": "aws",
                "service": service,
                "freq_bucket": bucket,
                "target_api": api,
                "prompt": prompt,
            }
            ft.write(json.dumps(task) + "\n")
            fz.write(json.dumps({"task_id": task_id, "freq_bucket": bucket, "target_api": api}) + "\n")

    print(f"Wrote {args.n} tasks to {args.out_tasks}")
    print(f"Wrote targets to {args.out_targets}")
    print(f"High: {half}, Low: {half}")

if __name__ == "__main__":
    main()