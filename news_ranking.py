"""Strict, tolerant parsing for AI-generated news candidate rankings."""
import json
import re


def is_obvious_reference_page(item):
    """Reject generic blog and version-reference pages, not specific articles."""
    title = " ".join(str(item.get("title") or "").split()).strip()
    normalized = re.sub(r"\\s+", " ", title).casefold()
    if re.search(r"\\b(?:latest|current)\\s+version\\b.*\\bchangelog\\b|\\bchangelog\\b.*\\b(?:latest|current)\\s+version\\b", normalized):
        return True
    if re.search(r"(?:^|[|–—-])\\s*blog\\s*$", normalized):
        return True
    return False


def parse_news_ranking_response(raw, candidate_count):
    """Return unique candidate indices, accepting common JSON formatting variations."""
    if not isinstance(raw, str):
        raise ValueError("The ranking model returned a non-text response.")
    start = raw.find("{")
    if start < 0:
        raise ValueError("The ranking model did not return a JSON object.")
    try:
        result, consumed = json.JSONDecoder().raw_decode(raw[start:])
    except json.JSONDecodeError as error:
        raise ValueError(f"The ranking model returned invalid JSON: {error.msg}.") from error
    if raw[start + consumed:].strip():
        raise ValueError("The ranking model returned trailing content after JSON.")
    if not isinstance(result, dict):
        raise ValueError("The ranking model response must be a JSON object.")

    values = result.get("ranked_indices")
    if values is None:
        values = result.get("indices")
    if values is None:
        values = result.get("ranking")
    if not isinstance(values, list):
        raise ValueError("The ranking model response has no ranked_indices array.")

    parsed = []
    for value in values:
        if isinstance(value, dict):
            value = value.get("index")
        if isinstance(value, str) and re.fullmatch(r"\d+", value.strip()):
            value = int(value.strip())
        if isinstance(value, int) and not isinstance(value, bool):
            parsed.append(value)

    # Some models ignore the zero-based instruction. A one-based response is
    # unambiguous when it includes the final candidate index.
    if (
        parsed
        and 0 not in parsed
        and min(parsed) >= 1
        and max(parsed) == candidate_count
    ):
        parsed = [value - 1 for value in parsed]

    valid = []
    seen = set()
    for value in parsed:
        if 0 <= value < candidate_count and value not in seen:
            valid.append(value)
            seen.add(value)
    # An empty list is an intentional editorial decision: none of the
    # discovered stories met the channel's relevance threshold.
    if values == []:
        return []
    if not valid:
        raise ValueError(
            "The ranking model returned no valid candidate indices "
            f"for {candidate_count} candidates."
        )
    return valid


def build_empty_news_reason(
    *, collected_count, unused_count, recent_count, candidate_count,
    ranked_count, ai_ranked, ranking_error="",
):
    """Explain why a news search produced no selectable stories."""
    message = "📭 No selectable news stories found."

    if collected_count == 0:
        reason = "Tavily returned no usable stories for the configured news searches."
    elif unused_count == 0:
        reason = (
            f"All {collected_count} collected stories were already selected "
            "or published."
        )
    elif recent_count == 0:
        reason = (
            f"All {unused_count} unused stories are older than the 30-day "
            "freshness window."
        )
    elif ai_ranked and not ranking_error and candidate_count and ranked_count == 0:
        reason = (
            f"The AI editor reviewed {candidate_count} recent candidates "
            "and rejected all of them as insufficiently relevant."
        )
    elif ranking_error:
        reason = "News candidates were found, but AI relevance ranking failed."
    else:
        reason = "No recent candidates were available for selection."

    message += "\\n\\n🔎 Final reason: " + reason
    message += (
        "\\n📊 Pipeline: "
        f"{collected_count} collected · {unused_count} unused · "
        f"{recent_count} within 30 days · {candidate_count} reviewed · "
        f"{ranked_count} selected"
    )
    if ranking_error:
        message += "\\n\\n🤖 Relevance ranking unavailable: " + ranking_error[:220]
    return message
