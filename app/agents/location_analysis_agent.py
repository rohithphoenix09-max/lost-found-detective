"""Location Analysis Agent for user-supplied coarse area names (no geocoding)."""
import re


def analyze(area_a: str, area_b: str) -> dict:
    norm_a = re.sub(r"[^a-z0-9 ]", " ", area_a.casefold()).strip()
    norm_b = re.sub(r"[^a-z0-9 ]", " ", area_b.casefold()).strip()
    a = set(norm_a.split())
    b = set(norm_b.split())
    shared_terms = sorted(a & b)
    score = len(shared_terms) / len(a | b) if a | b else 0.0
    if norm_a and norm_a == norm_b:
        score = 1.0
    return {"score": score, "shared_terms": shared_terms, "method": "normalized area-name overlap"}


def status() -> str:
    return "ready"
