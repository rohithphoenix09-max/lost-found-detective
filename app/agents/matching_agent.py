"""Matching Agent: coordinates and times the four real comparison agents."""
from time import perf_counter
from . import description_analysis_agent, image_analysis_agent, location_analysis_agent, time_analysis_agent


def _execute(agent: str, task: str, operation, event_callback):
    started = perf_counter()
    try:
        result = operation()
        score = result.get("score")
        summary = f"Similarity/relevance {score:.3f}" if isinstance(score, (int, float)) else str(result.get("method", "Completed"))
        if agent == "Time Analysis Agent":
            summary += f"; {result['days_apart']} day(s) apart"
        if agent == "Location Analysis Agent" and result.get("shared_terms"):
            summary += "; shared coarse-area terms: " + ", ".join(result["shared_terms"][:5])
        if event_callback:
            event_callback(agent, task, "completed", (perf_counter() - started) * 1000, summary, None)
        return result
    except Exception as exc:
        if event_callback:
            event_callback(agent, task, "error", (perf_counter() - started) * 1000, "Analysis failed", type(exc).__name__)
        raise


def analyze_pair(lost: dict, found: dict, event_callback=None) -> dict:
    started = perf_counter()
    try:
        image = _execute("Image Analysis Agent", "Encode both photos with pretrained CLIP and compare image embeddings",
                         lambda: image_analysis_agent.analyze(lost["image_path"], found["image_path"]), event_callback)
        description = _execute("Description Analysis Agent", "Encode both private descriptions with Sentence Transformers",
                               lambda: description_analysis_agent.analyze(lost["description"], found["description"]), event_callback)
        time = _execute("Time Analysis Agent", "Compare the reported item dates with the 30-day relevance window",
                        lambda: time_analysis_agent.analyze(lost["item_date"], found["item_date"]), event_callback)
        location = _execute("Location Analysis Agent", "Compare only the user-provided coarse area labels",
                            lambda: location_analysis_agent.analyze(lost["location"], found["location"]), event_callback)
        total = .40 * image["score"] + .35 * description["score"] + .15 * time["score"] + .10 * location["score"]
        result = {
            "score": round(total, 4),
            "signals": {"image": round(image["score"], 4), "description": round(description["score"], 4),
                        "time": round(time["score"], 4), "location": round(location["score"], 4)},
            "details": {"days_apart": time["days_apart"], "shared_location_terms": location.get("shared_terms", [])},
            "models": {"image": image["model"], "description": description["model"],
                       "time": time["method"], "location": location["method"]},
        }
        if event_callback:
            event_callback("Matching Agent", "Combine the four measured signals using configured weights (40/35/15/10)",
                           "completed", (perf_counter() - started) * 1000,
                           f"Combined score {result['score']:.3f}; image {image['score']:.3f}, text {description['score']:.3f}, time {time['score']:.3f}, area {location['score']:.3f}", None)
        return result
    except Exception as exc:
        if event_callback:
            event_callback("Matching Agent", "Combine measured image, text, time, and area signals", "error",
                           (perf_counter() - started) * 1000, "Combined analysis did not complete", type(exc).__name__)
        raise


def agents_status() -> dict:
    return {"image": image_analysis_agent.status(), "description": description_analysis_agent.status(),
            "time": time_analysis_agent.status(), "location": location_analysis_agent.status(),
            "matching": "ready", "verification": "ready", "notification": "ready"}
