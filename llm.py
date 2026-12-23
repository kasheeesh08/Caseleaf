"""Local model transport shared by the assistant and the legacy candidate picker."""

import json
import os
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from configuration import ollama_address


class ModelUnavailable(RuntimeError):
    pass


class ModelTimeout(ModelUnavailable):
    pass


class InvalidModelResponse(RuntimeError):
    pass


@dataclass(frozen=True)
class Completion:
    text: str
    tokens: int = 0
    load_ms: float | None = None


class LLMProvider(Protocol):
    def health(self) -> dict: ...
    def generate(self, system: str, prompt: str, schema: dict | str) -> Completion: ...


class Ollama:
    def __init__(self, model: str, timeout: float, cpu_only: bool = False, address: str = "http://127.0.0.1:11434"):
        self.model = model.strip()
        self.timeout = timeout
        self.cpu_only = cpu_only
        self.address = ollama_address(address)

    def _request(self, method, endpoint, timeout, **kwargs):
        try:
            with httpx.Client(base_url=self.address, trust_env=False, timeout=timeout, follow_redirects=False) as client:
                response = client.request(method, endpoint, **kwargs)
                response.raise_for_status()
        except httpx.TimeoutException as error:
            raise ModelTimeout from error
        except httpx.HTTPError as error:
            raise ModelUnavailable from error
        try:
            payload = response.json()
        except ValueError as error:
            raise InvalidModelResponse from error
        if not isinstance(payload, dict):
            raise InvalidModelResponse
        return payload

    def health(self):
        result = {"provider": "ollama", "model": self.model, "available": False}
        if not self.model:
            return {**result, "status": "not_configured"}
        if re.search(r"(?:^|[:/-])cloud(?:$|[:/-])", self.model, re.I):
            return {**result, "status": "model_not_local"}
        try:
            tags = self._request("GET", "/api/tags", min(self.timeout, 2)).get("models")
        except (ModelUnavailable, InvalidModelResponse):
            return {**result, "status": "ollama_unavailable"}
        name = self.model if ":" in self.model else f"{self.model}:latest"
        if isinstance(tags, list):
            for tag in tags:
                if (isinstance(tag, dict) and tag.get("name") == name
                        and not tag.get("remote_model") and not tag.get("remote_host")
                        and isinstance(tag.get("details"), dict) and tag["details"].get("format") == "gguf"):
                    return {**result, "available": True, "status": "ready", "digest": tag.get("digest")}
        return {**result, "status": "model_not_local"}

    def generate(self, system, prompt, schema):
        return self._generate(system, prompt, schema, 512)

    def generate_compact(self, system, prompt, schema):
        return self._generate(system, prompt, schema, 96, keep_alive="10m")

    def _generate(self, system, prompt, schema, token_limit, **extra):
        options = {"temperature": 0, "num_ctx": 4096, "num_predict": token_limit}
        if self.cpu_only:
            options["num_gpu"] = 0
        payload = self._request("POST", "/api/generate", self.timeout, json={
            "model": self.model,
            "system": system,
            "prompt": prompt,
            "format": schema,
            "stream": False,
            "options": options,
            **extra,
        })
        response = payload.get("response")
        if not isinstance(response, str) or not response or payload.get("done_reason") == "length":
            raise InvalidModelResponse
        counts = [payload.get(key) for key in ("prompt_eval_count", "eval_count")]
        load = payload.get("load_duration")
        return Completion(response, sum(value for value in counts if type(value) is int and value >= 0),
                          round(load / 1e6, 2) if type(load) is int and load >= 0 else None)


def configured_provider(model):
    try:
        timeout = float(os.getenv("CASELEAF_LLM_TIMEOUT", "60"))
    except ValueError:
        timeout = 60
    return Ollama(
        model, timeout if 0 < timeout <= 600 else 60,
        cpu_only=os.getenv("CASELEAF_OLLAMA_CPU_ONLY") == "1",
        address=os.getenv("CASELEAF_OLLAMA_URL") or "http://127.0.0.1:11434",
    )
