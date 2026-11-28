"""Put a speech-act classifier in front of the existing rule gate.

The model is loaded lazily. Importing this module does not download weights.
The mapping from speech act to gate type is intentionally explicit so the
report can describe and audit it.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "webapp"))
import gate  # noqa: E402

LABELS = [
    "stable_fact",
    "preference",
    "event",
    "correction",
    "question_request",
    "hypothetical",
    "fiction_quote",
    "chitchat",
]

# speech act -> (gate ctype, gate type_score, audit label)
TYPE_MAP = {
    "stable_fact": ("stable", 1.0, "ml:stable_fact"),
    "preference": ("preference", 0.9, "ml:preference"),
    "event": ("event", 0.6, "ml:event"),
    "correction": ("stable", 1.0, "ml:correction"),
    "question_request": ("tentative", 0.1, "ml:question_request"),
    "hypothetical": ("tentative", 0.1, "ml:hypothetical"),
    "fiction_quote": ("tentative", 0.1, "ml:fiction_quote"),
    "chitchat": ("tentative", 0.1, "ml:chitchat"),
}
PRE_REJECT = {"question_request", "chitchat"}


class Predictor(Protocol):
    def predict(self, text: str) -> tuple[str, float]:
        ...


@dataclass
class BertSpeechActClassifier:
    model_dir: str | Path
    device: str | None = None
    max_length: int = 64

    def __post_init__(self) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self._torch = torch
        self.device = self.device or ("mps" if torch.backends.mps.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(self.model_dir))
        self.model.to(self.device)
        self.model.eval()

    def predict(self, text: str) -> tuple[str, float]:
        torch = self._torch
        inputs = self.tokenizer(
            text,
            return_tensors="pt",
            truncation=True,
            max_length=self.max_length,
            padding=False,
        )
        inputs = {k: v.to(self.device) for k, v in inputs.items()}
        with torch.no_grad():
            logits = self.model(**inputs).logits
        probs = torch.softmax(logits, dim=-1)[0]
        confidence, index = torch.max(probs, dim=-1)
        return LABELS[int(index)], float(confidence)

    def predict_batch(self, texts: list[str]) -> list[tuple[str, float]]:
        return [self.predict(text) for text in texts]


def _reject(text: str, label: str, confidence: float) -> gate.Decision:
    return gate.Decision(
        text=text,
        route="reject",
        status="rejected",
        reason=f"pre-gate classifier: {label} ({confidence:.2f})",
        ctype="tentative",
        type_score=0.1,
    )


def gate_with_predictor(
    text: str,
    memories: list[dict],
    predictor: Predictor,
    confidence_threshold: float = 0.55,
) -> tuple[list[gate.Decision], dict]:
    """Run one message through the classifier then the existing rule gate.

    Returns the decisions and an audit record. The rule gate remains the only
    component that decides write / merge / review / conflict / discard / reject.
    """
    label, confidence = predictor.predict(text)
    audit = {
        "text": text,
        "predicted_label": label,
        "confidence": confidence,
        "used_rule_fallback": confidence < confidence_threshold,
        "pre_rejected": False,
    }
    if confidence < confidence_threshold:
        return gate.gate(text, memories), audit

    if label in PRE_REJECT:
        audit["pre_rejected"] = True
        return [_reject(text, label, confidence)], audit

    ctype, score, audit_label = TYPE_MAP[label]
    original = gate.classify_type
    gate.classify_type = lambda _text: (ctype, score, audit_label)
    try:
        decisions = gate.gate(text, memories)
    finally:
        gate.classify_type = original
    return decisions, audit
