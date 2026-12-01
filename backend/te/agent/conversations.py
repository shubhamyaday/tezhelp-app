"""Conversation persistence (full Anthropic message history + a UI transcript) with a per-conversation turn lock."""
from __future__ import annotations

from datetime import timedelta

from ..common import DomainError, iso, new_id, now
from ..principal import Principal

MAX_WINDOW = 40


class ConversationStore:
    def __init__(self, db):
        self._col = db.te_conversations

    async def open(self, principal: Principal, conversation_id: str | None, channel: str) -> dict:
        if conversation_id:
            conv = await self._col.find_one({"_id": conversation_id, "customer_id": principal.customer_id})
            if not conv:
                raise DomainError("not_found", "No such conversation.")
            return conv
        ts = now()
        conv = {"_id": new_id("CNV", 10), "customer_id": principal.customer_id, "channel": channel,
                "messages": [], "transcript": [], "processed": {}, "lock_until": None,
                "created_at": ts, "updated_at": ts}
        await self._col.insert_one(conv)
        return conv

    async def acquire(self, conversation_id: str, ttl_seconds: int = 90) -> bool:
        ts = now()
        res = await self._col.update_one(
            {"_id": conversation_id, "$or": [{"lock_until": None}, {"lock_until": {"$lt": ts}}]},
            {"$set": {"lock_until": ts + timedelta(seconds=ttl_seconds)}})
        return res.modified_count == 1

    async def release(self, conversation_id: str) -> None:
        await self._col.update_one({"_id": conversation_id}, {"$set": {"lock_until": None}})

    async def save(self, conv: dict) -> None:
        await self._col.update_one({"_id": conv["_id"]}, {"$set": {
            "messages": conv["messages"], "transcript": conv["transcript"], "processed": conv["processed"],
            "updated_at": now()}})

    async def transcript(self, principal: Principal, conversation_id: str) -> list[dict]:
        conv = await self._col.find_one({"_id": conversation_id, "customer_id": principal.customer_id})
        if not conv:
            raise DomainError("not_found", "No such conversation.")
        return [{**t, "at": iso(t["at"])} for t in conv["transcript"]]

    async def latest(self, principal: Principal, channel: str = "text") -> dict | None:
        """Most recent conversation for the customer (so the app can restore the thread after a reload)."""
        conv = await self._col.find_one({"customer_id": principal.customer_id, "channel": channel}, sort=[("updated_at", -1)])
        if not conv:
            return None
        return {"conversation_id": conv["_id"], "transcript": [{**t, "at": iso(t["at"])} for t in conv["transcript"]][-60:]}

    async def list(self, principal: Principal, limit: int = 20) -> list[dict]:
        cur = self._col.find({"customer_id": principal.customer_id}, {"transcript": {"$slice": -1}, "channel": 1,
                                                                      "updated_at": 1}).sort("updated_at", -1).limit(limit)
        return [{"conversation_id": c["_id"], "channel": c["channel"], "updated_at": iso(c["updated_at"]),
                 "last": (c.get("transcript") or [{}])[-1].get("text")} for c in await cur.to_list(limit)]


def window(messages: list[dict], size: int = MAX_WINDOW) -> list[dict]:
    """Trim old history without ever splitting a tool_use from its tool_result:
    the window always starts at a user message that carries plain text."""
    if len(messages) <= size:
        return messages
    for i in range(len(messages) - size, len(messages)):
        m = messages[i]
        if m["role"] == "user" and (isinstance(m["content"], str) or any(b.get("type") == "text" for b in m["content"])):
            return messages[i:]
    return messages[-2:]
