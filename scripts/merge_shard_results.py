import argparse
import json
import os


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", required=True, help="Paths to shard results.json files")
    parser.add_argument("--out-dir", required=True, help="Directory to write merged results")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    merged = []
    for path in args.inputs:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            merged.extend(data)

    merged = sorted(merged, key=lambda x: x["task_id"])

    with open(os.path.join(args.out_dir, "results.json"), "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)

    total = len(merged)
    passed = sum(1 for r in merged if r["ok"])
    summary = {
        "total": total,
        "passed": passed,
        "pass_rate": (passed / float(total)) if total else 0.0,
        "retried": sum(1 for r in merged if r.get("used_retry")),
        "condition": merged[0]["condition"] if merged else None,
    }

    with open(os.path.join(args.out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("Merged {0} records".format(total))
    print("Summary:", summary)
    print("Output dir:", args.out_dir)


if __name__ == "__main__":
    main()