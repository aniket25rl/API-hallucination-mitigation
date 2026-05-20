import argparse
import csv
import json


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--c0", required=True)
    parser.add_argument("--c2", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)
    c0 = load_results(args.c0)
    c2 = load_results(args.c2)

    common_ids = sorted(set(tasks.keys()) & set(c0.keys()) & set(c2.keys()))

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
            "c0_ok",
            "c2_ok",
            "needs_c2",
        ])

        for task_id in common_ids:
            t = tasks[task_id]
            c0_ok = 1 if c0[task_id]["ok"] else 0
            c2_ok = 1 if c2[task_id]["ok"] else 0
            needs_c2 = 1 if (c0_ok == 0 and c2_ok == 1) else 0

            writer.writerow([
                task_id,
                t.get("service"),
                t.get("target_api"),
                t.get("freq_bucket"),
                t.get("variant_id"),
                t.get("num_required_params"),
                t.get("num_optional_params"),
                c0_ok,
                c2_ok,
                needs_c2,
            ])

    print("Wrote dataset with", len(common_ids), "rows to", args.out)


if __name__ == "__main__":
    main()