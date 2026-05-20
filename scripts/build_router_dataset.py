import argparse
import csv
import json
import re
from collections import Counter, defaultdict


READ_VERBS = {"get", "describe", "list", "head", "scan", "query"}
MUTATING_VERBS = {
    "create", "put", "delete", "update", "modify", "associate", "attach",
    "detach", "disassociate", "start", "stop", "reboot", "terminate",
    "register", "deregister", "add", "remove", "set", "enable", "disable",
    "tag", "untag", "invoke", "send", "publish", "authorize", "revoke",
}

MORPH_TOKENS = [
    "associate",
    "authorize",
    "revoke",
    "batch",
    "policy",
    "configuration",
    "response",
    "permission",
    "integration",
    "deployment",
    "authorizer",
    "certificate",
    "endpoint",
    "version",
    "resource",
]


def load_results(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {row["task_id"]: row for row in data}


def load_tasks(path):
    tasks = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            tasks[obj["task_id"]] = obj
    return tasks


def load_index(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def extract_method_name(target_api):
    return target_api.split(".", 1)[1]


def extract_verb(method_name):
    return method_name.split("_", 1)[0]


def is_read_api(verb):
    return 1 if verb in READ_VERBS else 0


def is_mutating_api(verb):
    return 1 if verb in MUTATING_VERBS else 0


def prompt_length_words(prompt):
    return len(prompt.split())


def count_variable_assignments(prompt):
    count = 0
    for line in prompt.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" in stripped and "==" not in stripped:
            left = stripped.split("=", 1)[0].strip()
            if left.isidentifier():
                count += 1
    return count


def has_bytes_literal(prompt):
    return 1 if re.search(r'\bb["\']', prompt) else 0


def has_list_literal(prompt):
    return 1 if "[" in prompt and "]" in prompt else 0


def has_dict_literal(prompt):
    return 1 if "{" in prompt and "}" in prompt else 0


def has_arn_value(prompt):
    return 1 if "arn:" in prompt else 0


def has_time_like_value(prompt):
    if re.search(r"\d{4}-\d{2}-\d{2}", prompt):
        return 1
    if "T00:00:00Z" in prompt:
        return 1
    return 0


def safe_ratio(a, b):
    if b == 0:
        return 0.0
    return float(a) / float(b)


def tokenize_param_name(name):
    # Split CamelCase and underscores into lowercase tokens
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return [tok.lower() for tok in name.split("_") if tok]


def avg(values):
    if not values:
        return 0.0
    return sum(values) / float(len(values))


def count_camel_case_params(params):
    count = 0
    for p in params:
        if re.search(r"[a-z][A-Z]", p):
            count += 1
    return count


def count_params_with_keyword(params, keyword):
    keyword = keyword.lower()
    count = 0
    for p in params:
        toks = tokenize_param_name(p)
        if keyword in toks:
            count += 1
    return count


def count_similar_prefix_groups(params):
    ctr = Counter()
    for p in params:
        toks = tokenize_param_name(p)
        if toks:
            ctr[toks[0]] += 1
    return sum(1 for _, v in ctr.items() if v >= 2)


def count_similar_suffix_groups(params):
    ctr = Counter()
    for p in params:
        toks = tokenize_param_name(p)
        if toks:
            ctr[toks[-1]] += 1
    return sum(1 for _, v in ctr.items() if v >= 2)


def build_service_failure_rates(tasks, c0):
    total_by_service = Counter()
    fail_by_service = Counter()

    for task_id, task in tasks.items():
        if task_id not in c0:
            continue
        service = task.get("service")
        total_by_service[service] += 1
        if not c0[task_id]["ok"]:
            fail_by_service[service] += 1

    rates = {}
    for service in total_by_service:
        rates[service] = fail_by_service[service] / float(total_by_service[service])
    return rates


def build_verb_failure_rates(tasks, c0):
    total_by_verb = Counter()
    fail_by_verb = Counter()

    for task_id, task in tasks.items():
        if task_id not in c0:
            continue
        method_name = extract_method_name(task["target_api"])
        verb = extract_verb(method_name)
        total_by_verb[verb] += 1
        if not c0[task_id]["ok"]:
            fail_by_verb[verb] += 1

    rates = {}
    for verb in total_by_verb:
        rates[verb] = fail_by_verb[verb] / float(total_by_verb[verb])
    return rates


def build_service_verb_failure_rates(tasks, c0):
    total = Counter()
    fail = Counter()

    for task_id, task in tasks.items():
        if task_id not in c0:
            continue
        method_name = extract_method_name(task["target_api"])
        verb = extract_verb(method_name)
        key = (task["service"], verb)
        total[key] += 1
        if not c0[task_id]["ok"]:
            fail[key] += 1

    rates = {}
    for key in total:
        rates[key] = fail[key] / float(total[key])
    return rates


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--c0", required=True)
    parser.add_argument("--c2", required=True)
    parser.add_argument("--aws_index", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)
    c0 = load_results(args.c0)
    c2 = load_results(args.c2)
    aws_index = load_index(args.aws_index)

    common_ids = sorted(set(tasks.keys()) & set(c0.keys()) & set(c2.keys()))
    service_failure_rates = build_service_failure_rates(tasks, c0)
    verb_failure_rates = build_verb_failure_rates(tasks, c0)
    service_verb_failure_rates = build_service_verb_failure_rates(tasks, c0)

    with open(args.out, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "task_id",
            "service",
            "target_api",
            "freq_bucket",
            "variant_id",
            "num_required_params",
            "num_optional_params",
            "total_params",
            "required_ratio",
            "service_failure_rate",
            "verb_failure_rate",
            "service_verb_failure_rate",
            "api_name_length",
            "num_words_in_api",
            "verb",
            "is_zero_arg_api",
            "is_read_api",
            "is_mutating_api",
            "avg_param_name_length",
            "max_param_name_length",
            "num_camel_case_params",
            "num_id_params",
            "num_name_params",
            "num_arn_params",
            "num_config_params",
            "num_token_params",
            "num_similar_prefix_groups",
            "num_similar_suffix_groups",
            "has_associate",
            "has_authorize",
            "has_revoke",
            "has_batch",
            "has_policy",
            "has_configuration",
            "has_response",
            "has_permission",
            "has_integration",
            "has_deployment",
            "has_authorizer",
            "has_certificate",
            "has_endpoint",
            "has_version",
            "has_resource",
            "prompt_length_chars",
            "prompt_length_words",
            "num_defined_variables",
            "has_bytes_literal",
            "has_list_literal",
            "has_dict_literal",
            "has_arn_value",
            "has_time_like_value",
            "c0_ok",
            "c2_ok",
            "needs_c2",
        ])

        for task_id in common_ids:
            t = tasks[task_id]
            target_api = t.get("target_api")
            spec = aws_index.get(target_api, {})
            required_params = spec.get("required_params", []) or []
            optional_params = spec.get("optional_params", []) or []
            all_params = list(required_params) + list(optional_params)

            num_required = len(required_params)
            num_optional = len(optional_params)
            total_params = num_required + num_optional

            method_name = extract_method_name(target_api)
            verb = extract_verb(method_name)
            method_tokens = method_name.split("_")

            prompt = t.get("prompt", "")

            param_name_lengths = [len(p) for p in all_params]

            c0_ok = 1 if c0[task_id]["ok"] else 0
            c2_ok = 1 if c2[task_id]["ok"] else 0
            needs_c2 = 1 if (c0_ok == 0 and c2_ok == 1) else 0

            writer.writerow([
                task_id,
                t.get("service"),
                target_api,
                t.get("freq_bucket"),
                t.get("variant_id", 0),
                num_required,
                num_optional,
                total_params,
                safe_ratio(num_required, total_params),
                service_failure_rates.get(t.get("service"), 0.0),
                verb_failure_rates.get(verb, 0.0),
                service_verb_failure_rates.get((t.get("service"), verb), 0.0),
                len(method_name),
                len(method_tokens),
                verb,
                1 if total_params == 0 else 0,
                is_read_api(verb),
                is_mutating_api(verb),
                avg(param_name_lengths),
                max(param_name_lengths) if param_name_lengths else 0,
                count_camel_case_params(all_params),
                count_params_with_keyword(all_params, "id"),
                count_params_with_keyword(all_params, "name"),
                count_params_with_keyword(all_params, "arn"),
                count_params_with_keyword(all_params, "config"),
                count_params_with_keyword(all_params, "token"),
                count_similar_prefix_groups(all_params),
                count_similar_suffix_groups(all_params),
                1 if "associate" in method_tokens else 0,
                1 if "authorize" in method_tokens else 0,
                1 if "revoke" in method_tokens else 0,
                1 if "batch" in method_tokens else 0,
                1 if "policy" in method_tokens else 0,
                1 if "configuration" in method_tokens else 0,
                1 if "response" in method_tokens else 0,
                1 if "permission" in method_tokens else 0,
                1 if "integration" in method_tokens else 0,
                1 if "deployment" in method_tokens else 0,
                1 if "authorizer" in method_tokens else 0,
                1 if "certificate" in method_tokens else 0,
                1 if "endpoint" in method_tokens else 0,
                1 if "version" in method_tokens else 0,
                1 if "resource" in method_tokens else 0,
                len(prompt),
                prompt_length_words(prompt),
                count_variable_assignments(prompt),
                has_bytes_literal(prompt),
                has_list_literal(prompt),
                has_dict_literal(prompt),
                has_arn_value(prompt),
                has_time_like_value(prompt),
                c0_ok,
                c2_ok,
                needs_c2,
            ])

    print("Wrote dataset with", len(common_ids), "rows to", args.out)


if __name__ == "__main__":
    main()