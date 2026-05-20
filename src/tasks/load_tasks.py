import json
from typing import List
from tasks.schema import Task


def load_tasks_jsonl(path: str) -> List[Task]:
    tasks: List[Task] = []

    allowed_fields = {
        "task_id",
        "tier",
        "provider",
        "service",
        "target_api",
        "prompt",
        "freq_bucket",
    }

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            obj = json.loads(line)

            # Filter only fields Task expects
            filtered = {k: v for k, v in obj.items() if k in allowed_fields}

            tasks.append(Task(**filtered))

    return tasks