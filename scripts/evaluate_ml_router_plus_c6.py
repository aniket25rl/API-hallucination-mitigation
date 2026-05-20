import argparse
import csv
import json
from typing import Dict, Any, Optional

from context_engineering.api_cards import build_api_card


def load_results_json(path: str) -> Dict[str, Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {row["task_id"]: row for row in data}


def load_tasks_jsonl(path: str) -> Dict[str, Dict[str, Any]]:
    tasks = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            obj = json.loads(line)
            tasks[obj["task_id"]] = obj
    return tasks


def load_router_csv(path: str, threshold: float) -> Dict[str, Dict[str, Any]]:
    """
    Expected columns:
      task_id, prob
    Optional columns:
      pred
    """
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            task_id = row["task_id"]
            if "pred" in row and row["pred"] not in ("", None):
                pred = int(row["pred"])
                prob = float(row.get("prob", pred))
            else:
                prob = float(row["prob"])
                pred = 1 if prob >= threshold else 0
            out[task_id] = {
                "pred": pred,   # 1 => route to C2, 0 => route to C0
                "prob": prob,
            }
    return out


def estimate_base_prompt_chars(task: Dict[str, Any]) -> int:
    return len(task["prompt"])


def estimate_c2_prompt_chars(task: Dict[str, Any], aws_index: Dict[str, Any]) -> int:
    base = task["prompt"]
    api_card = build_api_card(task["target_api"], aws_index)
    return len(base) + len(api_card)


def compute_metrics(
    tasks: Dict[str, Dict[str, Any]],
    c0: Dict[str, Dict[str, Any]],
    c2: Dict[str, Dict[str, Any]],
    c0_c6: Dict[str, Dict[str, Any]],
    router: Dict[str, Dict[str, Any]],
    aws_index: Dict[str, Any],
    repair_overhead_chars: int,
    c2_c6: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    common_ids = sorted(set(tasks) & set(c0) & set(c2) & set(c0_c6) & set(router))
    if c2_c6 is not None:
        common_ids = sorted(set(common_ids) & set(c2_c6))

    total = len(common_ids)
    if total == 0:
        raise RuntimeError("No overlapping task_ids across inputs")

    passed = 0
    routed_to_c2 = 0
    used_repair = 0
    total_latency = 0.0
    total_cost_chars = 0

    route_c0_and_ok = 0
    route_c0_and_repaired = 0
    route_c0_and_failed = 0
    route_c2_and_ok = 0
    route_c2_and_failed = 0

    for tid in common_ids:
        task = tasks[tid]
        route_pred = router[tid]["pred"]  # 1 => C2, 0 => C0

        base_chars = estimate_base_prompt_chars(task)
        c2_chars = estimate_c2_prompt_chars(task, aws_index)

        if route_pred == 1:
            routed_to_c2 += 1

            # If available, use C2+C6 result; otherwise raw C2.
            row = c2_c6[tid] if c2_c6 is not None else c2[tid]

            final_ok = bool(row["ok"])
            total_latency += float(row["latency_s"])

            if c2_c6 is not None and row.get("used_c6_repair"):
                used_repair += 1
                total_cost_chars += c2_chars + repair_overhead_chars
            else:
                total_cost_chars += c2_chars

            if final_ok:
                route_c2_and_ok += 1
            else:
                route_c2_and_failed += 1

        else:
            # Route to C0, but use the C0+C6 final outcome
            row = c0_c6[tid]
            final_ok = bool(row["ok"])
            total_latency += float(row["latency_s"])

            if row.get("used_c6_repair"):
                used_repair += 1
                total_cost_chars += base_chars + repair_overhead_chars
                if final_ok:
                    route_c0_and_repaired += 1
                else:
                    route_c0_and_failed += 1
            else:
                total_cost_chars += base_chars
                if final_ok:
                    route_c0_and_ok += 1
                else:
                    route_c0_and_failed += 1

        if final_ok:
            passed += 1

    augmentation_rate = routed_to_c2 / float(total)
    repair_rate = used_repair / float(total)
    intervention_rate = (routed_to_c2 + used_repair) / float(total)

    return {
        "total_tasks": total,
        "pass_count": passed,
        "pass_rate": passed / float(total),
        "augmentation_count": routed_to_c2,
        "augmentation_rate": augmentation_rate,
        "repair_count": used_repair,
        "repair_rate": repair_rate,
        "total_intervention_rate": intervention_rate,
        "avg_latency_s": total_latency / float(total),
        "avg_cost_chars": total_cost_chars / float(total),
        "total_cost_chars": total_cost_chars,
        "breakdown": {
            "route_c0_and_ok": route_c0_and_ok,
            "route_c0_and_repaired_or_ok_after_c6": route_c0_and_repaired,
            "route_c0_and_failed_even_after_c6": route_c0_and_failed,
            "route_c2_and_ok": route_c2_and_ok,
            "route_c2_and_failed": route_c2_and_failed,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--aws-index", required=True)
    parser.add_argument("--c0-results", required=True)
    parser.add_argument("--c2-results", required=True)
    parser.add_argument("--c0-c6-results", required=True)
    parser.add_argument("--router-csv", required=True)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--repair-overhead-chars", type=int, default=200)
    parser.add_argument("--c2-c6-results", default=None)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    tasks = load_tasks_jsonl(args.tasks)
    with open(args.aws_index, "r", encoding="utf-8") as f:
        aws_index = json.load(f)

    c0 = load_results_json(args.c0_results)
    c2 = load_results_json(args.c2_results)
    c0_c6 = load_results_json(args.c0_c6_results)
    router = load_router_csv(args.router_csv, args.threshold)
    c2_c6 = load_results_json(args.c2_c6_results) if args.c2_c6_results else None

    metrics = compute_metrics(
        tasks=tasks,
        c0=c0,
        c2=c2,
        c0_c6=c0_c6,
        router=router,
        aws_index=aws_index,
        repair_overhead_chars=args.repair_overhead_chars,
        c2_c6=c2_c6,
    )

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()