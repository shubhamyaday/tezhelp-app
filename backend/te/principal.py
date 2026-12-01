"""Who is acting. Built only from the authenticated TezHelp user (core.current_user), never from client or LLM input."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    customer_id: str                 # TezHelp users.id
    role: str = "customer"           # "customer" | "operations" (TezHelp role "admin")
    name: str | None = None

    @property
    def is_operations(self) -> bool:
        return self.role == "operations"

    @classmethod
    def from_user(cls, user: dict, *, as_customer: bool = False) -> "Principal":
        ops = user.get("role") == "admin" and not as_customer
        return cls(customer_id=user["id"], role="operations" if ops else "customer", name=user.get("name"))
