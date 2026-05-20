from dataclasses import dataclass
from typing import Literal, Optional

@dataclass
class Task:
    task_id: str
    tier: Literal["A", "B", "C"]
    provider: Literal["aws"]
    service: str
    target_api: str
    prompt: str
    variant_id
    freq_bucket: Optional[Literal["high", "low"]] = None