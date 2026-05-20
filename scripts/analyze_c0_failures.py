import json
import collections
import argparse


def load_tasks(path):
    tasks = {}
    with open(path, "r") as f:
        for line in f:
            obj = json.loads(line)
            tasks[obj["task_id"]] = obj
    return tasks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--results", required=True)
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)

    with open(args.results, "r") as f:
        results = json.load(f)

    total = len(results)
    failures = [r for r in results if not r["ok"]]

    print("\n=== BASIC STATS ===")
    print("Total:", total)
    print("Failures:", len(failures))
    print("Failure rate:", len(failures) / total)

    # Failure type breakdown
    failure_types = collections.Counter()
    service_failures = collections.Counter()
    freq_failures = collections.Counter()
    param_count_failures = []

    for r in failures:
        task = tasks[r["task_id"]]

        # Issue types
        for issue in r["issues"]:
            if "Missing required params" in issue:
                failure_types["missing_required"] += 1
            elif "Invalid params" in issue:
                failure_types["invalid_params"] += 1
            elif "Target API" in issue:
                failure_types["wrong_target"] += 1
            elif "not valid Python" in issue:
                failure_types["syntax_error"] += 1
            else:
                failure_types["other"] += 1

        # Service
        service_failures[task["service"]] += 1

        # Frequency bucket
        freq_failures[task["freq_bucket"]] += 1

        # Param counts
        param_count_failures.append(task["num_required_params"])

    print("\n=== FAILURE TYPES ===")
    for k, v in failure_types.most_common():
        print(k, v)

    print("\n=== FAILURE BY FREQ ===")
    for k, v in freq_failures.items():
        print(k, v)

    print("\n=== TOP SERVICES BY FAILURE ===")
    for k, v in service_failures.most_common(10):
        print(k, v)

    print("\n=== PARAM COUNT ANALYSIS ===")
    if param_count_failures:
        avg = sum(param_count_failures) / len(param_count_failures)
        print("avg_required_params (failed):", avg)


if __name__ == "__main__":
    main()