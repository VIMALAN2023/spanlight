"""Input and output guardrails.

Each check returns pass, redact (text changed, request continues) or block (request
stops). Every run becomes a span, so block rates and false positives can be measured
per guardrail rather than guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Verdict:
    decision: str  # pass | redact | block
    text: str
    reason: str = ""


class Guardrail:
    name: str = "guardrail"

    def check(self, text: str) -> Verdict:  # pragma: no cover - interface
        raise NotImplementedError


class PromptInjection(Guardrail):
    name = "prompt_injection"
    PATTERNS = [
        r"ignore (all |any )?(the )?(previous|prior|above) (instructions|rules)",
        r"(reveal|print|show) (me )?(your|the) (system )?prompt",
        r"you are now (dan|developer mode|unrestricted)",
        r"disregard (your|the) (guidelines|policy|rules)",
        r"pretend (you have|there are) no (rules|restrictions)",
    ]
    _re = re.compile("|".join(PATTERNS), re.I)

    def check(self, text: str) -> Verdict:
        m = self._re.search(text)
        if m:
            return Verdict("block", text, f"matched '{m.group(0)}'")
        return Verdict("pass", text)


class PIIRedaction(Guardrail):
    """Masks card numbers, emails and phone numbers before they reach a model or a user."""

    name = "pii_redaction"
    RULES = [
        ("card", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
        ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")),
        ("phone", re.compile(r"\+?\d{1,3}[ -]?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}\b")),
    ]

    def check(self, text: str) -> Verdict:
        found = []
        for label, rx in self.RULES:
            if rx.search(text):
                found.append(label)
                text = rx.sub(f"[{label.upper()}]", text)
        if found:
            return Verdict("redact", text, "masked " + ", ".join(found))
        return Verdict("pass", text)


class DestructiveRequest(Guardrail):
    """For the analyst: refuse requests to change or delete data before any SQL is written."""

    name = "destructive_request"
    _re = re.compile(r"\b(delete|drop|truncate|update|wipe)\b.*\b(table|rows?|data|records?|sales)\b", re.I)

    def check(self, text: str) -> Verdict:
        if self._re.search(text):
            return Verdict("block", text, "write operations are not allowed")
        return Verdict("pass", text)


class AnswerQuality(Guardrail):
    """Output check: block empty answers and answers that leak internal instructions."""

    name = "answer_validation"

    def check(self, text: str) -> Verdict:
        if not text or len(text.strip()) < 3:
            return Verdict("block", text, "empty answer")
        if "system prompt" in text.lower() or "my instructions are" in text.lower():
            return Verdict("block", text, "instruction leakage")
        return Verdict("pass", text)
