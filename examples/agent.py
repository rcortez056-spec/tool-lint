"""A made-up support agent's tools. The code changed; tools.json did not keep up."""
from typing import Literal


def send_refund(order_id: str, amount_usd: float, reason: str):
    """`amount` was renamed to `amount_usd`, and `reason` was added."""


def get_order(order_id: str):
    """Unchanged."""


def set_priority(ticket_id: int, level: Literal["low", "high"] = "low"):
    """`medium` was removed."""
