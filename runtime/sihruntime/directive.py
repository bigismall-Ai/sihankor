"""State-conditioned directives (batch 80) -- mirror v2: instructions that speak from state.

Contract -- ZERO CONTENT STRINGS
--------------------------------
This module holds no directive wording, no threshold values, no tool names and
no Chinese characters at all. Every value that carries meaning comes from the
law book at runtime: ``core/law/liveness-policy.toml`` section
``[mirror_directive]`` (thresholds + texts), read through
``liveness.mirror_directive()``. The only literals here are structural
identifiers (condition ids, payload keys) and they are ASCII.

Why: the wording of an instruction is policy, not code. Changing policy must
not require touching the evaluator, and the evaluator must not be able to
silently drift away from the policy it claims to implement. The exam pins
this: the AST string constants of this file must not intersect the law-book
section, and the file must contain no CJK character.

Shape
-----
Pure function: ``(state, policy) -> [candidates]``. No ledger access, no
model calls, no clock, no randomness. The engine owns the ledger (it decides
whether a candidate was already delivered) and the clock (it owns the budget
facts).

Conditions (ids are the law-book keys; the wording is law-book text):

  explore_overdue    explore phase AND zero landed edits AND turn >= deadline
  construct_stalled  construct phase AND |F| unchanged for N observations AND
                     repeat evidence present
  budget_high_water  budget above the declared high-water mark (wall clock
                     and/or tokens/calls ratio)

Each candidate carries a window anchor. The anchor is the phase plus the
current failure-set fingerprint: a changed failure set or a changed phase
means a changed situation, which resets the delivery quota for that anchor
(same mechanism as the batch-61 probation notice).

Batch 82 (instruction persistence) adds two fillers and two payload keys,
nothing else: ``counter_line`` renders the law-book counter template with the
first delivery turn and the non-compliance count, ``starve_line`` renders the
law-book cold-face summary template. Both take the wording as an argument, so
this module still holds no content strings of its own. The payload keys
(``COLD_REF_KEY`` / ``COLD_LINE_KEY``) name the shape of a cold-face pointer --
the result body that the assembly plane cut out of the hot face, leaving a
retrievable reference plus the one-line summary behind.
"""
from __future__ import annotations

#: Condition ids (structural identifiers only -- wording lives in the law book).
EXPLORE_OVERDUE = "explore_overdue"
CONSTRUCT_STALLED = "construct_stalled"
BUDGET_HIGH_WATER = "budget_high_water"

#: Condition id closed set, in delivery order (deterministic output).
CONDITION_IDS = (EXPLORE_OVERDUE, CONSTRUCT_STALLED, BUDGET_HIGH_WATER)

#: Phase values (mirror phase closed set; declared by the law book).
PHASE_EXPLORE = "explore"
PHASE_CONSTRUCT = "construct"

#: Ledger payload key for delivery records. Attaches to an existing event
#: type; no new event type is introduced.
DIRECTIVE_MARK = "mirror_directive"

#: Law-book template placeholders (structural identifiers only -- the wording
#: itself lives in the law book).
COUNTER_FIRST = "{first_turn}"
COUNTER_N = "{n}"
STARVE_TOOL = "{tool}"
STARVE_ARGS = "{args}"
STARVE_REF = "{ref}"

#: Cold-face pointer shape (batch 82). The assembly plane cuts the result body
#: out of the hot face and leaves this pointer behind: the retrievable
#: reference plus the one-line summary (whose wording is law-book text). These
#: are structural payload keys -- ASCII, no content.
COLD_REF_KEY = "cold_ref"
COLD_LINE_KEY = "cold_line"

#: Batch 86: the cold-face pointer **entry** shape. The b82 pointer carried only
#: the ref and the one-line summary; the entry itself therefore carried no
#: identity beyond the *result* hash, so repeated identical calls collapsed into
#: one card (deduped away as ``duplicate-identical``) and the squeezed ones
#: vanished from the model's view entirely -- the model could no longer see
#: which calls it had made. Batch 86 makes the entry self-describing:
#: tool name + real arguments + cold-face pointer + the call's ordinal. The
#: ordinal is what makes the entry identity **per call** rather than per
#: content, so every call keeps its own admitted entry.
#:
#: These are structural payload keys -- ASCII, no content. The wording of the
#: one-line summary stays in the law book (``starve_template``).
COLD_TOOL_KEY = "cold_tool"
COLD_ARGS_KEY = "cold_args"
COLD_CALL_KEY = "cold_call"


def counter_line(template: str, first_turn: int, turn: int) -> str:
    """Non-compliance counter line (batch 82).

    The wording is the law book's template; this function only supplies the
    two numbers. The counter counts the rounds during which the directive has
    been present without compliance: ``turn - first_turn + 1`` (the first
    delivery round counts as round one).
    """
    first = int(first_turn)
    n = max(0, int(turn) - first + 1)
    out = str(template or "")
    out = out.replace(COUNTER_FIRST, str(first))
    out = out.replace(COUNTER_N, str(n))
    return out


def starve_line(template: str, tool: str, args: str, ref: str) -> str:
    """One-line summary of a result moved to the cold face (batch 82).

    The wording is the law book's template; this function only fills the
    slots (tool name, argument digest, retrievable reference).
    """
    out = str(template or "")
    out = out.replace(STARVE_TOOL, str(tool or ""))
    out = out.replace(STARVE_ARGS, str(args or ""))
    out = out.replace(STARVE_REF, str(ref or ""))
    return out


def window_anchor(state: dict) -> str:
    """Window anchor: phase + failure-set fingerprint.

    A changed failure set or a changed phase means a changed situation, so the
    quota for the previous anchor does not apply to the new one.
    """
    state = state or {}
    phase = str(state.get("phase") or "")
    digest = str(state.get("f_digest") or "")
    return f"{phase}|{digest}"


def _ratio(value) -> tuple[int, int]:
    """Fraction -> (num, den). Integer arithmetic only, never floats.

    Accepts either the validated (num, den) pair produced by the law-book
    reader or a raw fraction string.
    """
    if isinstance(value, (tuple, list)) and len(value) == 2:
        num, den = int(value[0]), int(value[1])
        if num <= 0 or den <= 0:
            raise ValueError(f"ratio must be positive: {value!r}")
        return num, den
    text = str(value or "").strip()
    num_s, sep, den_s = text.partition("/")
    if not sep or not num_s.strip().isdigit() or not den_s.strip().isdigit():
        raise ValueError(f"ratio must be a fraction string: {value!r}")
    num, den = int(num_s), int(den_s)
    if num <= 0 or den <= 0:
        raise ValueError(f"ratio must be positive: {value!r}")
    return num, den


def _explore_overdue(state: dict, policy: dict) -> bool:
    """Explore phase, nothing landed yet, and the turn deadline has passed."""
    deadline = int(policy.get("explore_deadline_turn") or 0)
    if deadline <= 0:
        return False
    if str(state.get("phase") or "") != PHASE_EXPLORE:
        return False
    if int(state.get("landed_edits") or 0) != 0:
        return False
    return int(state.get("turn") or 0) + 1 >= deadline


def _construct_stalled(state: dict, policy: dict) -> bool:
    """Construct phase, failure set frozen for N observations, repeats seen."""
    window = int(policy.get("construct_stall_window") or 0)
    if window <= 0:
        return False
    if str(state.get("phase") or "") != PHASE_CONSTRUCT:
        return False
    if int(state.get("f_streak") or 0) < window:
        return False
    return bool(state.get("repeats"))


def _budget_high_water(state: dict, policy: dict) -> bool:
    """Budget above the declared high-water mark.

    Wall-clock arm: elapsed seconds at or above the declared mark.
    Token/call arms: consumed amount at or above the declared ratio of the
    cap. A cap of zero means the cap is not set, so that arm is off (budget
    book zero semantics) -- an unset cap is never read as "fully consumed".
    """
    num, den = _ratio(policy.get("budget_high_water_ratio"))
    wall_cap = int(policy.get("wall_high_water_s") or 0)
    wall = state.get("wall_s")
    if wall_cap > 0 and wall is not None and float(wall) >= float(wall_cap):
        return True
    for used_key, cap_key in (("tokens", "tokens_cap"), ("calls", "calls_cap")):
        cap = int(state.get(cap_key) or 0)
        if cap <= 0:
            continue
        used = int(state.get(used_key) or 0)
        if used * den >= num * cap:
            return True
    return False


#: Condition evaluators, keyed by condition id.
CONDITIONS = {
    EXPLORE_OVERDUE: _explore_overdue,
    CONSTRUCT_STALLED: _construct_stalled,
    BUDGET_HIGH_WATER: _budget_high_water,
}


def evaluate(state: dict, policy: dict) -> list[dict]:
    """``(state, policy)`` -> the directive candidates that currently hold.

    Each candidate is ``{"id", "text", "anchor"}``. The text is copied
    verbatim from the law book -- this module never rewrites, prefixes or
    interpolates it.
    """
    state = state or {}
    policy = policy or {}
    texts = policy.get("texts") or {}
    if not isinstance(texts, dict):
        return []
    anchor = window_anchor(state)
    out: list[dict] = []
    for did in CONDITION_IDS:
        condition = CONDITIONS.get(did)
        if condition is None:
            continue
        if not condition(state, policy):
            continue
        text = str(texts.get(did) or "").strip()
        if not text:
            continue
        out.append({"id": did, "text": text, "anchor": anchor})
    return out
