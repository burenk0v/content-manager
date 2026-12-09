"""Build targeted revision instructions after an AI Judge rejection."""


def build_regeneration_prompt(base_prompt, previous_draft, feedback):
    """Ask the model to repair blockers without rewriting correct material."""
    prompt = str(base_prompt or "").rstrip()
    previous_draft = str(previous_draft or "").strip()
    feedback = str(feedback or "").strip()
    if not previous_draft or not feedback:
        return prompt

    return (
        prompt
        + "\n\nREVISION MODE: Treat the previous draft as the working version. "
        "Make a targeted correction, not a fresh rewrite. Preserve its correct facts, "
        "useful explanations, examples, tone, and structure wherever they remain valid. "
        "Change only what is necessary to resolve the blocking Judge feedback. "
        "Do not add new claims, sections, caveats, or stylistic embellishments unless "
        "they are required to fix a specific blocker. If a feedback request conflicts "
        "with the original System Message or supplied source material, follow the "
        "System Message and source material.\n\n"
        "PREVIOUS DRAFT (preserve correct material):\n"
        + previous_draft
        + "\n\nLATEST UNRESOLVED JUDGE FEEDBACK (fix these blockers only):\n"
        + feedback
    )
