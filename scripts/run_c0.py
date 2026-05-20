import argparse
import json
import os
import time

from tasks.load_tasks import load_tasks_jsonl
from generation.backends import DummyBackend, OllamaBackend
from generation.runner import run_condition


def select_shard(tasks, shard_index, num_shards):
    if num_shards <= 1:
        return tasks
    selected = []
    for i, task in enumerate(tasks):
        if i % num_shards == shard_index:
            selected.append(task)
    return selected


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True, help="Path to tasks .jsonl file")
    p.add_argument("--aws_index", required=True, help="Path to AWS index .json file")
    p.add_argument("--out", default=None, help="Output directory for run artifacts")
    p.add_argument("--condition", choices=["c0", "c2"], default="c0")
    p.add_argument(
        "--backend",
        choices=["dummy", "heuristic", "ollama"],
        default="dummy",
        help="Which backend to use",
    )
    p.add_argument("--model", default="qwen2.5-coder:7b")
    p.add_argument("--temp", type=float, default=0.0)
    p.add_argument("--max-tokens", type=int, default=64)
    p.add_argument("--shard-index", type=int, default=0)
    p.add_argument("--num-shards", type=int, default=1)
    p.add_argument("--progress-every", type=int, default=25)
    p.add_argument("--enable-c6-repair", action="store_true")

    args = p.parse_args()

    if args.shard_index < 0 or args.shard_index >= args.num_shards:
        raise RuntimeError("shard-index must be in [0, num-shards)")

    tasks = load_tasks_jsonl(args.tasks)
    tasks = select_shard(tasks, args.shard_index, args.num_shards)

    with open(args.aws_index, "r", encoding="utf-8") as f:
        aws_index = json.load(f)

    shard_suffix = "shard{0}of{1}".format(args.shard_index, args.num_shards)
    out_dir = args.out or os.path.join(
        "runs",
        "{0}_{1}_{2}".format(args.condition, shard_suffix, int(time.time()))
    )

    if args.backend == "dummy":
        backend = DummyBackend()
    elif args.backend == "heuristic":
        backend = HeuristicBackend()
    elif args.backend == "ollama":
        backend = OllamaBackend(
            model=args.model,
            temperature=args.temp,
            max_tokens=args.max_tokens,
        )
    else:
        raise RuntimeError("Unsupported backend: {0}".format(args.backend))

    print(
        "Starting run | condition={0} | model={1} | shard={2}/{3} | tasks={4} | c6_repair={5}".format(
            args.condition,
            args.model,
            args.shard_index,
            args.num_shards,
            len(tasks),
            args.enable_c6_repair,
        ),
        flush=True,
    )

    summary = run_condition(
        tasks=tasks,
        backend=backend,
        aws_index=aws_index,
        out_dir=out_dir,
        condition=args.condition,
        progress_every=args.progress_every,
        shard_label=shard_suffix,
        enable_c6_repair=args.enable_c6_repair,
    )
    print("Summary:", summary)
    print("Artifacts in:", out_dir)


if __name__ == "__main__":
    main()