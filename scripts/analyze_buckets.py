import json
from collections import defaultdict, Counter
import sys

def main(results_path):
    with open(results_path, "r", encoding="utf-8") as f:
        results = json.load(f)

    bucket_totals = defaultdict(int)
    bucket_pass = defaultdict(int)
    bucket_failures = defaultdict(list)
    failure_types = defaultdict(Counter)

    for r in results:
        bucket = r.get("freq_bucket", "unknown")
        bucket_totals[bucket] += 1

        if r["ok"]:
            bucket_pass[bucket] += 1
        else:
            bucket_failures[bucket].append(r)

            for issue in r["issues"]:
                if "Non-existent API" in issue:
                    failure_types[bucket]["wrong_api_name"] += 1
                elif "Missing required params" in issue:
                    failure_types[bucket]["missing_required_params"] += 1
                elif "Invalid params" in issue:
                    failure_types[bucket]["invalid_params"] += 1
                elif "not valid Python" in issue:
                    failure_types[bucket]["not_valid_python"] += 1
                elif "Target API" in issue:
                    failure_types[bucket]["wrong_target_call"] += 1
                else:
                    failure_types[bucket]["other"] += 1

    print("\n=== PASS RATES ===")
    for bucket in sorted(bucket_totals.keys()):
        total = bucket_totals[bucket]
        passed = bucket_pass[bucket]
        rate = passed / total if total else 0
        print(f"{bucket:>6}: {passed}/{total}  ({rate:.3%})")

    print("\n=== FAILURE BREAKDOWN ===")
    for bucket in sorted(failure_types.keys()):
        print(f"\nBucket: {bucket}")
        for k, v in failure_types[bucket].most_common():
            print(f"  {k:25s}: {v}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python analyze_buckets.py <results.json>")
        sys.exit(1)

    main(sys.argv[1])