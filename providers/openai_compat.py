import logging
import re
from typing import Iterator, List, Optional

from openai import OpenAI

from .base import BaseProvider, ProviderError, GenerationResult
from .think_filter import filter_think_stream

logger = logging.getLogger(__name__)


_MAX_COMPLETION_TOKENS_MODELS = re.compile(
    r"^(gpt-[5-9]|o\d+)(?:[\-.]|$)",
    re.IGNORECASE,
)


_CHAVE_NA_MENSAGEM = re.compile(r"\b(?:sk|xai|gsk)-[A-Za-z0-9_\-*]{4,}")


def _formato_nao_suportado(exc: Exception) -> bool:
    texto = str(exc).lower()
    if getattr(exc, "status_code", None) in (401, 403, 429, 500, 502, 503):
        return False
    pistas = ("response_format", "json_schema", "unsupported", "not supported",
              "invalid_request_error", "unrecognized", "unknown parameter",
              "does not support", "invalid value")
    return any(p in texto for p in pistas)


def _use_max_completion_tokens(model: str) -> bool:
    return bool(_MAX_COMPLETION_TOKENS_MODELS.match(model or ""))


_PLACEHOLDER_KEYS = {
    "",
    "YOUR_API_KEY_HERE",
    "YOUR_OPENAI_API_KEY_HERE",
    "YOUR_GROQ_API_KEY_HERE",
    "YOUR_DEEPSEEK_API_KEY_HERE",
    "YOUR_MISTRAL_API_KEY_HERE",
    "YOUR_XAI_API_KEY_HERE",
    "YOUR_TOGETHER_API_KEY_HERE",
    "YOUR_PERPLEXITY_API_KEY_HERE",
}


class OpenAICompatibleProvider(BaseProvider):


    allows_dummy_key: bool = False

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


        effective_key = api_key or "not-needed"
        try:
            self._client = OpenAI(base_url=base_url, api_key=effective_key)
        except Exception as e:
            raise ProviderError(f"Falha ao instanciar cliente {self.id}: {e}")


    def is_configured(self) -> bool:
        if self.allows_dummy_key:
            return True
        return self.api_key not in _PLACEHOLDER_KEYS and self.api_key is not None

    def connect(self) -> bool:
        try:
            self._client.models.list()
            return True
        except Exception:
            return False

    def list_models(self) -> List[str]:
        try:
            response = self._client.models.list()
            return sorted([m.id for m in response.data])
        except Exception:


            if self.default_model:
                return [self.default_model]
            return []

    def chat(
        self,
        message: str,
        system_prompt: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.7,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.extend(self.history)
        messages.append({"role": "user", "content": message})

        target_model = model or self.default_model or "default"
        self.usage = {}

        def _raw_token_stream():
            try:
                extra: dict = {}
                modern = self.id == "openai" and _use_max_completion_tokens(target_model)
                if not modern:
                    extra["temperature"] = temperature
                if top_p is not None and not modern:
                    extra["top_p"] = float(top_p)
                if max_tokens is not None:
                    if _use_max_completion_tokens(target_model):
                        extra["max_completion_tokens"] = int(max_tokens)
                    else:
                        extra["max_tokens"] = int(max_tokens)
                response = self._client.chat.completions.create(
                    model=target_model,
                    messages=messages,
                    stream=True,
                    **({"stream_options": {"include_usage": True}} if self.capabilities()["usage"] else {}),
                    **extra,
                )
                for chunk in response:


                    if isinstance(chunk, str):
                        raise ProviderError("O provedor retornou um evento inválido")
                    usage = getattr(chunk, "usage", None)
                    if usage:
                        self.usage = usage.model_dump()
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    reason = getattr(chunk.choices[0], "finish_reason", None)
                    if reason and reason != "stop":
                        raise ProviderError(f"Resposta incompleta/recusada: {reason}")
                    if delta and getattr(delta, "refusal", None):
                        raise ProviderError("O modelo recusou a solicitação")
                    if delta and delta.content:
                        yield delta.content
            except Exception as e:
                raise ProviderError(f"Falha no provedor {self.id}: {type(e).__name__}") from e

        full = []
        for piece in filter_think_stream(_raw_token_stream()):
            full.append(piece)
            yield piece

        self.history.append({"role": "user", "content": message})
        self.history.append({"role": "assistant", "content": "".join(full)})


    _JSON_SCHEMA_NATIVO = frozenset({"openai", "lm_studio", "ollama", "groq",
                                     "together", "deepseek", "xai"})

    def capabilities(self) -> dict:
        native = (self.id in self._JSON_SCHEMA_NATIVO
                  or self.options.get("structured_output", False))
        return {"structured_output": bool(native), "pdf_input": self.id == "openai",
                "usage": self.id == "openai",


                "analyze": True}

    def analyze(self, prompt: str, *, schema: dict, pdf_data=None,
                system_prompt=None, model=None, temperature=0, top_p=None,
                max_tokens=None) -> GenerationResult:
        if not self.capabilities()["structured_output"] and pdf_data is None:
            return super().analyze(prompt, schema=schema, system_prompt=system_prompt,
                                   model=model, temperature=temperature, top_p=top_p,
                                   max_tokens=max_tokens)
        target = model or self.default_model
        format_spec = {"name": "teaching_plan_analysis", "strict": True, "schema": schema}
        modern = self.id == "openai" and _use_max_completion_tokens(target)
        extra = {} if modern else {"temperature": temperature}
        if top_p is not None and not modern:
            extra["top_p"] = top_p
        if self.options.get("reasoning_effort") and modern:
            extra["reasoning_effort"] = self.options["reasoning_effort"]
        try:
            if pdf_data is not None:
                if not self.capabilities()["pdf_input"]:
                    raise ProviderError("PDF multimodal não suportado neste provedor")
                import base64
                if "reasoning_effort" in extra:
                    extra["reasoning"] = {"effort": extra.pop("reasoning_effort")}
                response = self._client.responses.create(
                    model=target, instructions=system_prompt or "",
                    input=[{"role": "user", "content": [
                        {"type": "input_file", "filename": "plano.pdf",
                         "file_data": "data:application/pdf;base64," + base64.b64encode(pdf_data).decode()},
                        {"type": "input_text", "text": prompt},
                    ]}],
                    text={"format": {"type": "json_schema", **format_spec}},
                    max_output_tokens=max_tokens or 8192, store=False, **extra,
                )
                if response.status != "completed" or not response.output_text:
                    raise ProviderError(f"Resposta multimodal incompleta/recusada: {response.status}")
                return GenerationResult(response.output_text,
                    response.usage.model_dump() if response.usage else {}, response.status,
                    sent_parameters={"model": target, "max_output_tokens": max_tokens or 8192,
                                     "resolved_model": getattr(response, "model", None), **extra})
            limit = "max_completion_tokens" if _use_max_completion_tokens(target) else "max_tokens"
            mensagens = [{"role": "system", "content": system_prompt or ""},
                         {"role": "user", "content": prompt}]
            formatos = [
                ("json_schema", {"type": "json_schema", "json_schema": format_spec}),


                ("json_object", {"type": "json_object"}),


                ("texto_livre", None),
            ]
            ultimo_erro = None
            for nome, response_format in formatos:
                kwargs = {"response_format": response_format} if response_format else {}
                try:
                    response = self._client.chat.completions.create(
                        model=target, messages=mensagens,
                        **{limit: max_tokens or 8192}, **kwargs, **extra)
                except Exception as exc:


                    if nome == "texto_livre" or not _formato_nao_suportado(exc):
                        raise
                    logger.info("Provedor %s não aceitou %s (%s); tentando formato mais simples",
                                self.id, nome, type(exc).__name__)
                    ultimo_erro = exc
                    continue
                choice = response.choices[0]
                if choice.finish_reason != "stop" or getattr(choice.message, "refusal", None):
                    raise ProviderError(f"Resposta incompleta/recusada: {choice.finish_reason}")
                if not choice.message.content:
                    raise ProviderError("Resposta vazia")
                return GenerationResult(choice.message.content,
                    response.usage.model_dump() if response.usage else {}, choice.finish_reason,
                    sent_parameters={"model": target, limit: max_tokens or 8192,
                                     "response_format": nome,


                                     "resolved_model": getattr(response, "model", None),
                                     "system_fingerprint": getattr(response, "system_fingerprint", None),
                                     **extra})
            raise ProviderError(f"Nenhum formato de saída aceito por {self.id}") from ultimo_erro
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(self._descrever_erro(exc)) from exc

    def _descrever_erro(self, exc: Exception) -> str:
        status = getattr(exc, "status_code", None)
        mensagem = str(getattr(exc, "message", None) or exc)
        if self.api_key:
            mensagem = mensagem.replace(self.api_key, "***")
        mensagem = _CHAVE_NA_MENSAGEM.sub("***", mensagem)[:500]
        return (f"Falha no provedor {self.id}: {type(exc).__name__}"
                + (f" (HTTP {status})" if status else "") + (f": {mensagem}" if mensagem else ""))


class LMStudioProvider(OpenAICompatibleProvider):
    id = "lm_studio"
    name = "LM Studio"
    icon = "🖥️"
    is_local = True
    allows_dummy_key = True


class OllamaProvider(OpenAICompatibleProvider):
    id = "ollama"
    name = "Ollama"
    icon = "🦙"
    is_local = True
    allows_dummy_key = True


class OpenAIProvider(OpenAICompatibleProvider):
    id = "openai"
    name = "OpenAI"
    icon = "🤖"
    is_local = False


class GroqProvider(OpenAICompatibleProvider):
    id = "groq"
    name = "Groq"
    icon = "⚡"
    is_local = False


class DeepSeekProvider(OpenAICompatibleProvider):
    id = "deepseek"
    name = "DeepSeek"
    icon = "🐋"
    is_local = False


class MistralProvider(OpenAICompatibleProvider):
    id = "mistral"
    name = "Mistral"
    icon = "🌬️"
    is_local = False


class XAIProvider(OpenAICompatibleProvider):
    id = "xai"
    name = "xAI Grok"
    icon = "🛰️"
    is_local = False

    def capabilities(self) -> dict:
        caps = super().capabilities()
        caps["usage"] = True
        return caps


class TogetherProvider(OpenAICompatibleProvider):
    id = "together"
    name = "Together AI"
    icon = "🤝"
    is_local = False


class PerplexityProvider(OpenAICompatibleProvider):
    id = "perplexity"
    name = "Perplexity"
    icon = "🔎"
    is_local = False
