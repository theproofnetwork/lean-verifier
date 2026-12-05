"""A bounded source preview for traders, extracted from the pinned Lean module."""
import re

MAX_TEXT = 10_000
MODIFIERS = r"(?:(?:private|protected|noncomputable|nonrec|unsafe|partial)\s+)*"
DECLARATION = re.compile(
    r"^\s*(?:@\[[^\]]*\]\s*)*" + MODIFIERS
    + r"(?:theorem|lemma|def|abbrev|axiom|opaque|instance)\s+([^\s:({\[]+)"
)
TOKEN = re.compile(r'/-|-/|--|"(?:[^"\\]|\\.)*"')


def declarations(lines):
    """Recognize declaration lines outside comments without evaluating Lean."""
    depth = 0
    for index, line in enumerate(lines):
        match = DECLARATION.match(line) if not depth else None
        if match:
            yield index, match[1]
        for token in TOKEN.finditer(line):
            word = token[0]
            if word == "/-":
                depth += 1
            elif word == "-/" and depth:
                depth -= 1
            elif word == "--" and not depth:
                break


def preview(source, theorem, path):
    """Return a declaration excerpt, or the start of the module if the name is ambiguous."""
    if not source or not source.strip():
        return {}
    lines = source.replace("\x00", "\ufffd").splitlines()
    parts = theorem.split(".")
    suffixes = {".".join(parts[i:]) for i in range(len(parts))}
    candidates = [(i, name) for i, name in declarations(lines) if name in suffixes]
    exact = [i for i, name in candidates if name == theorem]
    matches = exact or [i for i, _ in candidates]
    if len(matches) == 1:
        start = end = matches[0]
        for i in range(start - 1, -1, -1):
            line = lines[i].strip()
            if not line:
                break
            if line.startswith("/--") or line.startswith("@["):
                start = i
            if line.startswith("/--"):
                break
        while end + 1 < len(lines) and lines[end + 1].strip():
            end += 1
    else:
        start, end = 0, len(lines) - 1
    text = "\n".join(lines[start:end + 1])[:MAX_TEXT]
    return {"text": text, "location": {
        "path": path, "startLine": start + 1, "endLine": start + text.count("\n") + 1,
    }}
