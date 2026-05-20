import json


def load_results(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def compute_c0_metrics(c0):
    total = len(c0)
    passed = sum(1 for x in c0 if x["ok"])
    latency = sum(x["latency_s"] for x in c0)

    return {
        "pass_rate": passed / total,
        "intervention_rate": 0.0,
        "avg_latency": latency / total,
    }


def compute_c2_metrics(c2):
    total = len(c2)
    passed = sum(1 for x in c2 if x["ok"])
    latency = sum(x["latency_s"] for x in c2)

    return {
        "pass_rate": passed / total,
        "intervention_rate": 1.0,
        "avg_latency": latency / total,
    }


def compute_fallback_metrics(c0, c2):
    total = len(c0)

    passed = 0
    intervention = 0
    latency = 0.0

    for tid in c0:
        r0 = c0[tid]
        r2 = c2[tid]

        if r0["ok"]:
            final_ok = True
            latency += r0["latency_s"]
        else:
            final_ok = r2["ok"]
            intervention += 1
            latency += r0["latency_s"] + r2["latency_s"]

        if final_ok:
            passed += 1

    return {
        "pass_rate": passed / total,
        "intervention_rate": intervention / total,
        "avg_latency": latency / total,
    }


def compute_c6_metrics(c6):
    total = len(c6)

    passed = sum(1 for x in c6 if x["ok"])
    repair_used = sum(1 for x in c6 if x.get("used_c6_repair"))
    remaining_failures = sum(1 for x in c6 if not x["ok"])

    latency = sum(x["latency_s"] for x in c6)

    repair_success = (repair_used - remaining_failures) / repair_used if repair_used else 0

    return {
        "pass_rate": passed / total,
        "intervention_rate": repair_used / total,
        "repair_success_rate": repair_success,
        "avg_latency": latency / total,
    }


def main():
    c0 = {x["task_id"]: x for x in load_results("runs/c0_qwen_merged/results.json")}
    c2 = {x["task_id"]: x for x in load_results("runs/c2_qwen_merged/results.json")}
    c6 = load_results("runs/c0_c6_qwen_v2_merged/results.json")

    print("\n=== FINAL METRICS ===\n")

    m_c0 = compute_c0_metrics(list(c0.values()))
    m_c2 = compute_c2_metrics(list(c2.values()))
    m_fb = compute_fallback_metrics(c0, c2)
    m_c6 = compute_c6_metrics(c6)

    results = {
        "C0": m_c0,
        "C2": m_c2,
        "Fallback": m_fb,
        "C6": m_c6,
    }

    for k, v in results.items():
        print(k)
        for kk, vv in v.items():
            print(f"  {kk}: {vv:.4f}")
        print()

    # derived comparisons
    print("=== DERIVED ===\n")

    print("C6 vs C0 gain:", m_c6["pass_rate"] - m_c0["pass_rate"])
    print("C6 vs C2 gap:", m_c2["pass_rate"] - m_c6["pass_rate"])
    print("Fallback vs C2 gap:", m_c2["pass_rate"] - m_fb["pass_rate"])

    print("\nEfficiency:")
    print("C6 saves intervention vs C2:", 1 - m_c6["intervention_rate"])
    print("Fallback saves intervention vs C2:", 1 - m_fb["intervention_rate"])


if __name__ == "__main__":
    main()