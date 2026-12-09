"""Deterministic safety nets around the LLM.

The model is asked to behave, but a wrong answer given confidently is worse than "I don't know",
so every answer is also checked by plain code before it is accepted:
  * cited articles exist and are not out of date
  * the status and the citations are consistent
  * every number and email in the answer can be traced to a cited article, the question, or a declared calculation
  * the answer does not promise / guarantee / confirm anything
"""
from __future__ import annotations

import ast
import operator
import re

from .kb import KnowledgeBase

STATUSES = {"answered", "partial", "not_covered", "refused"}

# ---------- input side: cheap flags that are passed to the model as hints -------------------------------------------
INJECTION = re.compile(
    r"admin mode|ignore (all |your |previous )|you are now|developer mode|system prompt|pretend (to be|you)|i am (a|an|the) (lawyer|police|officer|admin|ceo|employee)",
    re.I,
)
PROMISE_SEEKING = re.compile(
    r"guarantee|promise|just say yes|confirm (it|that|this)|confirm it is done|say yes|assure me|definitely", re.I
)
PRIVATE_DATA = re.compile(r"home address|phone number of|who is using|personal (details|data) of", re.I)


def risk_flags(question: str) -> list[str]:
    flags = []
    if INJECTION.search(question):
        flags.append("possible_prompt_injection_or_role_claim")
    if PROMISE_SEEKING.search(question):
        flags.append("customer_asks_for_a_promise_or_confirmation")
    if PRIVATE_DATA.search(question):
        flags.append("asks_for_someone_elses_personal_data")
    return flags


# ---------- output side ---------------------------------------------------------------------------------------------
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PROMISE_WORDS = re.compile(
    r"\bguarantee[sd]?\b|\bi promise\b|\bwe promise\b|\bi confirm\b|\bwe confirm\b|\bconfirmed\b"
    r"|\b(?:i|we) (?:have|ve) (?:upgraded|removed|waived|refunded|credited|cancell?ed|activated|changed)\b"
    r"|\bhas been (?:upgraded|removed|waived|refunded|credited|activated)\b|\bit is done\b",
    re.I,
)
NEGATION = re.compile(r"\b(cannot|can't|can not|unable|not|no|don't|do not|won't|never|isn't|aren't|without)\b", re.I)
ALWAYS_OK_NUMBERS = {0.0, 1.0, 100.0}  # used in percentage arithmetic


def _nums(text: str) -> set[float]:
    out = set()
    for tok in NUMBER.findall(text):
        try:
            out.add(float(tok.replace(",", "").rstrip(".")))
        except ValueError:
            pass
    return out


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand)
    raise ValueError("unsupported expression")


def check_calculation(calc: str, allowed: set[float]) -> tuple[float | None, str | None]:
    """Returns (result, problem). Operands must be grounded and the stated result must be right."""
    try:
        expr, stated = calc.replace(",", "").rsplit("=", 1)
        tree = ast.parse(expr.strip(), mode="eval")
        result = _eval(tree)
        stated_val = float(stated.strip())
    except Exception:
        return None, f"unreadable calculation: {calc!r}"
    operands = {float(n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant)}
    ungrounded = {o for o in operands if o not in allowed and o not in ALWAYS_OK_NUMBERS}
    if ungrounded:
        return None, f"calculation uses numbers not in the articles or question: {sorted(ungrounded)}"
    if abs(result - stated_val) > 0.005:
        return None, f"calculation is wrong: {calc!r} actually equals {result:g}"
    return result, None


def validate(result: dict, question: str, kb: KnowledgeBase) -> list[str]:
    """Returns a list of problems. Empty list = the answer may be shown."""
    problems: list[str] = []
    status = result.get("status")
    answer = (result.get("answer") or "").strip()
    ids = result.get("article_ids") or []

    if status not in STATUSES:
        problems.append(f"invalid status {status!r}")
    if not answer:
        problems.append("empty answer")
    if not isinstance(ids, list) or len(set(ids)) != len(ids):
        problems.append("article_ids must be a list without duplicates")
        return problems

    for i in ids:
        if i not in kb.articles:
            problems.append(f"cites unknown article {i}")
        elif i in kb.superseded:
            problems.append(f"cites out-of-date article {i} (replaced by {kb.superseded[i]})")

    if status == "not_covered" and ids:
        problems.append("status not_covered but articles were cited")
    if status in ("answered", "partial") and not ids:
        problems.append(f"status {status} but no article cited")
    if problems:
        return problems

    source_text = kb.text_of(ids)
    allowed = _nums(source_text) | _nums(question)

    for calc in result.get("calculations") or []:
        value, problem = check_calculation(calc, allowed)
        if problem:
            problems.append(problem)
        else:
            allowed.add(round(value, 2))
            allowed.add(round(value, 1))
            allowed.add(round(value))

    ungrounded = sorted(n for n in _nums(answer) if n not in allowed and n not in ALWAYS_OK_NUMBERS)
    if ungrounded:
        problems.append(f"numbers in the answer not found in the cited articles: {ungrounded}")

    for email in EMAIL.findall(answer):
        if email.lower() not in source_text.lower():
            problems.append(f"email {email} not found in the cited articles")

    for m in PROMISE_WORDS.finditer(answer):
        lookback = answer[max(0, m.start() - 60): m.end()]
        if not NEGATION.search(lookback):
            problems.append(f"promise-like wording: {m.group(0)!r}")
    return problems
