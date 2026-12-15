"""Where ARES's intelligence comes from: a model on this laptop, or an online provider with an API key.

Backends
- ollama          the local Ollama engine (native API, schema-constrained replies)
- openai_compat   any server that speaks the OpenAI chat API: local apps (LM Studio, Jan, llama.cpp,
                  vLLM, LocalAI, GPT4All) and online providers (OpenAI, Gemini, Grok, OpenRouter,
                  DeepSeek, Mistral, Groq)
- anthropic       Claude, through Anthropic's official Python SDK

API keys are kept in Windows Credential Manager, never in config files or logs. When an online
provider is chosen, what the user says (and the list of ARES's tools) is sent to that provider.
"""
from __future__ import annotations

import ctypes
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import winutil

# ---------------------------------------------------------------- catalogue
LOCAL_SERVERS = [   # (id, label, port) for OpenAI-compatible apps that run on this laptop
    ("lmstudio", "LM Studio", 1234), ("jan", "Jan", 1337), ("llamacpp", "llama.cpp server", 8080),
    ("vllm", "vLLM", 8000), ("gpt4all", "GPT4All", 4891), ("localai", "LocalAI", 8081),
]
LOCAL_APPS = {      # where these apps install themselves, to say "installed but not running"
    "ollama": [r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"],
    "lmstudio": [r"%LOCALAPPDATA%\Programs\LM Studio\LM Studio.exe", r"%LOCALAPPDATA%\Programs\lm-studio\LM Studio.exe"],
    "jan": [r"%LOCALAPPDATA%\Programs\jan\Jan.exe", r"%LOCALAPPDATA%\Programs\Jan\Jan.exe"],
    "gpt4all": [r"%USERPROFILE%\gpt4all\bin\chat.exe"],
}
CLOUD = {
    "openai": {"label": "OpenAI (ChatGPT models)", "kind": "openai_compat", "base": "https://api.openai.com/v1",
               "keys": "https://platform.openai.com/api-keys"},
    "anthropic": {"label": "Anthropic (Claude)", "kind": "anthropic", "base": "https://api.anthropic.com",
                  "keys": "https://console.anthropic.com/settings/keys", "default": "claude-opus-5-5"},
    "gemini": {"label": "Google Gemini", "kind": "openai_compat",
               "base": "https://generativelanguage.googleapis.com/v1beta/openai", "keys": "https://aistudio.google.com/apikey"},
    "xai": {"label": "xAI Grok", "kind": "openai_compat", "base": "https://api.x.ai/v1", "keys": "https://console.x.ai"},
    "openrouter": {"label": "OpenRouter (hundreds of models)", "kind": "openai_compat", "base": "https://openrouter.ai/api/v1",
                   "keys": "https://openrouter.ai/keys"},
    "deepseek": {"label": "DeepSeek", "kind": "openai_compat", "base": "https://api.deepseek.com/v1",
                 "keys": "https://platform.deepseek.com/api_keys"},
    "mistral": {"label": "Mistral", "kind": "openai_compat", "base": "https://api.mistral.ai/v1",
                "keys": "https://console.mistral.ai/api-keys"},
    "groq": {"label": "Groq (very fast)", "kind": "openai_compat", "base": "https://api.groq.com/openai/v1",
             "keys": "https://console.groq.com/keys"},
}


class ProviderError(RuntimeError):
    """A problem the user can act on (wrong key, no credit, server not running). The message is shown."""


# ---------------------------------------------------------------- API keys in Windows Credential Manager
class _Cred(ctypes.Structure):
    _fields_ = [("Flags", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TargetName", ctypes.c_wchar_p),
                ("Comment", ctypes.c_wchar_p), ("LastWritten", ctypes.c_uint64), ("CredentialBlobSize", ctypes.c_uint32),
                ("CredentialBlob", ctypes.c_void_p), ("Persist", ctypes.c_uint32), ("AttributeCount", ctypes.c_uint32),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", ctypes.c_wchar_p), ("UserName", ctypes.c_wchar_p)]


def _target(provider: str) -> str:
    return f"ARES:{provider}"


def store_secret(target: str, value: str) -> None:
    """Keep a secret (API key, account token, app password) in Windows Credential Manager."""
    if not winutil.IS_WIN:
        raise ProviderError("Secrets can only be stored on Windows.")
    blob = value.encode("utf-16-le")
    buffer = ctypes.create_string_buffer(blob, len(blob))
    cred = _Cred(Type=1, TargetName=target, CredentialBlobSize=len(blob),
                 CredentialBlob=ctypes.cast(buffer, ctypes.c_void_p), Persist=2, UserName="ARES")
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(cred), 0):
        raise ProviderError("Windows Credential Manager refused to store it.")


def read_secret(target: str) -> str | None:
    if not winutil.IS_WIN:
        return None
    pointer = ctypes.POINTER(_Cred)()
    if not ctypes.windll.advapi32.CredReadW(target, 1, 0, ctypes.byref(pointer)):
        return None
    try:
        cred = pointer.contents
        return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
    finally:
        ctypes.windll.advapi32.CredFree(pointer)


def delete_secret(target: str) -> None:
    if winutil.IS_WIN:
        ctypes.windll.advapi32.CredDeleteW(target, 1, 0)


def save_key(provider: str, key: str) -> None:
    if provider not in CLOUD:
        raise ProviderError("Unknown provider.")
    key = key.strip()
    if not 8 <= len(key) <= 400 or any(c.isspace() for c in key):
        raise ProviderError("That does not look like an API key.")
    store_secret(_target(provider), key)


def load_key(provider: str) -> str | None:
    return read_secret(_target(provider))


def forget_key(provider: str) -> None:
    delete_secret(_target(provider))


def key_hint(provider: str) -> str:
    key = load_key(provider)
    return f"…{key[-4:]}" if key else ""


# ---------------------------------------------------------------- discovery on this laptop
def _get_json(url: str, timeout: float, headers: dict | None = None) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "ARES", **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read().decode("utf-8"))


def _installed(app: str) -> bool:
    return any(Path(os.path.expandvars(p)).exists() for p in LOCAL_APPS.get(app, []))


def discover(ollama_url: str = "http://127.0.0.1:11434") -> list[dict]:
    """Model engines on this laptop: which are running and which models each has."""
    found = []
    try:
        tags = _get_json(ollama_url.rstrip("/") + "/api/tags", 0.8)
        models = [m.get("name", "") for m in tags.get("models", []) if m.get("name")]
        found.append({"id": "ollama", "label": "Ollama", "running": True, "base": ollama_url, "models": models})
    except Exception:
        found.append({"id": "ollama", "label": "Ollama", "running": False, "installed": _installed("ollama"),
                      "base": ollama_url, "models": []})
    for app, label, port in LOCAL_SERVERS:
        base = f"http://127.0.0.1:{port}/v1"
        try:
            data = _get_json(base + "/models", 0.4)
            models = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
            found.append({"id": app, "label": label, "running": True, "base": base, "models": models})
        except Exception:
            if _installed(app):
                found.append({"id": app, "label": label, "running": False, "installed": True, "base": base, "models": []})
    return found


def list_cloud_models(provider: str) -> list[str]:
    """The models an API key can use, straight from the provider."""
    spec = CLOUD.get(provider)
    if not spec:
        raise ProviderError("Unknown provider.")
    key = load_key(provider)
    if not key:
        raise ProviderError("Add the API key first.")
    if spec["kind"] == "anthropic":
        client = _anthropic_client(key)
        anthropic = _anthropic()
        try:
            return [m.id for m in client.models.list(limit=100)]
        except anthropic.AuthenticationError:
            raise ProviderError("Anthropic did not accept that key.") from None
        except anthropic.APIConnectionError:
            raise ProviderError("Could not reach Anthropic. Check the internet connection.") from None
        except anthropic.APIStatusError as error:
            raise ProviderError(f"Anthropic answered {error.status_code}.") from None
    try:
        data = _get_json(spec["base"] + "/models", 15, {"Authorization": f"Bearer {key}"})
    except urllib.error.HTTPError as error:
        raise ProviderError("The provider did not accept that key." if error.code in (401, 403)
                            else f"The provider answered {error.code}.") from None
    except OSError:
        raise ProviderError("Could not reach the provider. Check the internet connection.") from None
    ids = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
    return sorted(i.removeprefix("models/") for i in ids)


# ---------------------------------------------------------------- calling a model
def _anthropic():
    try:
        import anthropic
    except ImportError:
        raise ProviderError("The Claude connector is not installed. Reinstall ARES with the installer.") from None
    return anthropic


def _anthropic_client(key: str):
    return _anthropic().Anthropic(api_key=key, max_retries=1, timeout=60)


def _strict_schema(schema: dict) -> dict:
    """Anthropic structured outputs need additionalProperties: false on every object."""
    if not isinstance(schema, dict):
        return schema
    out = {k: _strict_schema(v) if isinstance(v, dict) else v for k, v in schema.items()}
    if "properties" in out:
        out["properties"] = {k: _strict_schema(v) for k, v in out["properties"].items()}
    if out.get("type") == "object":
        out["additionalProperties"] = False
        out.setdefault("required", [])
    if isinstance(out.get("items"), dict):
        out["items"] = _strict_schema(out["items"])
    return out


def is_local(cfg) -> bool:
    return cfg["llm"].get("provider", "ollama") not in CLOUD


def complete(cfg, system: str, messages: list[dict], schema: dict) -> str:
    """One schema-constrained reply as JSON text, from whichever backend is selected."""
    llm = cfg["llm"]
    provider = llm.get("provider", "ollama")
    model = llm.get("model", "")
    if provider in CLOUD:
        spec = CLOUD[provider]
        key = load_key(provider)
        if not key:
            raise ProviderError(f"No API key is stored for {spec['label']}.")
        if spec["kind"] == "anthropic":
            return _complete_anthropic(key, model, system, messages, schema)
        return _complete_openai(spec["base"], key, model, system, messages, schema)
    base = llm.get("base_url") or ""
    host = urlsplit(base).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ProviderError("A local model server must be on this computer.")
    return _complete_openai(base, None, model, system, messages, schema)


def _complete_anthropic(key: str, model: str, system: str, messages: list[dict], schema: dict) -> str:
    anthropic = _anthropic()
    client = _anthropic_client(key)
    try:
        # Low effort keeps spoken replies quick; the server-side fallback re-runs a declined request
        # on another Claude model inside the same call.
        response = client.beta.messages.create(
            model=model or CLOUD["anthropic"]["default"],
            max_tokens=2000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=system,
            messages=[m for m in messages if m["role"] in ("user", "assistant")],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _strict_schema(schema)}},
        )
    except anthropic.AuthenticationError:
        raise ProviderError("Anthropic did not accept the API key. Update it in Intelligence.") from None
    except anthropic.PermissionDeniedError:
        raise ProviderError("This Anthropic key is not allowed to use that model.") from None
    except anthropic.RateLimitError:
        raise ProviderError("Anthropic is rate-limiting this key. Try again in a moment.") from None
    except anthropic.APIConnectionError:
        raise ProviderError("Could not reach Anthropic. Check the internet connection.") from None
    except anthropic.APIStatusError as error:
        raise ProviderError(f"Anthropic answered {error.status_code}.") from None
    if response.stop_reason == "refusal":
        return json.dumps({"tool": "none", "args": {}, "reply": "I can't help with that one."})
    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text:
        raise ProviderError("Claude returned an empty answer.")
    return text


def _complete_openai(base: str, key: str | None, model: str, system: str, messages: list[dict], schema: dict) -> str:
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "temperature": 0,
        "max_tokens": 600,
        "response_format": {"type": "json_schema", "json_schema": {"name": "ares_reply", "schema": schema, "strict": False}},
    }
    headers = {"Content-Type": "application/json", "User-Agent": "ARES"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    timeout = 90 if key else 180

    def post(payload: dict) -> dict:
        request = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=json.dumps(payload).encode("utf-8"),
                                         headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read().decode("utf-8"))

    try:
        try:
            data = post(body)
        except urllib.error.HTTPError as error:
            if error.code != 400:
                raise
            # Some servers only support plain JSON mode; the reply is still validated afterwards.
            body["response_format"] = {"type": "json_object"}
            body["messages"][0]["content"] = system + "\nReply with one JSON object only."
            data = post(body)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise ProviderError("The provider did not accept the API key. Update it in Intelligence.") from None
        if error.code == 402:
            raise ProviderError("The provider says this account has no credit left.") from None
        if error.code == 429:
            raise ProviderError("The provider is rate-limiting this key. Try again in a moment.") from None
        raise ProviderError(f"The model server answered {error.code}.") from None
    except OSError:
        raise ProviderError("Could not reach the model server." + (" Check the internet connection." if key else
                            " Is the app still running?")) from None
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise ProviderError("The model server sent an answer ARES could not read.") from None
