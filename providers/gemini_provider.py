from typing import Iterator, List, Optional

from .base import BaseProvider, ProviderError
from .think_filter import filter_think_stream


_KNOWN_GEMINI_MODELS = [
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-1.5-pro",
    "gemini-1.5-flash",
]

_PLACEHOLDERS = {"", "YOUR_GEMINI_API_KEY_HERE", "YOUR_GOOGLE_API_KEY_HERE"}


class GeminiProvider(BaseProvider):
    id = "gemini"
    name = "Google Gemini"
    icon = "✨"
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
        self._configured = False
        if self.is_configured():
            try:
                import google.generativeai as genai

                genai.configure(api_key=api_key)
                self._genai = genai
                self._configured = True
            except Exception:
                self._genai = None
        else:
            self._genai = None


    def is_configured(self) -> bool:
        return self.api_key not in _PLACEHOLDERS and self.api_key is not None

    def connect(self) -> bool:
        if not self._configured:
            return False
        try:
            list(self._genai.list_models())
            return True
        except Exception:
            return False

    def list_models(self) -> List[str]:
        if not self._configured:
            return list(_KNOWN_GEMINI_MODELS)
        try:
            ids = []
            for m in self._genai.list_models():

                if "generateContent" in getattr(m, "supported_generation_methods", []):
                    name = m.name.replace("models/", "")
                    ids.append(name)
            return sorted(ids) if ids else list(_KNOWN_GEMINI_MODELS)
        except Exception:
            return list(_KNOWN_GEMINI_MODELS)

    def chat(
        self,
        message: str,
        system_prompt: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.7,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        if not self._configured:
            raise ProviderError("Gemini não configurado")

        target_model = model or self.default_model or _KNOWN_GEMINI_MODELS[0]

        generation_config: dict = {"temperature": temperature}
        if top_p is not None:
            generation_config["top_p"] = float(top_p)
        if max_tokens is not None:
            generation_config["max_output_tokens"] = int(max_tokens)

        try:
            gen_model = self._genai.GenerativeModel(
                model_name=target_model,
                system_instruction=system_prompt or None,
                generation_config=generation_config,
            )
        except Exception as e:
            raise ProviderError("Falha ao instanciar Gemini") from e


        gemini_history = []
        for msg in self.history:
            role = "user" if msg["role"] == "user" else "model"
            gemini_history.append({"role": role, "parts": [msg["content"]]})

        try:
            chat_session = gen_model.start_chat(history=gemini_history)
        except Exception as e:
            raise ProviderError("Falha ao iniciar Gemini") from e

        def _raw_stream():
            try:
                response = chat_session.send_message(message, stream=True)
                for chunk in response:
                    for candidate in getattr(chunk, "candidates", []):
                        reason = getattr(candidate, "finish_reason", 0)
                        if int(reason) not in (0, 1):
                            raise ProviderError(f"Resposta Gemini incompleta/recusada: {reason}")
                    text = getattr(chunk, "text", None)
                    if text:
                        yield text
            except Exception as e:
                raise ProviderError(f"Falha Gemini: {type(e).__name__}") from e

        full = []
        for piece in filter_think_stream(_raw_stream()):
            full.append(piece)
            yield piece

        self.history.append({"role": "user", "content": message})
        self.history.append({"role": "assistant", "content": "".join(full)})
