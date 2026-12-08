"""Explicit provider routing. No automatic cross-provider or paid fallback."""
from __future__ import annotations

import importlib
import importlib.util
import os
from dataclasses import dataclass
from typing import Mapping


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class Provider:
    module: str
    class_name: str
    model_env: str
    key_envs: tuple[str, ...]
    default_model: str | None


PROVIDERS = {
    "gemini": Provider("langchain_google_genai", "ChatGoogleGenerativeAI", "GEMINI_MODEL",
                       ("GOOGLE_API_KEY", "GEMINI_API_KEY"), "gemini-3.8-flash"),
    "groq": Provider("langchain_groq", "ChatGroq", "GROQ_MODEL",
                     ("GROQ_API_KEY",), "openai/gpt-oss-120b"),
    "openrouter": Provider("langchain_openai", "ChatOpenAI", "OPENROUTER_MODEL",
                           ("OPENROUTER_API_KEY",), "openrouter/free"),
    "deepseek": Provider("langchain_deepseek", "ChatDeepSeek", "DEEPSEEK_MODEL",
                         ("DEEPSEEK_API_KEY",), "deepseek-chat"),
    "anthropic": Provider("langchain_anthropic", "ChatAnthropic", "ANTHROPIC_MODEL",
                          ("ANTHROPIC_API_KEY",), None),
    "openai": Provider("langchain_openai", "ChatOpenAI", "OPENAI_MODEL",
                       ("OPENAI_API_KEY",), "gpt-4.1"),
}
MODEL_BACKENDS = frozenset({"gemini", "groq", "openrouter", "deepseek", "openai", "anthropic"})
BACKENDS = tuple(sorted(MODEL_BACKENDS | {"claude", "codex", "minimax", "deepseek-harness"}))
ALIASES = {"google_genai": "gemini", "google": "gemini"}


def resolve_model(spec: str, env: Mapping[str, str] | None = None) -> tuple[str, str]:
    env = os.environ if env is None else env
    name, separator, model = spec.strip().partition(":")
    name = ALIASES.get(name, name)
    if name not in PROVIDERS:
        raise ConfigurationError("Unknown model provider; choose " + ", ".join(PROVIDERS))
    definition = PROVIDERS[name]
    model = model.strip() if separator else env.get(definition.model_env, "").strip() or definition.default_model
    if not model:
        raise ConfigurationError(f"Set {definition.model_env} or specify {name}:MODEL_ID")
    # Explicit opt-in prevents a typo from silently routing free-model experiments to paid models.
    if name == "openrouter" and model != "openrouter/free" and not model.endswith(":free"):
        if env.get("OPENROUTER_ALLOW_PAID", "").lower() != "true":
            raise ConfigurationError("Choose an OpenRouter :free model, or explicitly set OPENROUTER_ALLOW_PAID=true")
    return name, model


def credential(name: str, env: Mapping[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    definition = PROVIDERS[name]
    for key in definition.key_envs:
        if env.get(key, "").strip():
            return env[key].strip()
    raise ConfigurationError("Missing API key: " + " or ".join(definition.key_envs))


def make_model(spec: str, *, api_key: str | None = None):
    name, model = resolve_model(spec)
    api_key = api_key or credential(name)
    definition = PROVIDERS[name]
    try:
        cls = getattr(importlib.import_module(definition.module), definition.class_name)
    except ImportError as exc:
        raise ConfigurationError(f"Install project dependencies; missing {definition.module}") from exc
    kwargs = {"model": model, "api_key": api_key, "max_retries": 0,
              "timeout": 90, "max_tokens": 4096}
    if name == "gemini":
        # Do not inherit a Vertex configuration from the host's environment.
        kwargs["vertexai"] = False
    elif name == "openai":
        kwargs.pop("max_tokens", None)
        kwargs.update(base_url="https://api.openai.com/v1", use_responses_api=os.getenv("OPENAI_API_MODE", "chat") == "responses", max_completion_tokens=8192)
    elif name == "openrouter":
        kwargs.update(base_url="https://openrouter.ai/api/v1", use_responses_api=False,
                      extra_body={"provider": {"require_parameters": True}})
    return cls(**kwargs)


def provider_status() -> list[dict]:
    """Local configuration only; never calls APIs or prints credentials."""
    rows = []
    for name, definition in PROVIDERS.items():
        try:
            _, model = resolve_model(name)
            problem = None
        except ConfigurationError as exc:
            model, problem = None, str(exc)
        try:
            credential(name)
            configured = True
        except ConfigurationError:
            configured = False
        rows.append({"provider": name, "model": model, "key_configured": configured,
                     "integration_installed": importlib.util.find_spec(definition.module) is not None,
                     "configuration_error": problem})
    return rows


def public_error(exc: Exception) -> dict:
    """Return safe, actionable errors without SDK request bodies."""
    from spatial_harness.agent.progress_budget import ProgressBudgetExceeded
    if isinstance(exc,ProgressBudgetExceeded):
        return {'ok':False,'error_code':'agent_progress_budget','error':str(exc)}
    if type(exc).__name__ == "GraphRecursionError":
        return {"ok": False, "error_code": "agent_step_limit",
                "error": "Agent 达到执行步数上限，未完成修改。原场景已保留；请查看工具记录后重试。"}
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in (402, 429):
        body = getattr(exc, "body", None)
        error = body.get("error", body) if isinstance(body, dict) else {}
        message = str(error.get("message", "")).lower() if isinstance(error, dict) else ""
        reason = "unknown_rate_limit"
        detail = "服务商限流，尚不能区分账户额度与上游拥堵。"
        if status == 402:
            reason, detail = "credit_limit", "服务商拒绝请求：账户余额或消费额度不足。"
        elif "free-models-per-day" in message:
            reason, detail = "daily_free_limit", "今日免费模型请求次数已用完。"
        elif "free-models-per-min" in message:
            reason, detail = "minute_free_limit", "免费模型每分钟请求频率超限，请稍后重试。"
        elif "upstream" in message or "temporarily rate-limited" in message:
            reason, detail = "upstream_limit", "上游模型暂时限流，不代表你的每日额度已用完。"
        retry = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after", "")
        return {"ok": False, "error_code": "quota_or_rate_limit", "http_status": status,
                "reason": reason, "retry_after_seconds": int(retry) if str(retry).isdigit() else None,
                "error": detail + " 已停止，没有切换付费模型。"}
    if isinstance(exc, ConfigurationError):
        return {"ok": False, "error_code": "configuration", "error": str(exc)}
    if isinstance(exc, TimeoutError):
        return {"ok": False, "error_code": "timeout", "error": "Execution timed out."}
    return {"ok": False, "error_code": type(exc).__name__,
            "error": "Execution failed. Check local setup and provider availability."}
