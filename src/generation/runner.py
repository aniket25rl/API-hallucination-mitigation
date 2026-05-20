import os
import json
import time
import re
from typing import List, Dict, Any, Optional, Tuple

from tasks.schema import Task
from generation.backends import ModelBackend
from validation.stub_validator import validate_code
from context_engineering.api_cards import build_api_card
from repair.issue_parser import parse_issues
from repair.prompt_builder import build_repair_prompt
from repair.param_mapper import candidate_replacements, apply_keyword_replacements_to_code


def strip_fences_and_prefix(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:python)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"^response\s*=\s*", "", text)
    return text.strip()


def normalize_completion(gen_text: str) -> str:
    if gen_text is None:
        return "\n"
    text = strip_fences_and_prefix(gen_text)
    return text.rstrip() + "\n"


def strip_non_python_artifacts(text: str) -> str:
    text = re.sub(r"<｜.*?｜>", "", text)
    text = re.sub(r"｜.*?｜", "", text)
    return text


def count_unescaped_quotes(text: str, quote_char: str) -> int:
    count = 0
    escaped = False
    for ch in text:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch == quote_char:
            count += 1
    return count


def has_unclosed_string(text: str) -> bool:
    return (count_unescaped_quotes(text, "'") % 2 == 1) or (count_unescaped_quotes(text, '"') % 2 == 1)


def trim_to_last_complete_argument(text: str) -> str:
    depth_paren = 0
    depth_brack = 0
    depth_brace = 0
    in_single = False
    in_double = False
    escaped = False
    last_top_level_comma = -1
    last_open_paren = -1

    for i, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue

        if not in_double and ch == "'":
            in_single = not in_single
            continue
        if not in_single and ch == '"':
            in_double = not in_double
            continue

        if in_single or in_double:
            continue

        if ch == "(":
            depth_paren += 1
            if depth_paren == 1:
                last_open_paren = i
        elif ch == ")":
            depth_paren = max(0, depth_paren - 1)
        elif ch == "[":
            depth_brack += 1
        elif ch == "]":
            depth_brack = max(0, depth_brack - 1)
        elif ch == "{":
            depth_brace += 1
        elif ch == "}":
            depth_brace = max(0, depth_brace - 1)
        elif ch == "," and depth_paren == 1 and depth_brack == 0 and depth_brace == 0:
            last_top_level_comma = i

    if last_top_level_comma != -1:
        return text[:last_top_level_comma]
    if last_open_paren != -1:
        return text[:last_open_paren + 1]
    return text


def balance_trailing_parens(text: str) -> str:
    while text.endswith(")") and text.count(")") > text.count("("):
        text = text[:-1].rstrip()
    return text


def repair_python_rhs(rhs: str, target_api: str, aws_index: Dict[str, Any]) -> str:
    text = rhs.strip()
    text = strip_non_python_artifacts(text)
    text = strip_fences_and_prefix(text)

    text = re.sub(r"(\b[a-zA-Z_][\w\.]*\(\))\)+$", r"\1", text)
    text = balance_trailing_parens(text)

    if has_unclosed_string(text):
        text = trim_to_last_complete_argument(text).rstrip()

    text = re.sub(r"[=,\s]+$", "", text).rstrip()

    if not has_unclosed_string(text):
        if text.count("(") == text.count(")") + 1:
            text = text + ")"

    if target_api in aws_index:
        required = aws_index[target_api].get("required_params", [])
        if len(required) == 0:
            bare_open = target_api + "("
            if text == bare_open:
                text = target_api + "()"

    return text.strip() + "\n"


def should_retry(ok: bool, issues: List[str]) -> bool:
    if ok:
        return False
    for issue in issues:
        if "Model output is not valid Python" in issue:
            return True
        if "Target API" in issue and "not called" in issue:
            return True
    return False


def retry_suffix() -> str:
    return (
        "\n\n"
        "# RETRY (STRICT OUTPUT ONLY):\n"
        "# Output exactly ONE Python expression that is a single boto3 client method call.\n"
        "# Do not include explanation, comments, markdown, or extra text.\n"
        "# Make sure parentheses are balanced.\n"
        "response = "
    )


def validate_safely(full_code: str, aws_index: Dict[str, Any], target_api: str) -> Tuple[bool, List[Any], List[str]]:
    try:
        ok, calls, issues = validate_code(full_code, aws_index, target_api=target_api)
        return ok, calls, issues
    except SyntaxError:
        return False, [], ["Model output is not valid Python"]


def build_condition_prompt(task: Task, aws_index: Dict[str, Any], condition: str) -> str:
    if condition == "c0":
        return task.prompt
    elif condition == "c2":
        api_card = build_api_card(task.target_api, aws_index)
        return api_card + "\n" + task.prompt
    else:
        raise RuntimeError("Unsupported condition: {0}".format(condition))


def run_condition(
    tasks: List[Task],
    backend: ModelBackend,
    aws_index: Dict[str, Any],
    out_dir: str,
    condition: str,
    gen_kwargs: Optional[Dict[str, Any]] = None,
    progress_every: int = 25,
    shard_label: Optional[str] = None,
    enable_c6_repair: bool = False,
):
    os.makedirs(out_dir, exist_ok=True)
    gen_kwargs = gen_kwargs or {}

    results = []
    total_tasks = len(tasks)
    run_start = time.time()

    for idx, t in enumerate(tasks, start=1):
        start = time.time()

        prompt = build_condition_prompt(t, aws_index, condition)

        gen1 = backend.generate(prompt, **gen_kwargs)
        completion1_raw = normalize_completion(gen1.text)
        completion1 = repair_python_rhs(completion1_raw, t.target_api, aws_index)
        full_code1 = t.prompt + completion1
        ok1, calls1, issues1 = validate_safely(full_code1, aws_index, t.target_api)

        used_retry = False
        gen2 = None
        completion2 = None
        full_code2 = None
        ok2, calls2, issues2 = ok1, calls1, issues1

        if should_retry(ok1, issues1):
            used_retry = True
            retry_prompt = prompt + retry_suffix()
            gen2 = backend.generate(retry_prompt, **gen_kwargs)
            completion2_raw = normalize_completion(gen2.text)
            completion2 = repair_python_rhs(completion2_raw, t.target_api, aws_index)
            full_code2 = t.prompt + completion2
            ok2, calls2, issues2 = validate_safely(full_code2, aws_index, t.target_api)

        # C6 repair attempt: one extra targeted repair pass
        # C6 repair attempt: deterministic param fix first, then one targeted repair pass
        used_c6_repair = False
        used_c6_deterministic_fix = False
        used_c6_deterministic_assist = False
        gen3 = None
        completion3 = None
        full_code3 = None
        ok3, calls3, issues3 = ok2, calls2, issues2

        if enable_c6_repair and not ok2:
            spec = aws_index.get(t.target_api, {})
            allowed_params = (spec.get("required_params", []) or []) + (spec.get("optional_params", []) or [])
            issue_info = parse_issues(issues2, t.target_api)

            # Step A: deterministic keyword replacement if safe
            replacements = candidate_replacements(
                invalid_params=issue_info.get("invalid_params", []),
                allowed_params=allowed_params,
            )

            if replacements:
                used_c6_deterministic_assist = True
                rewritten = apply_keyword_replacements_to_code(full_code2 if full_code2 is not None else full_code1, replacements)
                if rewritten is not None:
                    det_ok, det_calls, det_issues = validate_safely(rewritten, aws_index, t.target_api)
                    if det_ok:
                        used_c6_repair = True
                        used_c6_deterministic_fix = True
                        ok3, calls3, issues3 = det_ok, det_calls, det_issues
                        full_code3 = rewritten
                        completion3 = rewritten.split("response =", 1)[1].strip() + "\n" if "response =" in rewritten else None

            # Step B: if deterministic fix did not solve it, ask the model once
            if not ok3:
                used_c6_repair = True
                repair_prompt = build_repair_prompt(
                    original_prompt=t.prompt,
                    original_completion=completion2 if completion2 is not None else completion1,
                    issue_info=issue_info,
                    allowed_params=allowed_params,
                    suggested_replacements=replacements,
                )
                gen3 = backend.generate(repair_prompt, **gen_kwargs)
                completion3_raw = normalize_completion(gen3.text)
                completion3 = repair_python_rhs(completion3_raw, t.target_api, aws_index)
                full_code3 = t.prompt + completion3
                ok3, calls3, issues3 = validate_safely(full_code3, aws_index, t.target_api)

        elapsed = time.time() - start

        final_ok, final_calls, final_issues = ok3, calls3, issues3
        final_meta = (
            gen3.meta if used_c6_repair and gen3 is not None
            else gen2.meta if used_retry and gen2 is not None
            else gen1.meta
        )

        rec = {
            "task_id": t.task_id,
            "service": t.service,
            "target_api": t.target_api,
            "freq_bucket": getattr(t, "freq_bucket", None),
            "condition": condition,
            "ok": final_ok,
            "calls": final_calls,
            "issues": final_issues,
            "latency_s": elapsed,
            "gen_meta": final_meta,
            "used_retry": used_retry,
            "used_c6_repair": used_c6_repair,
            "used_c6_deterministic_fix": used_c6_deterministic_fix,
            "used_c6_deterministic_assist": used_c6_deterministic_assist,
        }
        results.append(rec)

        artifact = {
            "task": t.__dict__,
            "condition": condition,
            "prompt_used": prompt,
            "attempt1": {
                "completion_raw": gen1.text,
                "completion_normalized": completion1,
                "full_code": full_code1,
                "validation": {"ok": ok1, "calls": calls1, "issues": issues1},
                "meta": gen1.meta or {},
            },
            "final": {
                "ok": final_ok,
                "calls": final_calls,
                "issues": final_issues,
            },
            "used_retry": used_retry,
            "used_c6_repair": used_c6_repair,
            "used_c6_deterministic_fix": used_c6_deterministic_fix,
            "meta": {"latency_s": elapsed, "backend": (gen1.meta or {}).get("backend")},
        }

        if used_retry and gen2 is not None:
            artifact["attempt2"] = {
                "completion_raw": gen2.text,
                "completion_normalized": completion2,
                "full_code": full_code2,
                "validation": {"ok": ok2, "calls": calls2, "issues": issues2},
                "meta": gen2.meta or {},
            }

        if used_c6_repair and full_code3 is not None and (gen3 is None):
            artifact["attempt3_deterministic_fix"] = {
                "completion_normalized": completion3,
                "full_code": full_code3,
                "validation": {"ok": ok3, "calls": calls3, "issues": issues3},
                "meta": {"type": "deterministic_param_fix", "replacements": replacements},
            }

        if used_c6_repair and gen3 is not None:
            artifact["attempt3_repair"] = {
                "completion_raw": gen3.text,
                "completion_normalized": completion3,
                "full_code": full_code3,
                "validation": {"ok": ok3, "calls": calls3, "issues": issues3},
                "meta": gen3.meta or {},
            }

        with open(os.path.join(out_dir, "{0}.json".format(t.task_id)), "w", encoding="utf-8") as f:
            json.dump(artifact, f, indent=2)

        if (idx % progress_every == 0) or (idx == total_tasks):
            passed = sum(1 for r in results if r["ok"])
            rate = passed / float(idx)
            avg_latency = (time.time() - run_start) / float(idx)
            remaining = total_tasks - idx
            eta_min = (remaining * avg_latency) / 60.0
            prefix = "[{0}] ".format(shard_label) if shard_label else ""
            print(
                "{0}{1}/{2} done | pass_rate={3:.3f} | avg_task_s={4:.2f} | eta_min={5:.1f}".format(
                    prefix, idx, total_tasks, rate, avg_latency, eta_min
                ),
                flush=True,
            )

    with open(os.path.join(out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    total = len(results)
    passed = sum(1 for r in results if r["ok"])
    summary = {
        "condition": condition,
        "total": total,
        "passed": passed,
        "pass_rate": (passed / total) if total else 0.0,
        "retried": sum(1 for r in results if r.get("used_retry")),
        "used_c6_repair": sum(1 for r in results if r.get("used_c6_repair")),
        "used_c6_deterministic_fix": sum(1 for r in results if r.get("used_c6_deterministic_fix")),
        "used_c6_deterministic_assist": sum(1 for r in results if r.get("used_c6_deterministic_assist")),
    }

    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    return summary