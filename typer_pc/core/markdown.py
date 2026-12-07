"""Markdown bold/italic runs.

Port of parseMarkdownRuns / buildRichTextPayload (TypeR 2.5.0, app_src/utils.js).
The overlay segments used by the React text area are not ported.
"""

MARKDOWN_MARKERS = [
    ("***", True, True),
    ("___", True, True),
    ("**", True, False),
    ("__", True, False),
    ("*", False, True),
    ("_", False, True),
]


def is_escaped_markdown(text, index):
    backslashes = 0
    i = index - 1
    while i >= 0 and text[i] == "\\":
        backslashes += 1
        i -= 1
    return backslashes % 2 == 1


def find_unescaped_token(text, token, start):
    index = text.find(token, start)
    while index != -1 and is_escaped_markdown(text, index):
        index = text.find(token, index + 1)
    return index


def find_next_marker(text, start):
    best = None
    for marker in MARKDOWN_MARKERS:
        index = find_unescaped_token(text, marker[0], start)
        if index == -1:
            continue
        if best is None or index < best[0] or (index == best[0] and len(marker[0]) > len(best[1][0])):
            best = (index, marker)
    return best


def unescape_markdown_text(text):
    return text.replace("\\\\", "\\").replace("\\*", "*").replace("\\_", "_")


def parse_markdown_runs(text):
    """Return {"text", "runs": [{"text","bold","italic"}], "hasFormatting"}."""
    text = text if isinstance(text, str) else ""
    runs = []

    def push_run(segment, bold, italic):
        if not segment:
            return
        cleaned = unescape_markdown_text(segment)
        if not cleaned:
            return
        if runs and runs[-1]["bold"] == bold and runs[-1]["italic"] == italic:
            runs[-1]["text"] += cleaned
        else:
            runs.append({"text": cleaned, "bold": bold, "italic": italic})

    def walk(segment, bold, italic):
        cursor = 0
        while cursor < len(segment):
            match = find_next_marker(segment, cursor)
            if not match:
                push_run(segment[cursor:], bold, italic)
                break
            index, (token, m_bold, m_italic) = match
            if index > cursor:
                push_run(segment[cursor:index], bold, italic)
            after_open = index + len(token)
            close_index = find_unescaped_token(segment, token, after_open)
            if close_index == -1:
                push_run(segment[index:after_open], bold, italic)
                cursor = after_open
                continue
            walk(segment[after_open:close_index], bold or m_bold, italic or m_italic)
            cursor = close_index + len(token)

    walk(text, False, False)
    plain = "".join(r["text"] for r in runs)
    return {"text": plain, "runs": runs, "hasFormatting": any(r["bold"] or r["italic"] for r in runs)}


def build_rich_text_payload(text, allow_markdown):
    """(text, rich_text_runs or None) as utils.js buildRichTextPayload."""
    if not isinstance(text, str) or not allow_markdown:
        return text, None
    parsed = parse_markdown_runs(text)
    return parsed["text"], (parsed["runs"] if parsed["hasFormatting"] else None)


def runs_to_ranges(runs):
    """Character ranges [(start, end, bold, italic)] of formatted runs."""
    out = []
    pos = 0
    for run in runs or []:
        n = len(run["text"])
        if n and (run["bold"] or run["italic"]):
            out.append((pos, pos + n, run["bold"], run["italic"]))
        pos += n
    return out
