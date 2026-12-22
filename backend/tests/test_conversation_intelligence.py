"""Unit tests verifying Milestone 3 Core Conversation Intelligence v1 instructions.

Note: These tests validate prompt/instruction structure and provider wiring only.
Because Gemini API credentials are not configured, live model response behavior
has NOT been tested or claimed here.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

from app.ai import (
    ChatMessage,
    GeminiAIProvider,
    MockAIProvider,
    SOULCONNECT_SYSTEM_INSTRUCTION,
)
from app.models import MessageRole


def test_instruction_covers_all_three_conversational_modes() -> None:
    """System instruction must cover listening, thinking together, and advice."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()

    # Listening mode
    assert "venting" in prompt or "simply wants to be heard" in prompt
    assert "unsolicited advice" in prompt
    assert "do not force follow-up questions" in prompt

    # Thinking together mode
    assert "confused" in prompt and "uncertain" in prompt
    assert "explore their thoughts" in prompt
    assert "different perspectives" in prompt
    assert "prematurely jumping to conclusions" in prompt

    # Advice mode
    assert "explicitly asks for suggestions" in prompt
    assert "actionable suggestions" in prompt
    assert "situation and constraints" in prompt
    assert "generic motivational" in prompt


def test_instruction_covers_intent_recognition_and_hidden_labels() -> None:
    """Instruction must respect explicit requests, shift per turn, and hide labels."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()

    assert "respect explicit user requests" in prompt
    assert "infer what the user needs from context" in prompt
    assert "do not assume that every negative emotion means the user wants advice" in prompt
    assert "shift naturally within the same conversation" in prompt
    assert "never reveal internal intent labels" in prompt


def test_instruction_covers_natural_conversation_and_context_awareness() -> None:
    """Instruction must discourage robotic replies, forced questions, and fake memory."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()

    assert "repetitive empathetic phrases" in prompt
    assert "robotic acknowledgements" in prompt
    assert "unnecessary follow-up questions at the end of every response" in prompt
    assert "proportionate to the user's message" in prompt
    assert "chronological conversation history" in prompt
    assert "do not fabricate facts" in prompt


def test_instruction_preserves_safety_and_non_dependency_boundaries() -> None:
    """Instruction must retain non-human, non-therapist, non-romantic, and crisis rules."""
    prompt = SOULCONNECT_SYSTEM_INSTRUCTION.lower()

    assert "non-romantic" in prompt
    assert "never claim to be human" in prompt
    assert "emotions" in prompt
    assert "therapist" in prompt
    assert "diagnose" in prompt
    assert "never encourage emotional dependency" in prompt
    assert "crisis helpline" in prompt or "emergency services" in prompt


def test_gemini_provider_passes_v1_instruction_and_multi_turn_history() -> None:
    """Mocked Gemini provider forwards updated instruction and chronological turns."""
    mock_client = MagicMock()
    mock_client.interactions.create.return_value = SimpleNamespace(
        output_text="Mocked reply for wiring verification only."
    )
    provider = GeminiAIProvider(
        api_key="test-key-not-real",
        model="configured-model",
        client=mock_client,
    )

    # Multi-turn conversation where user need shifts from listening -> explicit advice
    history = [
        ChatMessage(role=MessageRole.USER, content="Today drained me. Just want to vent."),
        ChatMessage(role=MessageRole.ASSISTANT, content="That sounds exhausting."),
        ChatMessage(
            role=MessageRole.USER,
            content="Actually, what practical steps could I take tomorrow?",
        ),
    ]
    response = provider.generate_reply(history)

    assert response.provider == "gemini"
    assert response.is_mock is False
    kwargs = mock_client.interactions.create.call_args.kwargs
    assert kwargs["system_instruction"] == SOULCONNECT_SYSTEM_INSTRUCTION
    assert kwargs["store"] is False
    assert [step["type"] for step in kwargs["input"]] == [
        "user_input",
        "model_output",
        "user_input",
    ]
    assert kwargs["input"][0]["content"][0]["text"] == history[0].content
    assert kwargs["input"][2]["content"][0]["text"] == history[2].content


def test_mock_provider_remains_explicitly_labeled_and_does_not_expose_intent_labels() -> None:
    """Mock provider continues returning labeled dev replies without internal intent labels."""
    provider = MockAIProvider()
    reply = provider.generate_reply(
        [ChatMessage(role=MessageRole.USER, content="I just want to vent today.")]
    )

    assert reply.provider == "mock"
    assert reply.is_mock is True
    assert "[MOCK AI - DEVELOPMENT ONLY]" in reply.content
    lowered = reply.content.lower()
    assert "listening mode" not in lowered
    assert "thinking together mode" not in lowered
    assert "advice mode" not in lowered
