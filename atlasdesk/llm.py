"""Gemini API client: plain HTTPS (no SDK), disk cache, token and cost accounting, dry-run mode."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from .roles import PRICES

BASE_URL = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
CACHE_DIR = Path(os.environ.get("GD_CACHE_DIR", ".gd_cache"))


class GeminiError(RuntimeError):
    pass


def billing_hint(model, msg):
    import re
    if "free_tier" in msg and "limit: 0" in msg:
        return (f"Le modèle {model} n'a pas de quota gratuit : activez la facturation de votre projet Google "
                f"(AI Studio > Set up billing), ou mettez GD_MODEL_*=gemini-flash-latest dans .env")
    if "free_tier" in msg:
        q = re.search(r'"quotaValue": "(\d+)"', msg)
        d = re.search(r'"retryDelay": "(\d+)s"', msg)
        return (f"Quota gratuit atteint pour {model}" + (f" ({q.group(1)} requêtes/jour)" if q else "")
                + (f" ; remise à zéro dans ~{max(1, int(d.group(1)) // 3600)} h" if d else "") + ". Activez la facturation dans AI Studio.")
    return None


class Usage:
    def __init__(self):
        self.rows = []
        self.events = []
        self.attempts = 0

    def add(self, role, model, tin, tout, secs, *, thoughts=0, version=None, status="mesuré"):
        price = PRICES.get(version) or PRICES.get(model)
        usd = None if price is None or tin is None or tout is None else (tin * price[0] + tout * price[1]) / 1e6
        if status in ("cache local", "simulation"):
            usd = 0.0
        self.rows.append((role, model, tin, tout, usd, secs))
        self.events.append(dict(role=role, model=version or model, input=tin, output=tout,
                                thoughts=thoughts, seconds=round(secs, 2), status=status, usd=usd))

    def table(self):
        lines = ["| Rôle | Modèle | Entrée | Sortie (réflexion incluse) | USD | Secondes | État |",
                 "|---|---|---:|---:|---:|---:|---|"]
        for e in self.events:
            values = [e[k] for k in ("role", "model", "input", "output", "usd", "seconds", "status")]
            lines.append("| " + " | ".join("n/d" if v is None else str(v) for v in values) + " |")
        return "\n".join(lines + [f"\nTentatives réseau : {self.attempts}."])


class Gemini:
    """One client for every role. `dry_run` returns a placeholder instead of calling the API."""

    def __init__(self, api_key=None, dry_run=False, use_cache=True, max_calls=None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        self.dry_run = dry_run
        self.use_cache = use_cache
        self.max_calls = max_calls
        self.usage = Usage()

    def require_key(self):
        if not self.api_key:
            raise GeminiError("Clé Gemini indisponible pour cette analyse.")

    def ask(self, role, model, system, prompt, json_mode=False, schema=None):
        json_mode = json_mode or schema is not None
        key = hashlib.sha256(json.dumps([model, system, prompt, json_mode, schema]).encode()).hexdigest()[:24]
        cpath = CACHE_DIR / f"{key}.json"
        if self.use_cache and cpath.exists() and not self.dry_run:
            hit = json.loads(cpath.read_text(encoding="utf-8"))
            self.usage.add(role + " (cached)", model, 0, 0, 0.0, status="cache local")
            return hit["text"]
        if self.dry_run:
            text = f"[dry-run: {role} on {model}; prompt was {len(prompt):,} chars]"
            if json_mode:
                text = json.dumps({"dry_run": True, "role": role, "verdict": "NO-GO", "reasons": ["dry run, no model called"]})
            self.usage.add(role + " (dry-run, input estimate)", model, None, 0, 0.0, status="simulation")
            return text
        self.require_key()
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            # Gemini 4 ignores temperature/top_p/top_k, so none are sent.
            "generationConfig": {},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
            if schema:  # structured output: the API enforces the shape, Python still validates
                body["generationConfig"]["responseSchema"] = schema
        req = urllib.request.Request(
            f"{BASE_URL}/models/{model}:generateContent",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
        )
        attempts_allowed = 1 if role == "lecture" else 4
        for attempt in range(attempts_allowed):
            if self.max_calls is not None and self.usage.attempts >= self.max_calls:
                raise GeminiError("Budget de tentatives Gemini atteint")
            self.usage.attempts += 1
            started = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = json.loads(r.read())
                break
            except urllib.error.HTTPError as e:
                self.usage.add(role, model, None, None, time.monotonic() - started, thoughts=None, status=f"HTTP {e.code}")
                msg = e.read().decode(errors="ignore")[:400]
                if e.code in (429, 500, 503) and attempt + 1 < attempts_allowed and (self.max_calls is None or self.usage.attempts < self.max_calls):
                    time.sleep(2 ** attempt * 3)
                    continue
                raise GeminiError(billing_hint(model, msg) or f"Gemini API error {e.code} for {model} ({role}): {msg[:200]}")
            except OSError:
                self.usage.add(role, model, None, None, time.monotonic() - started, thoughts=None, status="erreur réseau")
                raise
        cand = (data.get("candidates") or [{}])[0]
        text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
        um = data.get("usageMetadata", {})
        self.usage.add(role, model, um.get("promptTokenCount"), um["candidatesTokenCount"] + um.get("thoughtsTokenCount", 0) if "candidatesTokenCount" in um else None, time.monotonic() - started, thoughts=um.get("thoughtsTokenCount", 0), version=data.get("modelVersion"), status="mesuré" if um else "consommation inconnue")
        if self.use_cache:
            CACHE_DIR.mkdir(exist_ok=True)
            cpath.write_text(json.dumps({"model": model, "text": text}), encoding="utf-8")
        return text


def parse_json(text):
    """Models sometimes wrap JSON in ``` fences; strip them before parsing."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        return {"verdict": "NO-GO", "reasons": ["model returned unparseable JSON"], "raw": text[:2000]}
