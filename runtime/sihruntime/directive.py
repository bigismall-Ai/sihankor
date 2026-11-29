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
