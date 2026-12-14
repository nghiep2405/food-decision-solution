import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.data.database import connect_database
from app.data.repositories import RestaurantRepository, ReviewRepository

BANNED_TERMS = (
    "giả mạo",
    "fake",
    "seeding",
    "được thuê",
    "phá quán",
    "phá hoại",
)
METHOD_TO_SNAKE = {
    "textSimilarity": "text_similarity",
    "metadataAnomaly": "metadata_anomaly",
    "combined": "combined",
}

def _load_env_file_if_present() -> None:
    """Nạp file .env nếu có mà không ghi đè biến môi trường đã thiết lập sẵn."""
    provider_path = Path(__file__).resolve()
    backend_dir = provider_path.parents[3] if len(provider_path.parents) > 3 else provider_path.parent
    repo_dir = backend_dir.parent

    candidate_paths = [
        backend_dir / ".env",
        Path.cwd() / ".env",
        repo_dir / ".env",
        Path.cwd().parent / ".env",
    ]
    seen: set[Path] = set()
    for env_path in candidate_paths:
        resolved = env_path.resolve()
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        for raw_line in resolved.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        break


def _normalize_url(value: str | None) -> str:
    return (value or "").replace("https\\://", "https://").replace(
        "http\\://", "http://"
    ).rstrip("/")

class AgentExplanationSchema(BaseModel):
    reasons: list[str]


class ReviewAgentProvider:
    """Generate guarded explanations with Faculty AI or the legacy Colab adapter."""

    def __init__(
        self,
        *,
        api_base_url: str | None = None,
        api_key: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float | None = None,
        http_client: httpx.Client | None = None,
    ):
        configured_names = (
            "AI_API_BASE_URL",
            "FACULTY_API_BASE_URL",
            "FACULTY_AI_API_URL",
            "AI_API_KEY",
            "FACULTY_API_KEY",
            "FACULTY_AI_API_KEY",
            "COLAB_API_URL",
            "LLM_API_KEY",
        )

        # Respect explicit constructor/process configuration. In particular,
        # tests use a cleared environment with mock credentials and must not
        # accidentally inherit a real endpoint/key from backend/.env.
        has_explicit_config = bool(api_base_url or api_key) or any(
            (os.getenv(name) or "").strip() for name in configured_names
        )
        fake_agent_requested = (
            os.getenv("USE_FAKE_AGENT", "").strip().lower() == "true"
        )
        if not has_explicit_config and not fake_agent_requested:
            _load_env_file_if_present()

        self.api_base_url = _normalize_url(
            api_base_url
            or os.getenv("AI_API_BASE_URL")
            or os.getenv("FACULTY_API_BASE_URL")
            or os.getenv("FACULTY_AI_API_URL")
        )
        self.api_key = (
            api_key
            or os.getenv("AI_API_KEY")
            or os.getenv("FACULTY_API_KEY")
            or os.getenv("FACULTY_AI_API_KEY")
            or ""
        )
        self.model_version = (
            model_name
            or os.getenv("REVIEW_AI_MODEL")
            or os.getenv("AI_TEXT_MODEL")
            or os.getenv("FACULTY_TEXT_MODEL")
            or os.getenv("FACULTY_AI_MODEL")
            or "Qwen-27B"
        )
        self.colab_url = _normalize_url(os.getenv("COLAB_API_URL"))
        self.colab_api_key = os.getenv("LLM_API_KEY", "")
        self.timeout_seconds = timeout_seconds or float(
            os.getenv("REVIEW_AI_TIMEOUT_SECONDS", "30")
        )
        self.http_client = http_client
        self.prompt_version = os.getenv("REVIEW_PROMPT_VERSION", "v1.2.0")
        self.last_used_fallback = False
        self.last_provider = "unconfigured"
        self.last_error: str | None = None

    def is_configured(self) -> bool:
        return bool(
            (self.api_base_url and self.api_key)
            or (self.colab_url and self.colab_api_key)
        )

    def summarize_signals(self, signals: list[dict[str, Any]]) -> list[str]:
        self.last_used_fallback = False
        self.last_error = None
        if not signals:
            return []

        use_fake = os.getenv("USE_FAKE_AGENT", "").lower() == "true"
        if use_fake or not self.is_configured():
            self.last_error = "fake_agent_enabled" if use_fake else "agent_not_configured"
            return self._fake_agent_call(signals)

        try:
            if self.api_base_url and self.api_key:
                raw_content = self._call_faculty_ai(signals)
                self.last_provider = "faculty_ai"
            else:
                raw_content = self._call_legacy_colab(signals)
                self.last_provider = "legacy_colab"

            if isinstance(raw_content, dict):
                validated = AgentExplanationSchema.model_validate(raw_content)
            elif isinstance(raw_content, str):
                cleaned_json = self._extract_json_block(raw_content)
                validated = AgentExplanationSchema.model_validate_json(cleaned_json)
            else:
                self.last_error = "unsupported_response_type"
                return self._fake_agent_call(signals)

            if not validated.reasons or self._contains_banned_terms(validated.reasons):
                self.last_error = "empty_or_guardrail_rejected_response"
                return self._fake_agent_call(signals)
            return validated.reasons

        except (
            ValidationError,
            httpx.HTTPError,
            KeyError,
            IndexError,
            ValueError,
            TypeError,
            AttributeError,
        ) as error:
            self.last_error = f"{type(error).__name__}: {error}"
            return self._fake_agent_call(signals)

    def _post(
        self,
        endpoint: str,
        *,
        payload: dict[str, Any],
        api_key: str,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if self.http_client is not None:
            response = self.http_client.post(endpoint, json=payload, headers=headers)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(endpoint, json=payload, headers=headers)
        response.raise_for_status()
        response_data = response.json()
        if not isinstance(response_data, dict):
            raise ValueError("AI provider returned a non-object response.")
        return response_data

    def _call_faculty_ai(self, signals: list[dict[str, Any]]) -> Any:
        endpoint = (
            self.api_base_url
            if self.api_base_url.endswith("/chat/completions")
            else f"{self.api_base_url}/chat/completions"
        )
        payload = {
            "model": self.model_version,
            "temperature": 0.2,
            "max_tokens": 512,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Bạn chỉ diễn đạt các tín hiệu Review Reliability đã được "
                        "thuật toán phát hiện. Không suy đoán động cơ hoặc thêm dữ kiện."
                    ),
                },
                {"role": "user", "content": self._build_prompt(signals)},
            ],
        }
        response_data = self._post(
            endpoint,
            payload=payload,
            api_key=self.api_key,
        )
        return response_data["choices"][0]["message"]["content"]

    def _call_legacy_colab(self, signals: list[dict[str, Any]]) -> Any:
        response_data = self._post(
            self.colab_url,
            payload={
                "prompt": self._build_prompt(signals),
                "temperature": 0.2,
                "max_tokens": 512,
            },
            api_key=self.colab_api_key,
        )
        if "output" not in response_data:
            raise ValueError("Legacy provider response is missing output.")
        return response_data["output"]

    def _extract_json_block(self, raw: str) -> str:
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
        return match.group(1) if match else raw.strip()

    def _contains_banned_terms(self, reasons: list[str]) -> bool:
        joined = " ".join(reasons).lower()
        return any(term in joined for term in BANNED_TERMS)

    def _build_prompt(self, signals: list[dict[str, Any]]) -> str:
        return (
            "Hệ thống phân tích đánh giá nhà hàng phát hiện các tín hiệu sau:\n"
            f"{json.dumps(signals, ensure_ascii=False, indent=2)}\n\n"
            "Nhiệm vụ: Viết danh sách lý do ngắn gọn giải thích vì sao kết quả ở mức 'potentially suspicious'.\n"
            "Ràng buộc:\n"
            "1. Chỉ dựa trên danh sách tín hiệu đã cung cấp, không suy diễn thêm.\n"
            "2. Tuyệt đối không dùng các từ: giả mạo, fake, seeding, được thuê, phá quán, phá hoại.\n"
            '3. Chỉ trả về JSON hợp lệ: {"reasons": ["lý do 1", "lý do 2"]}'
        )

    def _fake_agent_call(self, signals: list[dict[str, Any]]) -> list[str]:
        self.last_used_fallback = True
        self.last_provider = "fallback"
        reasons: list[str] = []
        for s in signals:
            detail = s.get("detail") or s.get("evidence")
            if detail:
                reasons.append(f"Ghi nhận tín hiệu đáng chú ý: {detail}")
            elif s.get("flags"):
                flags_text = ", ".join(str(flag) for flag in s["flags"])
                reasons.append(f"Ghi nhận các cờ tín hiệu: {flags_text}.")
        return reasons or ["Phát hiện một số tín hiệu khác biệt cần lưu ý trong nhóm đánh giá."]

class ReviewDataProvider:
    def restaurant_exists(self, restaurant_id: str) -> bool:
        with connect_database() as connection:
            return RestaurantRepository(connection).get(restaurant_id) is not None

    def get_reviews(self, restaurant_id: str):
        with connect_database() as connection:
            return ReviewRepository(connection).list_for_restaurant(restaurant_id)

    def save_run(self, payload: dict[str, Any]) -> str:
        normalized = dict(payload)
        if normalized.get("method") in METHOD_TO_SNAKE:
            normalized["method"] = METHOD_TO_SNAKE[normalized["method"]]
        with connect_database() as connection:
            return ReviewRepository(connection).save_analysis_run(normalized)
