from typing import Iterator, List, Optional

from .base import BaseProvider, ProviderError
from .think_filter import filter_think_stream


_KNOWN_ANTHROPIC_MODELS = [
    "claude-opus-4-5",
    "claude-opus-4",
    "claude-sonnet-4-5",
    "claude-sonnet-4",
    "claude-3-7-sonnet-latest",
    "claude-3-5-sonnet-latest",
    "claude-3-5-haiku-latest",
    "claude-3-opus-latest",
]

_PLACEHOLDERS = {"", "YOUR_ANTHROPIC_API_KEY_HERE"}


class AnthropicProvider(BaseProvider):
    id = "anthropic"
    name = "Anthropic"
    icon = "🟣"
    is_local = False

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            default_model=default_model,
            **kwargs,
        )
        self._client = None
        if self.is_configured():
            try:
                from anthropic import Anthropic

                kwargs_init = {"api_key": api_key}
                if base_url:
                    kwargs_init["base_url"] = base_url
                self._client = Anthropic(**kwargs_init)
            except Exception:
                self._client = None


    def is_configured(self) -> bool:
        return self.api_key not in _PLACEHOLDERS and self.api_key is not None

    def connect(self) -> bool:
        if not self._client:
            return False
        try:


            try:
                self._client.models.list(limit=1)
                return True
            except Exception:
                self._client.messages.count_tokens(
                    model=self.default_model or _KNOWN_ANTHROPIC_MODELS[0],
                    messages=[{"role": "user", "content": "ping"}],
                )
                return True
        except Exception:
            return False

    def list_models(self) -> List[str]:
        if not self._client:
            return list(_KNOWN_ANTHROPIC_MODELS)
        try:
            models = self._client.models.list(limit=100)
            ids = [m.id for m in models.data]
            return sorted(ids) if ids else list(_KNOWN_ANTHROPIC_MODELS)
        except Exception:
            return list(_KNOWN_ANTHROPIC_MODELS)

    def chat(
        self,
        message: str,
        system_prompt: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.7,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        if not self._client:
            raise ProviderError("Anthropic não configurado")

        target_model = model or self.default_model or _KNOWN_ANTHROPIC_MODELS[0]


        anth_messages = list(self.history) + [
            {"role": "user", "content": message}
        ]

        def _raw_stream():
            try:
                stream_kwargs: dict = {
                    "model": target_model,
                    "max_tokens": int(max_tokens) if max_tokens else 4096,
                    "temperature": temperature,
                    "system": system_prompt or "",
                    "messages": anth_messages,
                }
                if top_p is not None:
                    stream_kwargs["top_p"] = float(top_p)
                with self._client.messages.stream(**stream_kwargs) as stream:
                    for text in stream.text_stream:
                        if text:
                            yield text
                    final = stream.get_final_message()
                    if final.stop_reason != "end_turn":
                        raise ProviderError(f"Resposta incompleta/recusada: {final.stop_reason}")
                    self.usage = final.usage.model_dump() if final.usage else {}
            except Exception as e:
                raise ProviderError(f"Falha Anthropic: {type(e).__name__}") from e

        full = []
        for piece in filter_think_stream(_raw_stream()):
            full.append(piece)
            yield piece

        self.history.append({"role": "user", "content": message})
        self.history.append({"role": "assistant", "content": "".join(full)})
