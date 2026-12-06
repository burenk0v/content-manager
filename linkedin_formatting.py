"""Markdown rendering helpers for LinkedIn publishing."""
import re

_STYLE_BASES = {
    "bold": (0x1D5D4, 0x1D5EE),
    "italic": (0x1D608, 0x1D622),
    "bold_italic": (0x1D63C, 0x1D656),
}


def _styled(text, style):
    upper, lower = _STYLE_BASES[style]
    result = []
    for char in text:
        code = ord(char)
        if 65 <= code <= 90:
            result.append(chr(upper + code - 65))
        elif 97 <= code <= 122:
            result.append(chr(lower + code - 97))
        elif style in {"bold", "bold_italic"} and 48 <= code <= 57:
            result.append(chr(0x1D7EC + code - 48))
        else:
            result.append(char)
    return "".join(result)


def linkedin_plain_text(markdown):
    """Render Markdown emphasis as Unicode styling and retain readable structure."""
    value = markdown.replace("\r\n", "\n").replace("\r", "\n")
    protected = []

    def hold(content):
        token = f"\x00PROTECTED{len(protected)}\x00"
        protected.append(content)
        return token

    fence = chr(96) * 3
    value = re.sub(
        r"(?ms)^[ \t]{0,3}" + re.escape(fence) + r"[^\n]*\n(.*?)^[ \t]{0,3}" + re.escape(fence) + r"[ \t]*$",
        lambda match: hold(match.group(1)),
        value,
    )
    tick = re.escape(chr(96))
    value = re.sub(tick + r"([^" + tick + r"]+)" + tick, lambda match: hold(match.group(1)), value)
    value = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", value)
    value = re.sub(
        r"(?m)^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$",
        lambda match: "**" + match.group(1).strip() + "**",
        value,
    )
    value = re.sub(r"(?m)^[ \t]*[-*+][ \t]+", "• ", value)
    value = re.sub(r"(?m)^[ \t]*>[ \t]?", "", value)
    value = re.sub(r"(?m)^[ \t]*[-*_]{3,}[ \t]*$", "", value)
    value = re.sub(
        r"\*\*\*(.+?)\*\*\*|___(.+?)___",
        lambda match: _styled(match.group(1) or match.group(2), "bold_italic"),
        value,
    )
    value = re.sub(
        r"\*\*(.+?)\*\*|__(.+?)__",
        lambda match: _styled(match.group(1) or match.group(2), "bold"),
        value,
    )
    value = re.sub(
        r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)|(?<!_)_(?!\s)(.+?)(?<!\s)_(?!_)",
        lambda match: _styled(match.group(1) or match.group(2), "italic"),
        value,
    )
    value = re.sub(r"~~(.+?)~~", r"\1", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    for index, content in enumerate(protected):
        value = value.replace(f"\x00PROTECTED{index}\x00", content)
    return value.strip()
