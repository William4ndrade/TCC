import logging
import os
from typing import Dict, List, Optional

from .anthropic_provider import AnthropicProvider
from .base import BaseProvider
from .gemini_provider import GeminiProvider
from .openai_compat import (
    DeepSeekProvider,
    GroqProvider,
    LMStudioProvider,
    MistralProvider,
    OllamaProvider,
    OpenAIProvider,
    PerplexityProvider,
    TogetherProvider,
    XAIProvider,
)


PROVIDER_CLASSES: Dict[str, type] = {
    "lm_studio": LMStudioProvider,
    "ollama": OllamaProvider,
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "groq": GroqProvider,
    "deepseek": DeepSeekProvider,
    "mistral": MistralProvider,
    "xai": XAIProvider,
    "together": TogetherProvider,
    "perplexity": PerplexityProvider,
}


DEFAULT_PROVIDER_SETTINGS: Dict[str, dict] = {
    "lm_studio": {
        "base_url": "http://localhost:1234/v1",
        "default_model": "local-model",
        "env_key": None,
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3",
        "env_key": None,
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "env_key": "OPENAI_API_KEY",
    },
    "anthropic": {
        "base_url": None,
        "default_model": "claude-sonnet-4-5",
        "env_key": "ANTHROPIC_API_KEY",
    },
    "gemini": {
        "base_url": None,
        "default_model": "gemini-2.5-flash",
        "env_key": "GEMINI_API_KEY",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "env_key": "GROQ_API_KEY",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "env_key": "DEEPSEEK_API_KEY",
    },
    "mistral": {
        "base_url": "https://api.mistral.ai/v1",
        "default_model": "mistral-large-latest",
        "env_key": "MISTRAL_API_KEY",
    },
    "xai": {


        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-4.7",
        "env_key": "XAI_API_KEY",
    },
    "together": {
        "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "env_key": "TOGETHER_API_KEY",
    },
    "perplexity": {
        "base_url": "https://api.perplexity.ai",
        "default_model": "sonar",
        "env_key": "PERPLEXITY_API_KEY",
    },
}


MODELOS_APOSENTADOS: Dict[str, set] = {
    "xai": {"grok-beta", "grok-2", "grok-2-latest", "grok-2-1212", "grok-vision-beta"},
}


def _chave_real(valor: Optional[str]) -> Optional[str]:
    if not valor or (valor.startswith("YOUR_") and valor.endswith("_HERE")):
        return None
    return valor


class ProviderRegistry:

    def __init__(self, providers: Dict[str, BaseProvider], current_id: str):
        self._providers = providers
        self._current_id = current_id


    def list_ids(self) -> List[str]:
        return list(self._providers.keys())

    def list_info(self) -> List[dict]:
        return [p.info() for p in self._providers.values()]

    def get(self, provider_id: str) -> BaseProvider:
        if provider_id not in self._providers:
            raise KeyError(f"Provedor '{provider_id}' não está registrado")
        return self._providers[provider_id]

    def has(self, provider_id: str) -> bool:
        return provider_id in self._providers

    @property
    def current_id(self) -> str:
        return self._current_id

    @property
    def current(self) -> BaseProvider:
        return self._providers[self._current_id]

    def set_current(self, provider_id: str) -> BaseProvider:
        if provider_id not in self._providers:
            raise KeyError(f"Provedor '{provider_id}' não está registrado")
        if not self._providers[provider_id].is_configured():
            raise ValueError(
                f"Provedor '{provider_id}' não está configurado (faltam credenciais)"
            )
        self._current_id = provider_id
        return self._providers[provider_id]

    def clear_all_history(self) -> None:
        for p in self._providers.values():
            p.clear_history()


def build_registry_from_config(config: dict) -> ProviderRegistry:
    providers_cfg = config.get("providers", {}) or {}
    items_cfg = providers_cfg.get("items", {}) or {}
    default_id = providers_cfg.get("default") or "lm_studio"

    instances: Dict[str, BaseProvider] = {}

    for provider_id, cls in PROVIDER_CLASSES.items():
        defaults = DEFAULT_PROVIDER_SETTINGS.get(provider_id, {})
        user_cfg = items_cfg.get(provider_id, {}) or {}

        env_key = defaults.get("env_key")
        api_key = _chave_real(user_cfg.get("api_key")) or (
            _chave_real(os.environ.get(env_key)) if env_key else None
        )
        base_url = user_cfg.get("base_url") or defaults.get("base_url")
        default_model = user_cfg.get("default_model") or defaults.get("default_model")
        if default_model in MODELOS_APOSENTADOS.get(provider_id, ()):
            logging.getLogger(__name__).warning(
                "Modelo '%s' do provedor %s foi aposentado; usando '%s'",
                default_model, provider_id, defaults.get("default_model"))
            default_model = defaults.get("default_model")

        try:
            instances[provider_id] = cls(
                api_key=api_key,
                base_url=base_url,
                default_model=default_model,
                structured_output=user_cfg.get("structured_output", False),
                reasoning_effort=user_cfg.get("reasoning_effort"),
            )
        except Exception:
            logging.getLogger(__name__).exception(
                "Falhou ao instanciar provider %s", provider_id
            )

    if default_id not in instances:

        default_id = next(iter(instances))

    return ProviderRegistry(instances, default_id)
