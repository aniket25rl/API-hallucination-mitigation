import argparse
import json
import os
import random
import re
from typing import Dict, Any, List, Tuple


HIGH_SERVICES = {
    "s3", "sqs", "dynamodb", "ec2", "lambda", "sts",
    "iam", "ssm", "cloudwatch", "logs", "kms",
}

HIGH_VERBS = (
    "get_", "list_", "describe_", "put_", "create_", "delete_", "update_",
    "head_", "send_", "receive_", "invoke", "assume_", "scan", "query",
)

SERVICE_VAR_OVERRIDES = {
    "lambda": "lam",
}

PROMPT_TEMPLATES = [
    "# Call the AWS {service} API to perform `{method}` using the variables above.",
    "# Use the existing {service} client to invoke `{method}` with the variables above.",
    "# Write the boto3 client call for `{method}` in AWS {service}. Use the variables defined above.",
    "# Return the response from calling `{method}` on the AWS {service} client with the provided variables.",
]


def service_var_name(service: str) -> str:
    return SERVICE_VAR_OVERRIDES.get(service, service)


def snake(s: str) -> str:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.lower()


def is_high(api: str) -> bool:
    service, method = api.split(".", 1)
    return (service in HIGH_SERVICES) and (
        method.startswith(HIGH_VERBS) or method in ("invoke", "scan", "query")
    )


def guess_value(param: str, variant_id: int) -> str:
    p = param.lower()

    if p.endswith("arn") or "arn" in p:
        return "\"arn:aws:service:region:123456789012:resource/example\""
    if "bucket" in p:
        return "\"my-bucket-{0}\"".format(variant_id)
    if p in ("key",) or "objectkey" in p or "s3key" in p:
        return "\"data_{0}.csv\"".format(variant_id)
    if "queueurl" in p or "queue_url" in p:
        return "\"https://sqs.us-east-1.amazonaws.com/123456789012/my-queue-{0}\"".format(variant_id)
    if "receipt" in p and "handle" in p:
        return "\"AQEB...{0}\"".format(variant_id)
    if "instanceids" in p or "instance_ids" in p:
        return "[\"i-0123456789abc{0:03d}\"]".format(variant_id)
    if "instanceid" in p or "instance_id" in p:
        return "\"i-0123456789abc{0:03d}\"".format(variant_id)
    if "loggroup" in p and "name" in p:
        return "\"/aws/lambda/my-function-{0}\"".format(variant_id)
    if "functionname" in p or "function_name" in p:
        return "\"my-function-{0}\"".format(variant_id)
    if "tablename" in p or "table_name" in p:
        return "\"Users{0}\"".format(variant_id)
    if p == "name" or p.endswith("name"):
        return "\"example-name-{0}\"".format(variant_id)
    if p.endswith("id") or p == "id":
        return "\"example-id-{0}\"".format(variant_id)
    if "starttime" in p or "endtime" in p:
        return "\"2026-03-10T00:00:00Z\""
    if "tags" in p:
        return "[{\"Key\": \"env\", \"Value\": \"dev\"}]"
    if "tagkeys" in p:
        return "[\"env\", \"team\"]"
    if "policy" in p:
        return "\"{\\\"Version\\\": \\\"2012-10-17\\\", \\\"Statement\\\": []}\""
    if "document" in p:
        return "\"example-document-content\""
    if "description" in p:
        return "\"example description {0}\"".format(variant_id)
    if "message" in p:
        return "\"hello-{0}\"".format(variant_id)
    if "body" in p:
        return "b\"hello-{0}\"".format(variant_id)
    if "prefix" in p:
        return "\"logs/{0}/\"".format(variant_id)
    if "maxresults" in p:
        return "10"
    if "count" in p or "timeout" in p or "duration" in p:
        return "1"

    return "\"example-{0}\"".format(variant_id)


def maybe_rename_var(var_name: str, variant_id: int) -> str:
    """
    Create prompt variation by renaming local variables.
    """
    if variant_id == 0:
        return var_name
    if variant_id == 1:
        return "arg_" + var_name
    if variant_id == 2:
        return var_name + "_val"
    return "input_" + var_name


def build_prompt(
    service: str,
    method: str,
    required_params: List[str],
    optional_params: List[str],
    variant_id: int,
) -> str:
    var = service_var_name(service)
    lines: List[str] = []
    lines.append("import boto3")
    lines.append("")
    lines.append("{0} = boto3.client(\"{1}\")".format(var, service))
    lines.append("")

    all_params = list(required_params)

    # Add a few optional params into the prompt context for diversity, but not too many
    if optional_params:
        sampled_optional = optional_params[: min(2, len(optional_params))]
        all_params.extend(sampled_optional)

    for p in all_params:
        py_name = snake(p)
        local_name = maybe_rename_var(py_name, variant_id)
        lines.append("{0} = {1}".format(local_name, guess_value(p, variant_id)))

    lines.append("")

    template = PROMPT_TEMPLATES[variant_id % len(PROMPT_TEMPLATES)]
    lines.append(template.format(service=service, method=method))
    lines.append("# OUTPUT FORMAT (STRICT):")
    lines.append("# - Output exactly ONE Python expression (the RHS of `response =`).")
    lines.append("# - The expression must be a single boto3 client method call.")
    lines.append("# - Output must end with ')'.")
    lines.append("# - Do NOT write `response =` again.")
    lines.append("# - No explanation, no markdown fences, no comments, no extra text.")
    lines.append("response = ")

    return "\n".join(lines)


def build_task_record(
    api: str,
    spec: Dict[str, Any],
    variant_id: int,
    seq_id: int,
) -> Dict[str, Any]:
    service, method = api.split(".", 1)
    required = spec.get("required_params", []) or []
    optional = spec.get("optional_params", []) or []

    return {
        "task_id": "aws_{0}_{1}_{2:05d}_v{3}".format(service, method, seq_id, variant_id),
        "tier": "A",
        "provider": "aws",
        "service": service,
        "target_api": api,
        "freq_bucket": "high" if is_high(api) else "low",
        "variant_id": variant_id,
        "num_required_params": len(required),
        "num_optional_params": len(optional),
        "prompt": build_prompt(service, method, required, optional, variant_id),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--aws_index", required=True)
    parser.add_argument("--out_tasks", required=True)
    parser.add_argument("--out_targets", required=True)
    parser.add_argument("--variants-per-api", type=int, default=4)
    parser.add_argument("--max-apis", type=int, default=2200)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    random.seed(args.seed)

    with open(args.aws_index, "r", encoding="utf-8") as f:
        aws_index: Dict[str, Any] = json.load(f)

    all_apis = sorted(aws_index.keys())
    high_apis = [a for a in all_apis if is_high(a)]
    low_apis = [a for a in all_apis if not is_high(a)]

    # max_apis = min(args.max_apis, len(all_apis))
    # half = max_apis // 2

    # if len(high_apis) < half:
    #     raise RuntimeError("Not enough high-frequency APIs: {0}".format(len(high_apis)))
    # if len(low_apis) < half:
    #     raise RuntimeError("Not enough low-frequency APIs: {0}".format(len(low_apis)))

    # chosen_high = random.sample(high_apis, half)
    # chosen_low = random.sample(low_apis, half)

    max_apis = min(args.max_apis, len(all_apis))
    half_requested = max_apis // 2

    half = min(half_requested, len(high_apis), len(low_apis))

    chosen_high = random.sample(high_apis, half)
    chosen_low = random.sample(low_apis, half)
    chosen = chosen_high + chosen_low
    random.shuffle(chosen)
    print("High APIs available:", len(high_apis))
    print("Low APIs available:", len(low_apis))
    print("Using balanced split of:", half, "per bucket")

    os.makedirs(os.path.dirname(args.out_tasks), exist_ok=True)

    seq_id = 1
    with open(args.out_tasks, "w", encoding="utf-8") as ft, open(args.out_targets, "w", encoding="utf-8") as fz:
        for api in chosen:
            spec = aws_index[api]
            for variant_id in range(args.variants_per_api):
                task = build_task_record(api, spec, variant_id, seq_id)
                ft.write(json.dumps(task) + "\n")
                fz.write(
                    json.dumps(
                        {
                            "task_id": task["task_id"],
                            "target_api": task["target_api"],
                            "freq_bucket": task["freq_bucket"],
                            "variant_id": task["variant_id"],
                        }
                    )
                    + "\n"
                )
                seq_id += 1

    total_tasks = len(chosen) * args.variants_per_api
    print("Selected APIs:", len(chosen))
    print("Variants per API:", args.variants_per_api)
    print("Total tasks:", total_tasks)
    print("Tasks written to:", args.out_tasks)
    print("Targets written to:", args.out_targets)


if __name__ == "__main__":
    main()