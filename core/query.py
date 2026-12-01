"""Deterministic query intent and conservative fallback expansion.

No network access or remote model is used here. The original query is always
tried first; at most one fallback is generated for a sparse first pass.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class QueryPlan:
    original: str
    intent: str
    primary: str
    fallbacks: tuple = ()


def _normalise(value):
    value = re.sub(r"\s+", " ", (value or "").strip())
    return value.rstrip("?!. ").strip()


def detect_intent(query):
    q = _normalise(query).lower()
    if re.search(r"\b(vs\.?|versus|compare|comparison|difference between)\b", q):
        return "compare"
    if re.search(r"\b(error|exception|traceback|not working|doesn't work|does not work|failed|failure|crash|bug|fix|troubleshoot)\b", q):
        return "troubleshooting"
    if re.match(r"^(who|when|where|how many|how much|how old|what year|what time)\b", q) or re.search(r"\b(population|capital of|date of birth)\b", q):
        return "factual"
    if re.match(r"^(what is|what are|who is|who was|define|definition of|meaning of|explain)\b", q):
        return "definition"
    if re.match(r"^(how to|how do i|how can i|steps to|guide to)\b", q) or re.match(r"^(install|configure|set up|setup|create|build|use)\b", q):
        return "howto"
    if re.search(r"\b(code|coding|programming|script|function|syntax|api|command|terminal|python|javascript|powershell|java|c\+\+|c#)\b", q):
        return "code"
    return "general"


def _subject(query, intent):
    q = _normalise(query)
    patterns = (
        r"^(?:please\s+)?(?:can you|could you|would you)\s+",
        r"^(?:please\s+)?(?:tell me|show me|find me|search for)\s+",
        r"^(?:how do i|how can i|how to|steps to|guide to)\s+",
        r"^(?:what is|what are|who is|who was|define|definition of|meaning of|explain)\s+",
        r"^(?:why is|why does|why do|when did|when was|where is|where are)\s+",
    )
    for pattern in patterns:
        q = re.sub(pattern, "", q, flags=re.I).strip()
    if intent == "compare":
        match = re.match(r"^difference between (.+?) and (.+)$", q, re.I)
        if match:
            q = match.group(1).strip() + " vs " + match.group(2).strip()
    return q


def _can_expand(query):
    # Do not rewrite exact-phrase or advanced search syntax.
    if '"' in query or "'" in query:
        return False
    if re.search(r"\bOR\b|\bAND\b|\bNOT\b|(?:site|filetype|intitle|inurl|before|after):", query, re.I):
        return False
    if re.search(r"https?://|\bwww\.", query, re.I):
        return False
    return len(query) >= 8


def build_query_plan(query):
    original = _normalise(query)
    intent = detect_intent(original)
    fallback = None
    if _can_expand(original):
        subject = _subject(original, intent)
        if subject and subject.lower() != original.lower():
            if intent == "howto":
                fallback = subject + " tutorial"
            elif intent == "code":
                fallback = subject + " documentation examples"
            elif intent == "troubleshooting":
                fallback = subject + " fix solution"
            elif intent == "definition":
                fallback = subject + " definition"
            elif intent == "compare":
                fallback = subject + " comparison"
            elif intent == "factual":
                fallback = subject
        elif subject and intent in ("howto", "code", "troubleshooting", "definition", "compare"):
            suffix = {
                "howto": "guide",
                "code": "documentation examples",
                "troubleshooting": "fix solution",
                "definition": "definition",
                "compare": "comparison",
            }[intent]
            candidate = subject + " " + suffix
            if candidate.lower() != original.lower():
                fallback = candidate
    fallbacks = ()
    if fallback:
        fallback = re.sub(r"\s+", " ", fallback).strip()
        if fallback.lower() != original.lower():
            fallbacks = (fallback[:220],)
    return QueryPlan(original=original, intent=intent, primary=original, fallbacks=fallbacks)
