from abc import ABC, abstractmethod
from typing import Iterator, List, Optional
from copy import copy
from dataclasses import dataclass, field
import json


class ProviderError(Exception):
    pass


@dataclass
class GenerationResult:
    text: str
    usage: dict = field(default_factory=dict)
    finish_reason: str = "stop"


    sent_parameters: dict = field(default_factory=dict)


class BaseProvider(ABC):

    id: str = ""


    name: str = ""


    icon: str = ""


    is_local: bool = False

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None,
        **kwargs,
    ):
        self.api_key = api_key
        self.base_url = base_url
        self.default_model = default_model
        self.history: list[dict] = []
        self.usage: dict = {}
        self.options = kwargs


    @abstractmethod
    def is_configured(self) -> bool:
        pass

    @abstractmethod
    def connect(self) -> bool:
        pass

    @abstractmethod
    def list_models(self) -> List[str]:
        pass

    @abstractmethod
    def chat(
        self,
        message: str,
        system_prompt: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.7,
        top_p: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        pass


    def clear_history(self) -> None:
        self.history = []

    def fork(self, history=None):
        provider = copy(self)
        provider.history = list(history or [])
        provider.usage = {}
        return provider

    def capabilities(self) -> dict:
        return {"structured_output": False, "pdf_input": False, "usage": False}

    def analyze(self, prompt: str, *, schema: dict, pdf_data=None, **kwargs) -> GenerationResult:
        if pdf_data is not None:
            raise ProviderError("Este provedor não suporta PDF multimodal neste adaptador")
        message = prompt + "\nJSON Schema obrigatório:\n" + json.dumps(schema, ensure_ascii=False)
        text = "".join(self.chat(message, **kwargs))
        if not text.strip():
            raise ProviderError("O modelo retornou uma resposta vazia")
        return GenerationResult(text=text, usage=dict(self.usage),
                                sent_parameters={"model": kwargs.get("model") or self.default_model,
                                                 "adapter": "fallback_texto_livre", **kwargs})

    def info(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "icon": self.icon,
            "is_local": self.is_local,
            "configured": self.is_configured(),
            "default_model": self.default_model,
            "capabilities": self.capabilities(),
        }
