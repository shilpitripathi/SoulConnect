"""Provider-agnostic conversation context window builder.

Assembles recent chronological turns within bounded message and character
budgets without any superficial keyword-based emotion or advice classification
and without automatic memory injection.
"""

from collections.abc import Sequence

from app.ai.base import ChatMessage
from app.models.message import MessageRole

DEFAULT_MAX_MESSAGES = 20
DEFAULT_MAX_CHARS = 12_000


def build_conversation_context(
    messages: Sequence[ChatMessage],
    *,
    max_messages: int = DEFAULT_MAX_MESSAGES,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> list[ChatMessage]:
    """Select the most recent valid messages in chronological order.

    Rules:
    - Preserves message text and order faithfully (no keyword tagging/mutation).
    - Skips blank or system-role entries (system instructions live separately).
    - Stops adding older turns once `max_messages` or `max_chars` is reached.
    - Always keeps the latest non-empty message even if it exceeds `max_chars`.
    - When earlier history was trimmed and the oldest kept message is an
      assistant turn, drops that dangling leading assistant turn so the
      context starts cleanly on a user turn whenever possible.
    """
    if max_messages < 1:
        raise ValueError("max_messages must be at least 1.")
    if max_chars < 1:
        raise ValueError("max_chars must be at least 1.")

    eligible = [
        ChatMessage(role=msg.role, content=msg.content)
        for msg in messages
        if msg.role in (MessageRole.USER, MessageRole.ASSISTANT)
        and msg.content
        and msg.content.strip()
    ]
    if not eligible:
        return []

    selected_reversed: list[ChatMessage] = []
    total_chars = 0

    for msg in reversed(eligible):
        msg_len = len(msg.content)
        if selected_reversed:
            if len(selected_reversed) >= max_messages:
                break
            if total_chars + msg_len > max_chars:
                break
        selected_reversed.append(msg)
        total_chars += msg_len

    was_trimmed = len(selected_reversed) < len(eligible)
    selected = list(reversed(selected_reversed))

    if was_trimmed and len(selected) > 1 and selected[0].role == MessageRole.ASSISTANT:
        selected = selected[1:]

    return selected
