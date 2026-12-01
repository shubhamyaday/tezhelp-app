"""Agora Conversational AI Engine client (server side only).

Endpoint, auth and body shape checked against Agora's public docs (29 Nov 2026). The pages I could read did not
confirm `llm.api_key`, `llm.input_modalities` or `vendor: "custom"`; confirm those against your Agora project:
  join:  POST {base}/{appid}/join                    Authorization: Basic base64(customer_id:customer_secret)
  leave: POST {base}/{appid}/agents/{agent_id}/leave
Our LLM is plugged in as a *custom LLM*: Agora calls our OpenAI-compatible, streaming
`/voice/llm/chat/completions` endpoint with the transcribed user speech and speaks what we stream back.
Tool calling happens inside Tez's own orchestrator, so Agora only ever sees final text.

NOT yet exercised against a live Agora project: see README "Agora integration status".
"""
from __future__ import annotations

import base64
import json
from typing import Protocol

import httpx



class VoiceError(Exception):
    pass


class RtcTokenProvider(Protocol):
    def build(self, channel: str, uid: int, ttl_seconds: int) -> str: ...


class AgoraRtcTokenProvider:
    """Wraps the `agora-token-builder` package (pip install agora-token-builder). The certificate stays server-side."""

    def __init__(self, app_id: str, app_certificate: str):
        if not app_id or not app_certificate:
            raise VoiceError("AGORA_APP_ID / AGORA_APP_CERTIFICATE are not configured")
        self._id, self._cert = app_id, app_certificate

    def build(self, channel: str, uid: int, ttl_seconds: int = 3600) -> str:
        try:
            import time
            from agora_token_builder import RtcTokenBuilder  # type: ignore
        except ImportError as e:
            raise VoiceError("agora-token-builder is not installed") from e
        expire = int(time.time()) + ttl_seconds
        return RtcTokenBuilder.buildTokenWithUid(self._id, self._cert, channel, uid, 1, expire)  # 1 = publisher


class AgoraConvoClient:
    def __init__(self, settings, client: httpx.AsyncClient | None = None):
        if not (settings.agora_app_id and settings.agora_customer_id and settings.agora_customer_secret):
            raise VoiceError("Agora REST credentials are not configured")
        self._s = settings
        self._http = client or httpx.AsyncClient(timeout=15.0)
        raw = f"{settings.agora_customer_id}:{settings.agora_customer_secret}".encode()
        self._auth = {"Authorization": "Basic " + base64.b64encode(raw).decode(), "Content-Type": "application/json"}

    def _url(self, suffix: str) -> str:
        return f"{self._s.agora_rest_base.rstrip('/')}/{self._s.agora_app_id}/{suffix}"

    async def join(self, *, name: str, channel: str, agent_token: str, agent_uid: int, user_uid: int,
             llm_url: str, llm_api_key: str, greeting: str, idle_timeout: int = 60) -> dict:
        try:
            asr = json.loads(self._s.agora_asr_json) if self._s.agora_asr_json else {"language": "en-US"}
            tts = json.loads(self._s.agora_tts_json) if self._s.agora_tts_json else None
        except json.JSONDecodeError as e:
            raise VoiceError("AGORA_ASR_JSON / AGORA_TTS_JSON is not valid JSON") from e
        if not tts:
            raise VoiceError("AGORA_TTS_JSON is required (Agora needs a TTS vendor to speak)")
        body = {"name": name, "properties": {
            "channel": channel, "token": agent_token, "agent_rtc_uid": str(agent_uid),
            "remote_rtc_uids": [str(user_uid)], "idle_timeout": idle_timeout,
            "llm": {"url": llm_url, "api_key": llm_api_key, "vendor": "custom", "style": "openai",
                    "max_history": 32, "greeting_message": greeting,
                    "failure_message": "Sorry, I had a problem. Could you say that again?",
                    "input_modalities": ["text"], "output_modalities": ["text"],
                    "params": {"model": self._s.model}},
            "asr": asr, "tts": tts}}
        try:
            r = await self._http.post(self._url("join"), headers=self._auth, json=body)
        except httpx.HTTPError as e:
            raise VoiceError(f"Agora unreachable: {e.__class__.__name__}") from e
        if r.status_code >= 300:
            raise VoiceError(f"Agora rejected the session (HTTP {r.status_code})")
        data = r.json()
        if not data.get("agent_id"):
            raise VoiceError("Agora response had no agent_id")
        return data

    async def leave(self, agent_id: str) -> None:
        try:
            r = await self._http.post(self._url(f"agents/{agent_id}/leave"), headers=self._auth)
        except httpx.HTTPError as e:
            raise VoiceError(f"Agora unreachable: {e.__class__.__name__}") from e
        if r.status_code >= 300 and r.status_code != 404:   # 404: already gone
            raise VoiceError(f"Agora could not stop the agent (HTTP {r.status_code})")
