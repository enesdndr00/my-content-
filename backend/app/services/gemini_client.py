"""Gemini çağrıları için ortak istemci, hata sınıflandırma ve yeniden deneme.

Her yapay zekâ görevi (`GeminiTask`) kendi sistem yönergesini, yanıt şemasını,
zaman aşımını ve kullanıcıya gösterilecek Türkçe hata metinlerini taşır.
"""

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
import requests
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.5-flash-lite"
REQUEST_TIMEOUT_MS = 30_000
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 0.8

_BLOCK_REASONS = frozenset({"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"})

# (mesaj şablonu, önerilen HTTP kodu, yeniden denenebilir mi)
_ERROR_TABLE: dict[str, tuple[str, int, bool]] = {
    "not_configured": ("{service} servisi henüz yapılandırılmamış. Lütfen yöneticinize başvurun.", 503, False),
    "invalid_key": ("{service} servisine bağlanılamadı: erişim anahtarı geçersiz.", 503, False),
    "quota": ("{service} servisi şu an yoğun. Lütfen birkaç dakika sonra tekrar deneyin.", 429, False),
    "timeout": ("{service} servisi zamanında yanıt vermedi. Lütfen tekrar deneyin.", 504, True),
    "unavailable": ("{service} servisi geçici olarak kullanılamıyor. Lütfen biraz sonra tekrar deneyin.", 503, True),
    "network": ("{service} servisine ulaşılamadı. İnternet bağlantısını kontrol edin.", 503, True),
    "bad_request": ("{service} isteği işlenemedi. Lütfen bilgileri kontrol edin.", 502, False),
    "blocked": ("Gönderilen bilgiler güvenlik filtresine takıldı. Metinleri sadeleştirip tekrar deneyin.", 422, False),
    "bad_response": ("{service} servisinden anlaşılamayan bir yanıt geldi. Lütfen tekrar deneyin.", 502, True),
    "too_long": ("{service} için gönderilen bilgi tek seferde işlenemeyecek kadar uzun. Daha az bilgiyle tekrar deneyin.", 422, False),
}


class GeminiServiceError(Exception):
    """Yapay zekâ servisi hatası. `message` kullanıcıya gösterilebilir Türkçe metindir."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        status_code: int = 503,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class GeminiTask:
    service: str
    system_instruction: str
    schema: type[BaseModel]
    timeout_ms: int = REQUEST_TIMEOUT_MS
    messages: Mapping[str, str] = field(default_factory=dict)

    def error(self, code: str) -> GeminiServiceError:
        template, status_code, retryable = _ERROR_TABLE[code]
        message = self.messages.get(code) or template.format(service=self.service)
        return GeminiServiceError(message, code=code, status_code=status_code, retryable=retryable)


_client: genai.Client | None = None
_client_lock = threading.Lock()


def get_client(task: GeminiTask) -> genai.Client:
    global _client
    api_key = settings.GEMINI_API_KEY.strip()
    if not api_key:
        raise task.error("not_configured")
    with _client_lock:
        if _client is None:
            try:
                _client = genai.Client(
                    api_key=api_key,
                    http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
                )
            except Exception as exc:
                logger.error("Gemini istemcisi oluşturulamadı: %s", type(exc).__name__)
                raise task.error("not_configured") from None
        return _client


def _classify_api_error(task: GeminiTask, exc: genai_errors.APIError) -> GeminiServiceError:
    code = exc.code or 0
    text = f"{exc.status or ''} {exc.message or ''}".upper()
    if code in (401, 403) or "API_KEY" in text or "API KEY" in text:
        return task.error("invalid_key")
    if code == 429 or "RESOURCE_EXHAUSTED" in text:
        return task.error("quota")
    if code in (408, 504) or "DEADLINE" in text:
        return task.error("timeout")
    if code >= 500:
        return task.error("unavailable")
    return task.error("bad_request")


def _call_once(task: GeminiTask, client: genai.Client, prompt: str) -> Any:
    try:
        return client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=task.system_instruction,
                response_mime_type="application/json",
                response_schema=task.schema,
                temperature=0,
                http_options=types.HttpOptions(timeout=task.timeout_ms),
            ),
        )
    except GeminiServiceError:
        raise
    except genai_errors.APIError as exc:
        logger.warning("Gemini API hatası (%s): kod=%s durum=%s", task.service, exc.code, exc.status)
        raise _classify_api_error(task, exc) from None
    except (requests.exceptions.Timeout, httpx.TimeoutException):
        logger.warning("Gemini isteği zaman aşımına uğradı (%s).", task.service)
        raise task.error("timeout") from None
    except (requests.exceptions.RequestException, httpx.TransportError) as exc:
        logger.warning("Gemini ağ hatası (%s): %s", task.service, type(exc).__name__)
        raise task.error("network") from None
    except TimeoutError:
        raise task.error("timeout") from None
    except OSError as exc:
        logger.warning("Gemini ağ hatası (%s): %s", task.service, type(exc).__name__)
        raise task.error("network") from None


def _finish_reason(response: Any) -> str:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return ""
    reason = getattr(candidates[0], "finish_reason", None)
    return str(getattr(reason, "value", reason) or "").upper()


def _parse_response(task: GeminiTask, response: Any) -> BaseModel:
    schema = task.schema
    feedback = getattr(response, "prompt_feedback", None)
    if feedback is not None and getattr(feedback, "block_reason", None):
        raise task.error("blocked")
    reason = _finish_reason(response)
    if reason in _BLOCK_REASONS:
        raise task.error("blocked")

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, schema):
        return schema.model_validate(parsed.model_dump())
    if isinstance(parsed, dict):
        try:
            return schema.model_validate(parsed)
        except ValidationError:
            pass

    try:
        text = response.text
    except Exception:
        text = None
    truncated = reason == "MAX_TOKENS"
    if not text:
        raise task.error("too_long" if truncated else "bad_response")
    try:
        return schema.model_validate_json(text)
    except ValidationError:
        logger.warning("Gemini yanıtı şemaya uymadı (%s, bitiş=%s).", task.service, reason or "?")
        raise task.error("too_long" if truncated else "bad_response") from None


def generate_structured(
    task: GeminiTask,
    client: genai.Client,
    prompt: str,
    sleep: Callable[[float], None],
) -> BaseModel:
    """Şemaya uygun yanıtı döndürür; geçici hatada bir kez yeniden dener."""
    last: GeminiServiceError | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return _parse_response(task, _call_once(task, client, prompt))
        except GeminiServiceError as exc:
            last = exc
            if not exc.retryable or attempt == MAX_ATTEMPTS:
                raise
            sleep(RETRY_DELAY_SECONDS * attempt)
    assert last is not None
    raise last
