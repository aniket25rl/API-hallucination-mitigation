import json
import pandas as pd


def load_results(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {x["task_id"]: x for x in data}


def load_router(path, threshold=0.5):
    df = pd.read_csv(path)
    if "pred" in df.columns:
        return dict(zip(df["task_id"], df["pred"].astype(int)))
    return dict(zip(df["task_id"], (df["prob"] >= threshold).astype(int)))


def main():
    c0 = load_results("runs/c0_qwen_merged/results.json")
    c2 = load_results("runs/c2_qwen_merged/results.json")
    c6 = load_results("runs/c0_c6_qwen_v2_merged/results.json")
    router_pred = load_router("runs/router_probs_full.csv", threshold=0.5)

    fp_total = 0
    fp_overaugment = 0
    fp_c0_fail_c2_fail = 0

    fp_overaugment_c6_ok = 0
    fp_c0_fail_c2_fail_c6_ok = 0

    for tid in c0:
        pred_c2 = router_pred[tid] == 1
        c0_ok = bool(c0[tid]["ok"])
        c2_ok = bool(c2[tid]["ok"])
        c6_ok = bool(c6[tid]["ok"])

        needs_c2 = (not c0_ok) and c2_ok

        # classifier FP: predicted 1, label 0
        if pred_c2 and not needs_c2:
            fp_total += 1

            if c0_ok:
                fp_overaugment += 1
                if c6_ok:
                    fp_overaugment_c6_ok += 1
            else:
                # c0 failed and c2 also failed
                fp_c0_fail_c2_fail += 1
                if c6_ok:
                    fp_c0_fail_c2_fail_c6_ok += 1

    print("\n=== ROUTER FP DECOMPOSITION ===\n")
    print("FP total:", fp_total)
    print("  over-augmentation (router chose C2, but C0 already ok):", fp_overaugment)
    print("  c0_fail_and_c2_fail (router chose C2, but augmentation could not help):", fp_c0_fail_c2_fail)

    print("\n=== C6 EFFECT ON FP CASES ===\n")
    print("over-augmentation cases where C0+C6 succeeds:", fp_overaugment_c6_ok)
    print("c0_fail_and_c2_fail cases where C0+C6 succeeds:", fp_c0_fail_c2_fail_c6_ok)

    if fp_total:
        print("\nShares:")
        print("  over-augmentation share:", fp_overaugment / fp_total)
        print("  c0_fail_and_c2_fail share:", fp_c0_fail_c2_fail / fp_total)


if __name__ == "__main__":
    main()