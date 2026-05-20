import argparse
import json
import math
from collections import defaultdict

import pandas as pd

from context_engineering.api_cards import build_api_card


def load_results(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {row["task_id"]: row for row in data}


def load_tasks(path):
    tasks = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            obj = json.loads(line)
            tasks[obj["task_id"]] = obj
    return tasks


def estimate_prompt_chars(task, aws_index, use_c2):
    base = task["prompt"]
    if not use_c2:
        return len(base)
    api_card = build_api_card(task["target_api"], aws_index)
    return len(api_card) + len(base)


def evaluate_policy(name, task_ids, tasks, c0, c2, router_probs, threshold, aws_index):
    total = len(task_ids)
    passed = 0
    augment_count = 0
    total_latency = 0.0
    total_prompt_chars = 0

    for tid in task_ids:
        t = tasks[tid]
        r0 = c0[tid]
        r2 = c2[tid]

        # decide action
        if name == "c0":
            use_c2 = False

        elif name == "c2":
            use_c2 = True

        elif name == "heuristic_freq":
            use_c2 = (t["freq_bucket"] == "low")

        elif name == "heuristic_complexity":
            use_c2 = (
                t.get("service_failure_rate", 0) >= 0.15
                or t.get("num_optional_params", 0) >= 8
            )

        elif name == "ml_router":
            prob = router_probs.get(tid, 0.0)
            use_c2 = (prob >= threshold)

        elif name == "fallback":
            if r0["ok"]:
                use_c2 = False
            else:
                use_c2 = True

        else:
            raise RuntimeError(f"Unknown policy: {name}")

        # apply decision
        if use_c2:
            final = r2
            augment_count += 1
            latency = r2["latency_s"]
        else:
            final = r0
            latency = r0["latency_s"]

        # fallback cost (special case)
        if name == "fallback" and not r0["ok"]:
            latency = r0["latency_s"] + r2["latency_s"]

        # metrics
        if final["ok"]:
            passed += 1

        total_latency += latency
        total_prompt_chars += estimate_prompt_chars(t, aws_index, use_c2)

    return {
        "method": name,
        "pass_rate": passed / total,
        "augmentation_rate": augment_count / total,
        "avg_latency": total_latency / total,
        "avg_prompt_chars": total_prompt_chars / total,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--c0", required=True)
    parser.add_argument("--c2", required=True)
    parser.add_argument("--aws_index", required=True)
    parser.add_argument("--router_probs", required=True)
    parser.add_argument("--threshold", type=float, default=0.4)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)
    c0 = load_results(args.c0)
    c2 = load_results(args.c2)

    with open(args.aws_index, "r") as f:
        aws_index = json.load(f)

    router_df = pd.read_csv(args.router_probs)
    router_probs = dict(zip(router_df["task_id"], router_df["prob"]))

    common_ids = sorted(set(tasks) & set(c0) & set(c2))

    methods = [
        "c0",
        "c2",
        "heuristic_freq",
        "heuristic_complexity",
        "ml_router",
        "fallback",
    ]

    results = []

    for m in methods:
        res = evaluate_policy(
            m,
            common_ids,
            tasks,
            c0,
            c2,
            router_probs,
            args.threshold,
            aws_index,
        )
        results.append(res)

    with open(args.out, "w") as f:
        json.dump(results, f, indent=2)

    print("\n=== TRACK 1 RESULTS ===\n")
    for r in results:
        print(r)


if __name__ == "__main__":
    main()