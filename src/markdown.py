"""A small, non-HTML formatting subset for local AI responses."""

import re
from collections.abc import Iterator

_BLOCK = re.compile(r"^([ \t]*)(#{1,3}|[-*+])[ \t]+")
_INLINE = re.compile(
    r"(?<!\w)__(?!\s)(.+?)(?<!\s)__(?!\w)|"
    r"\*\*(?!\s)(.+?)(?<!\s)\*\*|"
    r"(?<!\*)\*(?![\s*])([^*]+?)(?<!\s)\*(?!\*)|"
    r"(?<!\w)_(?![\s_])([^_]+?)(?<!\s)_(?!\w)"
)


def spans(text: str) -> Iterator[tuple[str, str]]:
    """Yield literal text and Tk tag. Unpaired delimiters stay readable until closed."""
    for line in text.splitlines(keepends=True):
        tag = ""
        block = _BLOCK.match(line)
        if block:
            indent, marker = block.groups()
            line = line[block.end():]
            if marker.startswith("#"):
                tag = "h" + str(len(marker))
            else:
                yield indent + "• ", "bullet"
        pos = 0
        for match in _INLINE.finditer(line):
            if match.start() > pos:
                yield line[pos:match.start()], tag
            yield match[match.lastindex], tag or ("bold" if match.lastindex <= 2 else "italic")
            pos = match.end()
        if pos < len(line):
            yield line[pos:], tag


def plain_text(text: str) -> str:
    return "".join(value for value, _ in spans(text))
