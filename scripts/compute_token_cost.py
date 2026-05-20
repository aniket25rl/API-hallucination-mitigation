import json
from context_engineering.api_cards import build_api_card


def load_tasks(path):
    tasks = {}
    with open(path, "r") as f:
        for line in f:
            obj = json.loads(line)
            tasks[obj["task_id"]] = obj
    return tasks


def load_results(path):
    with open(path, "r") as f:
        data = json.load(f)
    return {x["task_id"]: x for x in data}


def compute_costs(tasks, c0, c2, c6, aws_index):
    total = len(tasks)

    cost_c0 = 0
    cost_c2 = 0
    cost_fb = 0
    cost_c6 = 0

    for tid, t in tasks.items():
        base_prompt = t["prompt"]
        base_len = len(base_prompt)

        api_card = build_api_card(t["target_api"], aws_index)
        c2_len = len(base_prompt) + len(api_card)

        # C0
        cost_c0 += base_len

        # C2
        cost_c2 += c2_len

        # fallback
        if c0[tid]["ok"]:
            cost_fb += base_len
        else:
            cost_fb += base_len + c2_len

        # C6
        if c6[tid].get("used_c6_repair"):
            # approximate repair prompt = base + small overhead
            repair_overhead = 200  # approx fixed cost
            cost_c6 += base_len + repair_overhead
        else:
            cost_c6 += base_len

    return {
        "C0": cost_c0 / total,
        "C2": cost_c2 / total,
        "Fallback": cost_fb / total,
        "C6": cost_c6 / total,
    }


def main():
    tasks = load_tasks("data/tasks/aws_phase1_tasks_7784.jsonl")
    c0 = load_results("runs/c0_qwen_merged/results.json")
    c2 = load_results("runs/c2_qwen_merged/results.json")
    c6 = load_results("runs/c0_c6_qwen_v2_merged/results.json")

    with open("aws_index.json") as f:
        aws_index = json.load(f)

    costs = compute_costs(tasks, c0, c2, c6, aws_index)

    print("\n=== TOKEN COST (PROXY) ===\n")
    for k, v in costs.items():
        print(f"{k}: {v:.1f} chars")

    print("\n=== RELATIVE COST ===\n")
    base = costs["C0"]
    for k, v in costs.items():
        print(f"{k}: {v/base:.2f}x")


if __name__ == "__main__":
    main()