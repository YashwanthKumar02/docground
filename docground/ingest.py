"""Turn the Kubernetes markdown corpus into heading-aware chunks with access groups."""
import re
from pathlib import Path

CORPUS = Path(__file__).resolve().parent.parent / "corpus"
GROUP_OF_FOLDER = {"concepts": "public", "tasks": "ops", "setup": "admin"}
# Each group sees its own documents and every group below it.
CAN_SEE = {"public": {"public"}, "ops": {"public", "ops"}, "admin": {"public", "ops", "admin"}}
MAX_WORDS = 300
MIN_WORDS = 12

_TOOLTIP = re.compile(r'{{<\s*glossary_tooltip\s+(?:text="([^"]*)"\s*)?term_id="([^"]*)"(?:\s+text="([^"]*)")?\s*>}}')
_SHORTCODE = re.compile(r"{{[<%].*?[>%]}}", re.S)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HEADING = re.compile(r"^(#{2,3})\s+(.+?)\s*(?:{#.*})?$")


def clean(text: str) -> str:
    text = _TOOLTIP.sub(lambda m: m.group(1) or m.group(3) or m.group(2).replace("-", " "), text)
    text = _SHORTCODE.sub("", text)
    text = _COMMENT.sub("", text)
    text = _LINK.sub(r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text)


def split_front_matter(raw: str) -> tuple[str, str]:
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            fm, body = raw[3:end], raw[end + 4:]
            m = re.search(r"^title:\s*(.+)$", fm, re.M)
            return (m.group(1).strip().strip('"') if m else ""), body
    return "", raw


def slug(heading: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


def doc_url(doc: str) -> str:
    path = doc[: -len("/_index")] if doc.endswith("/_index") else doc
    return f"https://kubernetes.io/docs/{path}/"


def sections(body: str):
    """Yield (h2, h3, text) for each heading section, ignoring '#' lines inside code fences."""
    h2 = h3 = ""
    buf: list[str] = []
    fenced = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        m = None if fenced else _HEADING.match(line)
        if m:
            yield h2, h3, "\n".join(buf)
            buf = []
            if len(m.group(1)) == 2:
                h2, h3 = m.group(2), ""
            else:
                h3 = m.group(2)
        else:
            buf.append(line)
    yield h2, h3, "\n".join(buf)


def pieces(text: str):
    """Split a section into pieces of at most MAX_WORDS, breaking on paragraphs."""
    out, cur, n = [], [], 0
    for para in re.split(r"\n\s*\n", text):
        w = len(para.split())
        if cur and n + w > MAX_WORDS:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(para.strip())
        n += w
    if cur:
        out.append("\n\n".join(cur))
    return out


def chunks(corpus: Path = CORPUS) -> list[dict]:
    result = []
    for f in sorted(corpus.rglob("*.md")):
        rel = f.relative_to(corpus).with_suffix("").as_posix()
        group = GROUP_OF_FOLDER.get(rel.split("/")[0])
        if group is None:
            continue
        title, body = split_front_matter(f.read_text(encoding="utf-8"))
        title = title or rel.rsplit("/", 1)[-1]
        for h2, h3, text in sections(clean(body)):
            for piece in pieces(text):
                if len(piece.split()) < MIN_WORDS:
                    continue
                section = " > ".join(x for x in (h2, h3) if x)
                anchor = slug(h3 or h2) if (h3 or h2) else ""
                result.append({
                    "id": len(result),
                    "doc": rel,
                    "group": group,
                    "title": title,
                    "section": section,
                    "url": doc_url(rel) + (f"#{anchor}" if anchor else ""),
                    "body": piece,
                    # The title/section prefix gives each chunk its context for both retrievers.
                    "text": f"{title}" + (f" > {section}" if section else "") + f"\n{piece}",
                })
    return result
