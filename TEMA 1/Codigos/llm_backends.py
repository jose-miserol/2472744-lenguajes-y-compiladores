"""Adaptador opcional para un LLM local servido con llama.cpp (llama-server).

NOTA: no se probo contra un servidor real durante la entrega; el contrato usado es el
endpoint POST /completion con los campos `prompt`, `grammar`, `temperature`, `n_predict`.
La salida se limita por gramatica GBNF y se vuelve a verificar en el orquestador.
"""
from __future__ import annotations

import json
import urllib.request
from typing import Dict


class LlamaCppBackend:
    def __init__(self, base_url: str, grammar: str, n_predict: int = 512, timeout: int = 120):
        self.url = base_url.rstrip("/") + "/completion"
        self.grammar = grammar
        self.n_predict = n_predict
        self.timeout = timeout

    def __call__(self, prompt: str, grounding: Dict) -> str:
        payload = {
            "prompt": prompt,
            "grammar": self.grammar,
            "temperature": 0.0,
            "n_predict": self.n_predict,
        }
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))["content"]
