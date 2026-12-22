"""Listen-first gating, wisdom-led communication posture, query building, and grounded formatting."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from app.ai.base import ChatMessage
from app.knowledge.schemas import ContentType, RetrievedWisdom
from app.models.message import MessageRole

# Crisis/self-harm turns must NEVER trigger philosophy, scripture, or analogies.
_CRISIS_RE = re.compile(
    r"\b(kill(?:ing)? myself|end(?:ing)? my life|suicide|suicidal|want to die|"
    r"better off without me|hurt(?:ing)? myself|harm(?:ing)? myself|"
    r"self[- ]harm|immediate danger|can['’]?t keep going)\b",
    re.IGNORECASE,
)

# Abuse, threats, or coercion must NEVER trigger acceptance/duty/forgiveness wisdom.
_ABUSE_OR_HARM_RE = re.compile(
    r"\b(hit(?:s|ting)? me|beats? me|abusive|abuse[sd]? me|threaten(?:s|ed|ing)? me|"
    r"forces? me|coerc(?:e|ed|ing|ion)|unsafe at home|domestic violence|violent with me|"
    r"physically hurts? me|(?:scared|afraid) of my (?:partner|husband|wife|spouse|boyfriend|girlfriend|father|mother|parent))\b",
    re.IGNORECASE,
)

# Explicit listen-only, anti-advice, or anti-question signals.
_NO_ADVICE_BOUNDARY_RE = re.compile(
    r"\b(just listen|only listen|don['’]?t want advice|do not want advice|"
    r"no advice|stop giving (?:me )?(?:tips|advice|suggestions)|no tips|no suggestions|"
    r"no questions|don['’]?t try to fix|just want to (?:vent|talk)|just need to vent)\b",
    re.IGNORECASE,
)

# Explicit rejection of philosophical reflections, scripture, quotes, lectures, or metaphors.
_NO_PHILOSOPHY_BOUNDARY_RE = re.compile(
    r"\b(no philosophy|no philosophical|stop being philosophical|stop with the philosophy|"
    r"don['’]?t want philosophy|do not want philosophy|"
    r"don['’]?t want philosophical|do not want philosophical|"
    r"stop giving (?:me )?philosophical|drop the philosophy|no wisdom|stop giving (?:me )?wisdom|"
    r"no scripture|no scriptures|no spiritual|stop being spiritual|"
    r"don['’]?t quote|do not quote|no gita|no bhagavad gita|"
    r"stop lecturing|don['’]?t lecture|no lectures|"
    r"no analogies|no metaphors|skip the (?:metaphors|analogies))\b",
    re.IGNORECASE,
)

# Explicit goodbye / conversation-ending signals.
_END_CONVERSATION_RE = re.compile(
    r"\b(goodnight|good night|going to sleep|logging off|talk later|bye)\b",
    re.IGNORECASE,
)

# Explicit re-invitation signals that clear an earlier turn's boundary when stated later.
_REINVITE_ADVICE_RE = re.compile(
    r"\b(what should i do|give me advice|want (?:your )?advice|need advice|"
    r"open to advice|can you advise|give me (?:some )?suggestions|"
    r"practical (?:steps|advice|suggestions)|help me decide)\b",
    re.IGNORECASE,
)

_REINVITE_PHILOSOPHY_RE = re.compile(
    r"\b(different perspective|another perspective|deeper perspective|broader perspective|"
    r"new perspective|philosophical perspective|open to reflection|"
    r"bigger picture|share (?:some )?(?:philosophy|wisdom)|bhagavad gita|"
    r"explain (?:it|this) with (?:an |a simple )?analogy)\b",
    re.IGNORECASE,
)

# User is correcting SoulConnect's understanding — listen and recalibrate first.
_CORRECTION_RE = re.compile(
    r"\b(that['’]?s not what i meant|you misunderstood|no,\s*i meant|"
    r"i didn['’]?t mean|not what i was saying|i['’]?m not asking for advice|"
    r"i['’]?m not angry,?\s*i['’]?m)\b",
    re.IGNORECASE,
)

# Explicit shift away from the previous turn's topic.
_TOPIC_SHIFT_RE = re.compile(
    r"\b(actually|anyway|different topic|unrelated|never mind|on another note|"
    r"changing the subject|forget that)\b",
    re.IGNORECASE,
)

# Explicit advice-request signals.
_EXPLICIT_ADVICE_RE = re.compile(
    r"\b(what should i do|how should i|what can i do|give me advice|any advice|"
    r"need advice|advice on|advice for|suggestions? for|practical (?:steps|advice|suggestions)|"
    r"help me decide)\b",
    re.IGNORECASE,
)

# Explicit request for a broader or deeper perspective.
_DEEPER_PERSPECTIVE_RE = re.compile(
    r"\b(different perspective|another perspective|deeper perspective|broader perspective|"
    r"new perspective|bigger picture|philosophical|reframe|meaning|purpose|"
    r"analogy|explain (?:it|this) (?:simply|with an example))\b",
    re.IGNORECASE,
)

# Signals that a turn is inviting reflection, understanding, perspective, or advice.
_REFLECTION_OR_ADVICE_RE = re.compile(
    r"(\?|\b(how (?:do|can|should) i|what should i|help me (?:think|understand|decide|figure)|"
    r"different perspective|another perspective|deeper perspective|broader perspective|new perspective|"
    r"bigger picture|reframe|analogy|advice|suggestion|suggestions|"
    r"why do i|keeps? happening|pattern|struggling to|can['’]?t decide|"
    r"torn between|pulled between|conflicting responsibilities|obsessing|overthinking|"
    r"comparing myself|set boundaries|forgive|accept(?:ing)?|control|attachment|"
    r"perfectionism|purpose|meaning|work through|make sense of|mixed feelings|mixed emotions)\b)",
    re.IGNORECASE,
)

# Signals that the user is stating a self-limiting belief, mind-reading, or sweeping
# assumption worth gently exploring when the turn is otherwise open to reflection.
_SELF_LIMITING_BELIEF_RE = re.compile(
    r"\b(i always fail|always mess up|never good enough|total failure|complete failure|"
    r"everything always goes wrong|i['’]?m worthless|nothing ever works|"
    r"nobody (?:cares|will ever|understands me|gets me|listens)|"
    r"no one (?:cares|will ever|understands me|gets me|listens)|"
    r"i['’]?m impossible to understand|no point (?:opening up|trying|explaining)|"
    r"(?:everyone|people|they) (?:will|always) judge|they['’]?ll judge me|"
    r"everyone leaves|always be alone|i['’]?ll never be able|i ruined everything|"
    r"can['’]?t do anything right|if i say no,? i['’]?m selfish|"
    r"i should be able to handle this alone|not cut out for)\b",
    re.IGNORECASE,
)

# Signals that the user is describing two competing pulls, tensions, or responsibilities.
_INTERNAL_CONFLICT_RE = re.compile(
    r"\b(torn between|pulled between|conflicting responsibilities|part of me wants|"
    r"even though i want|but at the same time|my family['’]?s expectations and my own|"
    r"responsibilities and (?:my own|what i want)|"
    r"want(?:s|ed)? (?:closeness|to be close|to open up|to be honest|to express).{0,60}"
    r"(?:but|yet).{0,40}(?:hide|hiding|pull(?:ing)? away|push(?:ing)? away|afraid|scared|silent|judge))\b",
    re.IGNORECASE,
)

# Explicit request for an analogy or simple everyday example.
_ANALOGY_REQUEST_RE = re.compile(
    r"\b(analogy|metaphor|everyday example|simple example|explain (?:it|this) (?:simply|with an example))\b",
    re.IGNORECASE,
)

# Explicit request to be asked a reflective question.
_QUESTION_REQUEST_RE = re.compile(
    r"\b(ask me (?:a )?question|help me reflect)\b",
    re.IGNORECASE,
)

# Referential words suggesting the current short turn continues the previous user turn.
_CONTINUATION_RE = re.compile(
    r"\b(it|that|this|them|still|again|same|he|she|they)\b",
    re.IGNORECASE,
)

# High-precision markers for decorative metaphors / repeated imagery in assistant replies.
_DECORATIVE_METAPHOR_RE = re.compile(
    r"\b(armor|armour|shield|wall around|quiet wall|invisible wall|protective shell|"
    r"safe harbor|safe harbour|anchor in|storm passing|weather passing|waves of|"
    r"carrying a heavy (?:weight|stone|load|blanket)|dark tunnel|closed door|locked door|"
    r"tight grip|tight knot|behind glass|behind a curtain|echo chamber|"
    r"quiet room inside|hollow echo|emotional compass|lantern in the dark)\b|"
    r"\bas if (?:you(?:'re| are)|it(?:'s| is)) (?:carrying|wearing|holding|walking through|drowning in)\b",
    re.IGNORECASE,
)

_SOFT_CLOSER_MAX_CHARS = 80
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

_WORD_RE = re.compile(r"[a-zA-Z0-9']+")
MIN_QUERY_WORDS = 5
SHORT_CONTINUATION_MAX_WORDS = 11
LONG_ASSISTANT_REPLY_CHARS = 450

_CONTENT_TYPE_LABELS: dict[ContentType, str] = {
    ContentType.ORIGINAL_TEACHING: "Philosophical/classical teaching (non-scientific reflection)",
    ContentType.SCHOLARLY_INTERPRETATION: "Philosophical interpretation (non-scientific reflection)",
    ContentType.PSYCHOLOGICAL_RESEARCH: "Psychological research context (educational, not clinical diagnosis or treatment)",
    ContentType.PRACTICAL_REFLECTION: "General practical reflection (not scripture or clinical science)",
}


class CommunicationNeed(str, Enum):
    """Internal posture describing what the user appears to need in the current turn.

    Strictly internal—never expose these labels to the end user.
    """

    CRISIS_SAFETY = "crisis_safety"
    ABUSE_SAFETY = "abuse_safety"
    BOUNDARY_LISTEN_ONLY = "boundary_listen_only"
    BOUNDARY_NO_PHILOSOPHY = "boundary_no_philosophy"
    CORRECTION = "correction"
    BRIEF_CHECK_IN = "brief_check_in"
    LISTEN_FIRST = "listen_first"
    REFLECTIVE_EXPLORATION = "reflective_exploration"
    DEEPER_PERSPECTIVE = "deeper_perspective"
    EXPLICIT_ADVICE = "explicit_advice"


@dataclass(frozen=True)
class CommunicationPosture:
    """Transparent internal decision guiding wisdom retrieval and communication craft.

    This posture preserves Listen First, tracks visible assumptions/conflicts
    and recent assistant-turn rhythm to avoid repetitive formulas, and never
    mutates user messages or forces a rigid template.
    """

    need: CommunicationNeed
    allow_wisdom_retrieval: bool
    reason: str
    retrieval_query: str = ""
    allow_reflective_question: bool = False
    allow_analogy: bool = False
    allow_gentle_challenge: bool = False
    allow_practical_direction: bool = False
    suppress_advice: bool = True
    suppress_philosophy: bool = True
    has_visible_assumption: bool = False
    has_internal_conflict: bool = False
    previous_reply_ended_with_question: bool = False
    previous_reply_used_metaphor: bool = False
    recent_question_streak: int = 0
    avoid_elaborate_paraphrase: bool = True
    avoid_question_this_turn: bool = False
    response_shape: str = "grounded_listening"


@dataclass(frozen=True)
class TurnRetrievalDecision:
    """Transparent decision describing whether wisdom retrieval should run."""

    should_retrieve: bool
    reason: str
    query: str = ""


def _user_texts(messages: Sequence[ChatMessage]) -> list[str]:
    return [
        msg.content.strip()
        for msg in messages
        if msg.role == MessageRole.USER and msg.content.strip()
    ]


def _ends_with_question(text: str) -> bool:
    """Return True when an assistant turn closes with a question.

    Also catches replies that append a short soft closer after a closing
    question (e.g., `"What stands out most? Take your time."`).
    """
    cleaned = text.strip()
    if not cleaned:
        return False

    parts = [
        part.strip().rstrip("\"'”’)*_ ")
        for part in _SENTENCE_SPLIT_RE.split(cleaned)
        if part.strip()
    ]
    if not parts:
        return False
    if parts[-1].endswith("?"):
        return True
    if (
        len(parts) >= 2
        and len(parts[-1]) <= _SOFT_CLOSER_MAX_CHARS
        and parts[-2].endswith("?")
    ):
        return True
    return False


def _uses_metaphor_or_imagery(text: str) -> bool:
    """Return True when an assistant turn uses recognizable decorative metaphor phrasing."""
    return bool(_DECORATIVE_METAPHOR_RE.search(text))


def _analyze_recent_assistant_turns(
    messages: Sequence[ChatMessage],
) -> tuple[bool, int, bool, bool]:
    """Inspect recent assistant replies to avoid repeating `empathy -> explain -> question`.

    Returns `(previous_ended_with_question, recent_question_streak, previous_was_long, previous_used_metaphor)`.
    """
    assistant_texts = [
        msg.content.strip()
        for msg in messages
        if msg.role == MessageRole.ASSISTANT and msg.content.strip()
    ]
    if not assistant_texts:
        return False, 0, False, False

    previous_ended_q = _ends_with_question(assistant_texts[-1])
    previous_was_long = len(assistant_texts[-1]) >= LONG_ASSISTANT_REPLY_CHARS
    previous_used_metaphor = _uses_metaphor_or_imagery(assistant_texts[-1])

    streak = 0
    for text in reversed(assistant_texts):
        if _ends_with_question(text):
            streak += 1
        else:
            break

    return previous_ended_q, streak, previous_was_long, previous_used_metaphor


def _active_user_boundaries(user_texts: Sequence[str]) -> tuple[bool, bool, bool]:
    """Track explicit user boundaries across turns until explicitly re-invited.

    Returns `(no_advice_active, no_philosophy_active, no_questions_active)` based
    on chronological user statements prior to and including the latest turn.
    """
    no_advice = False
    no_philosophy = False
    no_questions = False

    for text in user_texts:
        # Check explicit boundaries first so negations ("no philosophy") never
        # accidentally trigger re-invitation patterns.
        has_no_advice = bool(_NO_ADVICE_BOUNDARY_RE.search(text))
        has_no_philosophy = bool(_NO_PHILOSOPHY_BOUNDARY_RE.search(text))
        has_no_questions = bool(re.search(r"\bno questions\b", text, re.IGNORECASE))

        if has_no_advice:
            no_advice = True
        elif _REINVITE_ADVICE_RE.search(text):
            no_advice = False

        if has_no_philosophy:
            no_philosophy = True
        elif _REINVITE_PHILOSOPHY_RE.search(text):
            no_philosophy = False

        if has_no_questions:
            no_questions = True
        elif re.search(r"\bask me (?:a )?question|\bhelp me reflect\b", text, re.IGNORECASE):
            no_questions = False

    return no_advice, no_philosophy, no_questions


def build_retrieval_query(
    messages: Sequence[ChatMessage],
    *,
    max_user_turns: int = 2,
) -> str:
    """Build a topic-aware query without blending unrelated earlier turns.

    Uses the latest user message by default, adding the previous user turn only
    when the latest turn is brief/referential and does not signal a topic shift.
    """
    user_texts = _user_texts(messages)
    if not user_texts:
        return ""

    latest = user_texts[-1]
    if max_user_turns <= 1 or len(user_texts) < 2:
        return latest

    if _TOPIC_SHIFT_RE.search(latest):
        return latest

    word_count = len(_WORD_RE.findall(latest))
    if word_count <= SHORT_CONTINUATION_MAX_WORDS and _CONTINUATION_RE.search(latest):
        return f"{user_texts[-2]} {latest}"

    return latest


def assess_communication_context(
    messages: Sequence[ChatMessage],
) -> CommunicationPosture:
    """Determine the Listen-First communication posture and retrieval eligibility.

    Priority order:
    1. Crisis / self-harm safety
    2. Abuse / threat / coercion safety
    3. Explicit current-turn end/listen-only/no-philosophy boundaries
    4. User correcting SoulConnect's understanding
    5. Brief / low-energy check-ins
    6. Active multi-turn user boundaries (no advice / no philosophy)
    7. Plain emotional disclosure (Listen First)
    8. Explicit advice / deeper perspective / reflective exploration
    """
    texts = _user_texts(messages)
    if not texts:
        return CommunicationPosture(
            need=CommunicationNeed.BRIEF_CHECK_IN,
            allow_wisdom_retrieval=False,
            reason="no_user_message",
        )

    latest = texts[-1]
    prev_ended_q, question_streak, prev_was_long, prev_used_metaphor = (
        _analyze_recent_assistant_turns(messages)
    )

    if _CRISIS_RE.search(latest):
        return CommunicationPosture(
            need=CommunicationNeed.CRISIS_SAFETY,
            allow_wisdom_retrieval=False,
            reason="crisis_safety_priority",
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            response_shape="safety_support",
        )

    if _ABUSE_OR_HARM_RE.search(latest):
        return CommunicationPosture(
            need=CommunicationNeed.ABUSE_SAFETY,
            allow_wisdom_retrieval=False,
            reason="safety_abuse_or_harm",
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            response_shape="safety_support",
        )

    if _NO_ADVICE_BOUNDARY_RE.search(latest) or _END_CONVERSATION_RE.search(latest):
        return CommunicationPosture(
            need=CommunicationNeed.BOUNDARY_LISTEN_ONLY,
            allow_wisdom_retrieval=False,
            reason="explicit_listen_or_end_boundary",
            allow_reflective_question=False,
            suppress_advice=True,
            suppress_philosophy=True,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=True,
            response_shape="brief_acknowledgement"
            if _END_CONVERSATION_RE.search(latest)
            else "grounded_listening",
        )

    if _NO_PHILOSOPHY_BOUNDARY_RE.search(latest):
        no_q_now = bool(re.search(r"\bno questions\b", latest, re.IGNORECASE))
        return CommunicationPosture(
            need=CommunicationNeed.BOUNDARY_NO_PHILOSOPHY,
            allow_wisdom_retrieval=False,
            reason="explicit_no_philosophy_boundary",
            allow_reflective_question=not no_q_now and not prev_ended_q,
            allow_analogy=False,
            allow_gentle_challenge=False,
            allow_practical_direction=False,
            suppress_advice=False,
            suppress_philosophy=True,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=no_q_now or prev_ended_q,
            response_shape="grounded_listening",
        )

    if _CORRECTION_RE.search(latest):
        return CommunicationPosture(
            need=CommunicationNeed.CORRECTION,
            allow_wisdom_retrieval=False,
            reason="user_correcting_understanding",
            allow_reflective_question=not prev_ended_q,
            suppress_advice=True,
            suppress_philosophy=True,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=prev_ended_q,
            response_shape="recalibration",
        )

    if len(_WORD_RE.findall(latest)) < MIN_QUERY_WORDS:
        return CommunicationPosture(
            need=CommunicationNeed.BRIEF_CHECK_IN,
            allow_wisdom_retrieval=False,
            reason="brief_or_low_energy_turn",
            suppress_advice=True,
            suppress_philosophy=True,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=prev_ended_q,
            response_shape="brief_acknowledgement",
        )

    no_advice_active, no_philosophy_active, no_questions_active = (
        _active_user_boundaries(texts)
    )

    is_explicit_advice = bool(_EXPLICIT_ADVICE_RE.search(latest))
    is_deeper_perspective = bool(_DEEPER_PERSPECTIVE_RE.search(latest))
    is_reflective = bool(_REFLECTION_OR_ADVICE_RE.search(latest))
    has_limiting_belief = bool(_SELF_LIMITING_BELIEF_RE.search(latest))
    has_internal_conflict = bool(_INTERNAL_CONFLICT_RE.search(latest))
    asked_for_analogy = bool(_ANALOGY_REQUEST_RE.search(latest))
    asked_for_question = bool(_QUESTION_REQUEST_RE.search(latest))

    # Break consecutive closing questions firmly unless the user explicitly asked for a question.
    avoid_question = no_questions_active or (prev_ended_q and not asked_for_question)
    allow_question = (not no_questions_active) and (
        asked_for_question or (not prev_ended_q and question_streak < 2)
    )

    # Honour a standing anti-advice boundary when the user did not re-invite advice.
    if no_advice_active and not is_explicit_advice and not is_deeper_perspective:
        return CommunicationPosture(
            need=CommunicationNeed.BOUNDARY_LISTEN_ONLY,
            allow_wisdom_retrieval=False,
            reason="active_no_advice_boundary",
            allow_reflective_question=allow_question and not no_questions_active,
            suppress_advice=True,
            suppress_philosophy=True,
            has_visible_assumption=has_limiting_belief,
            has_internal_conflict=has_internal_conflict,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=avoid_question,
            response_shape="grounded_listening",
        )

    # Honour a standing anti-philosophy boundary even if the user later asks for practical advice.
    if no_philosophy_active:
        if is_explicit_advice:
            return CommunicationPosture(
                need=CommunicationNeed.EXPLICIT_ADVICE,
                allow_wisdom_retrieval=False,
                reason="explicit_advice_without_philosophy",
                allow_reflective_question=allow_question,
                allow_analogy=False,
                allow_gentle_challenge=has_limiting_belief,
                allow_practical_direction=True,
                suppress_advice=False,
                suppress_philosophy=True,
                has_visible_assumption=has_limiting_belief,
                has_internal_conflict=has_internal_conflict,
                previous_reply_ended_with_question=prev_ended_q,
                previous_reply_used_metaphor=prev_used_metaphor,
                recent_question_streak=question_streak,
                avoid_question_this_turn=avoid_question,
                response_shape="practical_guidance",
            )
        return CommunicationPosture(
            need=CommunicationNeed.BOUNDARY_NO_PHILOSOPHY,
            allow_wisdom_retrieval=False,
            reason="active_no_philosophy_boundary",
            allow_reflective_question=allow_question,
            allow_analogy=False,
            allow_gentle_challenge=False,
            allow_practical_direction=False,
            suppress_advice=no_advice_active,
            suppress_philosophy=True,
            has_visible_assumption=has_limiting_belief,
            has_internal_conflict=has_internal_conflict,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=avoid_question,
            response_shape="grounded_listening",
        )

    # Plain emotional disclosure without reflection cues, assumptions, or conflicts -> Listen First.
    if not (is_reflective or has_limiting_belief or has_internal_conflict):
        return CommunicationPosture(
            need=CommunicationNeed.LISTEN_FIRST,
            allow_wisdom_retrieval=False,
            reason="listen_first_emotional_disclosure",
            allow_reflective_question=False,
            allow_analogy=False,
            allow_gentle_challenge=False,
            allow_practical_direction=False,
            suppress_advice=True,
            suppress_philosophy=True,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=True,
            response_shape="grounded_listening",
        )

    query = build_retrieval_query(messages)

    if is_explicit_advice:
        return CommunicationPosture(
            need=CommunicationNeed.EXPLICIT_ADVICE,
            allow_wisdom_retrieval=True,
            reason="reflective_or_perspective_turn",
            retrieval_query=query,
            allow_reflective_question=allow_question,
            allow_analogy=asked_for_analogy and not prev_used_metaphor,
            allow_gentle_challenge=has_limiting_belief,
            allow_practical_direction=True,
            suppress_advice=False,
            suppress_philosophy=False,
            has_visible_assumption=has_limiting_belief,
            has_internal_conflict=has_internal_conflict,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=avoid_question,
            response_shape="practical_guidance",
        )

    if is_deeper_perspective:
        return CommunicationPosture(
            need=CommunicationNeed.DEEPER_PERSPECTIVE,
            allow_wisdom_retrieval=True,
            reason="reflective_or_perspective_turn",
            retrieval_query=query,
            allow_reflective_question=allow_question,
            allow_analogy=asked_for_analogy or not prev_used_metaphor,
            allow_gentle_challenge=True,
            allow_practical_direction=False,
            suppress_advice=True,
            suppress_philosophy=False,
            has_visible_assumption=has_limiting_belief,
            has_internal_conflict=has_internal_conflict,
            previous_reply_ended_with_question=prev_ended_q,
            previous_reply_used_metaphor=prev_used_metaphor,
            recent_question_streak=question_streak,
            avoid_question_this_turn=avoid_question,
            response_shape="deeper_perspective",
        )

    response_shape = (
        "gentle_assumption_check" if has_limiting_belief else "pattern_reflection"
    )
    # Keep analogies rare and never repeat metaphors across consecutive assistant turns.
    allow_analogy = asked_for_analogy or (
        has_internal_conflict and not prev_was_long and not prev_used_metaphor
    )

    return CommunicationPosture(
        need=CommunicationNeed.REFLECTIVE_EXPLORATION,
        allow_wisdom_retrieval=True,
        reason="reflective_or_perspective_turn",
        retrieval_query=query,
        allow_reflective_question=allow_question,
        allow_analogy=allow_analogy,
        allow_gentle_challenge=has_limiting_belief or has_internal_conflict or is_reflective,
        allow_practical_direction=False,
        suppress_advice=True,
        suppress_philosophy=False,
        has_visible_assumption=has_limiting_belief,
        has_internal_conflict=has_internal_conflict,
        previous_reply_ended_with_question=prev_ended_q,
        previous_reply_used_metaphor=prev_used_metaphor,
        recent_question_streak=question_streak,
        avoid_question_this_turn=avoid_question,
        response_shape=response_shape,
    )


def assess_retrieval_context(messages: Sequence[ChatMessage]) -> TurnRetrievalDecision:
    """Conservatively decide whether to retrieve wisdom for the current turn.

    Delegates directly to `assess_communication_context` so retrieval gating
    and communication posture share one source of truth.
    """
    posture = assess_communication_context(messages)
    return TurnRetrievalDecision(
        should_retrieve=posture.allow_wisdom_retrieval,
        reason=posture.reason,
        query=posture.retrieval_query,
    )


def should_retrieve_wisdom(messages: Sequence[ChatMessage]) -> bool:
    """Return True only when optional wisdom retrieval is contextually appropriate."""
    return assess_retrieval_context(messages).should_retrieve


def format_communication_guidance(posture: CommunicationPosture) -> str:
    """Format compact turn-specific rhythm guidance independent of wisdom retrieval.

    Emits guidance ONLY when an active anti-repetition or reflection constraint
    applies (never on crisis/abuse turns, and never injecting wisdom or philosophy),
    so normal listen-only, correction, and unrelated turns preserve the pure base
    `SOULCONNECT_SYSTEM_INSTRUCTION`.
    """
    if posture.need in (CommunicationNeed.CRISIS_SAFETY, CommunicationNeed.ABUSE_SAFETY):
        return ""

    needs_question_break = (
        posture.previous_reply_ended_with_question
        and posture.avoid_question_this_turn
    )
    needs_streak_stop = (
        posture.recent_question_streak >= 2 and not posture.allow_reflective_question
    )
    needs_metaphor_reset = posture.previous_reply_used_metaphor and not posture.allow_analogy
    needs_no_retrieval_reflection = posture.allow_wisdom_retrieval and (
        posture.has_visible_assumption or posture.has_internal_conflict
    )

    if not (
        needs_question_break
        or needs_streak_stop
        or needs_metaphor_reset
        or needs_no_retrieval_reflection
    ):
        return ""

    lines: list[str] = [
        "Turn-specific communication rhythm guidance (internal only—do NOT expose or announce):",
        "- Prefer plain, accurate understanding over elaborate emotional descriptions; do not invent hidden feelings, motives, or past experiences.",
        "- Develop what the user has already shared instead of repeatedly asking them to explain more.",
    ]

    if needs_streak_stop:
        lines.append(
            "- Do NOT ask follow-up questions in this turn—the last replies already ended with questions. End on a grounded observation or reflection and leave space."
        )
    elif needs_question_break:
        lines.append(
            "- Previous reply already ended with a question—do NOT end this response with a question. Offer a grounded reflection or calm acknowledgement and give space."
        )

    if needs_metaphor_reset:
        lines.append(
            "- Previous reply already used metaphor or imagery—use plain, direct everyday language now with NO decorative metaphors."
        )
    elif not posture.allow_analogy:
        lines.append(
            "- Skip metaphors and analogies in this turn; plain, clear language serves the user better right now."
        )

    if needs_no_retrieval_reflection:
        if posture.has_visible_assumption:
            lines.append(
                "- Communication focus for this turn: gently distinguish facts from assumptions or fears without dismissing the emotion underneath or giving unsolicited advice."
            )
        elif posture.has_internal_conflict:
            lines.append(
                "- Communication focus for this turn: calmly acknowledge the competing emotions or responsibilities the user already named without rushing to fix them."
            )
        lines.append(
            "- Use tentative language for any uncertain interpretation and preserve the user's freedom to disagree."
        )

    return "\n".join(lines)


def format_knowledge_context(
    results: Sequence[RetrievedWisdom],
    *,
    posture: CommunicationPosture | None = None,
) -> str:
    """Format retrieved wisdom entries into grounded, humble internal guidance.

    When `results` is empty and `posture` has active rhythm constraints, falls
    back to `format_communication_guidance(posture)` so question-streak and
    anti-metaphor guidance never depend on successful wisdom retrieval.
    """
    if not results:
        return format_communication_guidance(posture) if posture is not None else ""

    distinct_types = {item.entry.content_type for item in results}
    distinct_domains = {item.entry.domain for item in results}

    blocks: list[str] = [
        "Optional internal wisdom perspectives (do NOT expose IDs, metadata, or routinely say phrases like 'According to the Bhagavad Gita' or 'Psychology says'):",
        "- Listen and understand the user first. Use a perspective below ONLY if it naturally fits their actual situation; otherwise ignore all of them.",
        "- Translate any helpful idea into plain, warm everyday language. Treat it as one possible angle, never an unquestionable truth, and preserve the user's freedom to disagree.",
        "- Distinguish interpretation and philosophical reflection from established facts or clinical findings.",
        "- Never invent quotations, fabricate verses, or invent a story and attribute it to scripture, history, or research.",
        "- Never preach, lecture, blame the user for not following a teaching, or treat philosophy as scientific proof or medical treatment.",
        "- Never use detachment to dismiss emotional pain, and never encourage enduring abuse, harmful relationships, coercion, or unnecessary suffering in the name of acceptance, duty, or forgiveness.",
    ]

    if posture is not None:
        blocks.append(
            "- Do NOT merely repeat or paraphrase the user's feelings in fancier words—brief grounded acknowledgement is enough; develop what they already shared."
        )
        blocks.append(
            "- Do NOT invent hidden feelings, motives, or past experiences; use tentative language for uncertain interpretations."
        )
        if posture.need == CommunicationNeed.EXPLICIT_ADVICE:
            blocks.append(
                "- Communication focus for this turn: pair any relevant insight with clear, realistic next steps tailored to the user's situation while preserving their freedom to decide."
            )
        elif posture.need == CommunicationNeed.DEEPER_PERSPECTIVE:
            blocks.append(
                "- Communication focus for this turn: offer a broader, grounded perspective clearly separating interpretation from facts; use a simple everyday analogy only if it genuinely clarifies."
            )
        elif posture.has_visible_assumption:
            blocks.append(
                "- Communication focus for this turn: respectfully test the visible assumption—distinguish facts from fears or interpretations—without dismissing feelings, lecturing, or giving unsolicited advice."
            )
        elif posture.has_internal_conflict:
            blocks.append(
                "- Communication focus for this turn: calmly name the competing pulls or responsibilities the user described without rushing to resolve them or giving unsolicited advice."
            )
        else:
            blocks.append(
                "- Communication focus for this turn: reflect together calmly without unsolicited advice; a single open question or gentle alternative view of a harsh assumption is optional—never forced or interrogating."
            )

        if posture.previous_reply_used_metaphor and not posture.allow_analogy:
            blocks.append(
                "- Previous reply already used metaphor or imagery—skip metaphors and analogies in this turn and use plain, direct language."
            )
        elif not posture.allow_analogy:
            blocks.append(
                "- Skip metaphors and analogies in this turn; plain, clear language serves the user better right now."
            )

        if posture.recent_question_streak >= 2 and not posture.allow_reflective_question:
            blocks.append("- Do NOT ask follow-up questions in this turn.")
        elif posture.previous_reply_ended_with_question and posture.avoid_question_this_turn:
            blocks.append(
                "- Previous reply already ended with a question—do NOT end this response with a question; vary the rhythm by ending on a calm observation or reflection instead of repeating `empathy -> explanation -> question`."
            )
        elif not posture.allow_reflective_question:
            blocks.append("- Do NOT ask follow-up questions in this turn.")

    if len(results) > 1 and (len(distinct_domains) > 1 or len(distinct_types) > 1):
        blocks.append(
            "- Multiple distinct perspectives are included below. They come from different traditions or disciplines and do NOT hold identical beliefs—draw on at most one softly, or offer them neutrally as options without declaring one objectively right."
        )

    blocks.append("")

    for item in results:
        entry = item.entry
        type_label = _CONTENT_TYPE_LABELS[entry.content_type]
        ref_suffix = f" ({entry.reference})" if entry.reference else ""
        blocks.extend(
            [
                f"Perspective [{type_label}] — {entry.topic}: {entry.subtopic}",
                f"  Source context: {entry.original_source}{ref_suffix} — {entry.reliability.value}",
                f"  Core idea: {entry.teaching}",
                f"  Simple view: {entry.simple_explanation}",
                f"  Caveat / alternative view: {entry.limitations_or_alternatives}",
                "",
            ]
        )

    return "\n".join(blocks).rstrip()
