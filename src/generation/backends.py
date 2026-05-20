from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Dict, Any
import requests, time

@dataclass
class GenResult:
    text: str
    meta: Dict[str, Any]

class ModelBackend(ABC):
    @abstractmethod
    def generate(self, prompt: str, **kwargs) -> GenResult:
        raise NotImplementedError

class DummyBackend(ModelBackend):
    """
    For testing the pipeline without any LLM.
    Returns a placeholder completion that *will usually fail validation*.
    """
    def generate(self, prompt: str, **kwargs) -> GenResult:
        completion = "None  # TODO: implement\n"
        return GenResult(text=completion, meta={"backend": "dummy"})

# OllamaBackend snippet (verify in your file)
class OllamaBackend(ModelBackend):
    """
    Local backend using Ollama HTTP API (http://localhost:11434).
    Compatible with Python 3.8.
    """
    def __init__(self, model="qwen2.5-coder:7b", temperature=0.0, max_tokens=128):
        self.model = model
        self.temperature = float(temperature)
        self.max_tokens = int(max_tokens)

    def generate(self, prompt: str, **kwargs) -> GenResult:
        start = time.time()
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens,
            },
        }
        resp = requests.post("http://localhost:11434/api/generate", json=payload, timeout=300)
        resp.raise_for_status()
        data = resp.json()
        text = data.get("response", "")
        meta = {
            "backend": "ollama",
            "model": self.model,
            "latency_s": time.time() - start,
            "done_reason": data.get("done_reason"),
            "eval_count": data.get("eval_count"),
            "prompt_eval_count": data.get("prompt_eval_count"),
        }
        return GenResult(text=text, meta=meta)