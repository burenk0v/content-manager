"""Strict parsing and validation for AI Judge JSON responses."""

import json


def parse_judge_response(raw):
    """Parse exactly one Judge JSON object and validate its required schema."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("Judge returned an empty response.")

    # Accept plain JSON or a single Markdown code fence.
    fence = chr(96) * 3
    if value.startswith(fence):
        first_newline = value.find("\n")
        if first_newline < 0:
            raise ValueError("Judge returned an invalid Markdown JSON fence.")
        value = value[first_newline + 1:]
        if value.rstrip().endswith(fence):
            value = value.rstrip()[:-3].rstrip()

    start = value.find("{")
    if start < 0:
        raise ValueError("Judge returned invalid JSON: object not found.")
    try:
        result, end = json.JSONDecoder().raw_decode(value, start)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Judge returned invalid JSON at character {error.pos} ({error.msg})."
        ) from error

    if not isinstance(result, dict):
        raise ValueError("Judge response must be a JSON object.")
    if value[end:].strip():
        raise ValueError("Judge returned extra content after the JSON object.")

    verdict = result.get("verdict")
    if verdict not in {"PASS", "REJECT"}:
        raise ValueError("Judge returned an unknown verdict.")

    score = result.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0 <= score <= 100:
        raise ValueError("Judge returned an invalid score.")

    issues = result.get("issues", [])
    if not isinstance(issues, list) or any(not isinstance(item, dict) for item in issues):
        raise ValueError("Judge returned an invalid issues list.")

    feedback = result.get("feedback", "")
    if not isinstance(feedback, str):
        feedback = str(feedback)
    feedback = feedback.strip()
    if verdict == "REJECT" and not feedback:
        feedback = "\n".join(
            str(item.get("suggestion") or item.get("description") or "")
            for item in issues
        ).strip()
    if verdict == "REJECT" and not feedback:
        raise ValueError("Judge rejected the content without actionable feedback.")

    result["feedback"] = feedback
    return result
