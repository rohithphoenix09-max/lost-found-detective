"""Time Analysis Agent: favor reports made close together in time."""
from datetime import date


def analyze(date_a: str, date_b: str) -> dict:
    days = abs((date.fromisoformat(date_a) - date.fromisoformat(date_b)).days)
    # A simple, explainable 30-day window. Beyond it, this signal is zero.
    score = max(0.0, 1.0 - days / 30.0)
    return {"score": score, "days_apart": days, "method": "linear 30-day window"}


def status() -> str:
    return "ready"
