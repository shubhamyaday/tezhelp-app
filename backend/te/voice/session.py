"""Voice session lifecycle + the OpenAI-compatible LLM bridge Agora calls.

Flow
  1. Client (authenticated) -> POST /voice/sessions
  2. Backend creates a voice session + Tez conversation, mints RTC tokens for the user and the agent,
     calls Agora `join` pointing the agent's LLM at /api/te/voice/llm/chat/completions?sid=<session>
  3. Client joins the RTC channel with {app_id, channel, uid, token}; Agora does ASR/TTS/VAD
  4. For each user utterance Agora POSTs to our LLM endpoint with a per-session bearer secret;
     we run Tez's normal orchestrator turn (same tools, same guards, same audit) and stream the reply text
  5. POST /voice/sessions/{id}/end -> Agora `leave`; transcript is the conversation transcript
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Iterator

from ..common import DomainError, iso, new_id, now
from ..principal import Principal
from .agora import AgoraConvoClient, RtcTokenProvider, VoiceError

GREETING = "Hi, it's Tez. What do you need help with at home?"


class VoiceSessionManager:
    def __init__(self, *, db, settings, convo: AgoraConvoClient | None, tokens: RtcTokenProvider | None, audit):
        self._col = db.te_voice_sessions
        self._s, self._convo, self._tokens, self._audit = settings, convo, tokens, audit

    # ---- per-session secret Agora presents to our LLM endpoint (never the Agora credentials)
    def llm_secret(self, session_id: str) -> str:
        if not self._s.voice_llm_secret:
            raise VoiceError("TE_VOICE_LLM_SECRET is not configured")
        return hmac.new(self._s.voice_llm_secret.encode(), session_id.encode(), hashlib.sha256).hexdigest()

    def verify_llm_secret(self, session_id: str, presented: str) -> bool:
        try:
            return hmac.compare_digest(self.llm_secret(session_id), presented)
        except VoiceError:
            return False

    def _require_ready(self):
        if not self._s.voice_enabled:
            raise DomainError("voice_disabled", "Voice is not enabled.")
        if not (self._convo and self._tokens and self._s.public_base_url):
            raise DomainError("voice_unavailable", "Voice is not configured on this server.")

    async def start(self, principal: Principal, conversation_id: str | None, store) -> dict:
        self._require_ready()
        conv = await store.open(principal, conversation_id, "voice")
        sid = new_id("VS", 10)
        channel = f"te-{uuid.uuid4().hex[:16]}"
        user_uid, agent_uid = 1001, 1002
        ts = now()
        await self._col.insert_one({"_id": sid, "customer_id": principal.customer_id, "conversation_id": conv["_id"],
                              "channel": channel, "user_uid": user_uid, "agent_uid": agent_uid, "agent_id": None,
                              "status": "starting", "started_at": ts, "ended_at": None, "error": None})
        try:
            user_token = self._tokens.build(channel, user_uid, 3600)
            agent_token = self._tokens.build(channel, agent_uid, 3600)
            llm_url = f"{self._s.public_base_url.rstrip('/')}/api/te/voice/llm/chat/completions?sid={sid}"
            data = await self._convo.join(name=sid, channel=channel, agent_token=agent_token, agent_uid=agent_uid,
                                    user_uid=user_uid, llm_url=llm_url, llm_api_key=self.llm_secret(sid),
                                    greeting=GREETING)
        except VoiceError as e:
            await self._col.update_one({"_id": sid}, {"$set": {"status": "failed", "error": str(e), "ended_at": now()}})
            await self._audit.record(customer_id=principal.customer_id, actor="system", action="voice.start",
                               outcome="error", error=str(e))
            raise DomainError("voice_unavailable", "Couldn't start the voice session. You can keep typing with Tez.") from e
        await self._col.update_one({"_id": sid}, {"$set": {"status": "active", "agent_id": data["agent_id"]}})
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="voice.start", outcome="ok",
                           input={"session_id": sid})
        # Only the public app id, channel, uid and a short-lived user token go to the client.
        return {"session_id": sid, "conversation_id": conv["_id"], "app_id": self._s.agora_app_id,
                "channel": channel, "uid": user_uid, "token": user_token, "expires_in": 3600}

    async def get(self, principal: Principal, session_id: str) -> dict:
        s = await self._col.find_one({"_id": session_id, "customer_id": principal.customer_id})
        if not s:
            raise DomainError("not_found", "No such voice session.")
        return s

    def view(self, s: dict) -> dict:
        return {"session_id": s["_id"], "conversation_id": s["conversation_id"], "status": s["status"],
                "started_at": iso(s["started_at"]), "ended_at": iso(s.get("ended_at"))}

    async def end(self, principal: Principal, session_id: str) -> dict:
        s = await self.get(principal, session_id)
        if s["status"] in {"ended", "failed"}:
            return self.view(s)
        error = None
        if s.get("agent_id") and self._convo:
            try:
                await self._convo.leave(s["agent_id"])
            except VoiceError as e:
                error = str(e)
        await self._col.update_one({"_id": session_id}, {"$set": {"status": "ended", "ended_at": now(), "error": error}})
        await self._audit.record(customer_id=principal.customer_id, actor="customer", action="voice.end",
                           outcome="error" if error else "ok", input={"session_id": session_id}, error=error)
        return self.view(await self._col.find_one({"_id": session_id}))

    # ---- LLM bridge
    async def session_for_llm(self, session_id: str, presented_secret: str) -> dict:
        s = await self._col.find_one({"_id": session_id})
        if not s or not self.verify_llm_secret(session_id, presented_secret) or s["status"] != "active":
            raise DomainError("forbidden", "Invalid voice session.")
        return s


def last_user_text(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            return c.strip()
        if isinstance(c, list):
            return " ".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text").strip()
    return ""


def utterance_key(session_id: str, messages: list[dict], text: str) -> str:
    return hashlib.sha256(f"{session_id}|{len(messages)}|{text}".encode()).hexdigest()[:32]


def sse_stream(reply: str, model: str = "te") -> Iterator[str]:
    """OpenAI chat.completion.chunk SSE, as Agora's custom-LLM contract requires."""
    cid, created = f"chatcmpl-{uuid.uuid4().hex[:12]}", int(time.time())

    def chunk(delta: dict, finish: str | None = None) -> str:
        return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                                      "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"
    yield chunk({"role": "assistant", "content": ""})
    words = reply.split(" ")
    for i in range(0, len(words), 8):                 # small chunks let TTS start early
        yield chunk({"content": " ".join(words[i:i + 8]) + (" " if i + 8 < len(words) else "")})
    yield chunk({}, "stop")
    yield "data: [DONE]\n\n"
