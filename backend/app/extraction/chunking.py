"""Step 3 CHUNK: cut a parsed document into pieces a model can take in one call.

Three paths:

  TEXT path   whole text ──▶ pieces of ≤ 30,000 tokens, no overlap
              (optionally cut at a custom separator first, e.g. "<<<page break>>>")

  TOKEN path  OCR lines ──▶ tokens (id, page, line, text) ──▶ chunks of ≤ ~400 tokens,
              cut at line ends, each chunk knowing its page span, plus ONE context line
              from the chunk before and after it (so a value split across chunks isn't lost)

  VLM path    no chunking: page images go to the vision model, ≤ 5 pages per call

Token counts use tiktoken's cl100k_base. Claude's tokenizer differs a little, so treat
the limits as approximate and keep a margin.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel

from app.extraction.parsed import ParsedDoc

TEXT_CHUNK_TOKENS = 30_000
OCR_CHUNK_TOKENS = 400
VLM_PAGES_PER_CALL = 5


@lru_cache
def _encoding():
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_encoding().encode(text))


# ---------- text path ----------


def chunk_text(text: str, max_tokens: int = TEXT_CHUNK_TOKENS, separator: str | None = None) -> list[str]:
    """Pack text into chunks of at most max_tokens, no overlap.

    With a separator, pieces between separators are kept whole when they fit, and packed
    together while the total stays under the limit. A piece too big on its own is cut by tokens.
    """
    enc = _encoding()
    pieces = text.split(separator) if separator else [text]
    chunks: list[str] = []
    current: list[str] = []
    current_tokens = 0
    joiner = separator or ""
    joiner_tokens = count_tokens(joiner) if joiner else 0
    for piece in pieces:
        n = count_tokens(piece)
        if n > max_tokens:  # too big alone: flush, then cut it by tokens
            if current:
                chunks.append(joiner.join(current))
                current, current_tokens = [], 0
            ids = enc.encode(piece)
            chunks.extend(enc.decode(ids[i : i + max_tokens]) for i in range(0, len(ids), max_tokens))
            continue
        cost = n + (joiner_tokens if current else 0)  # the separator counts too when pieces are joined
        if current and current_tokens + cost > max_tokens:
            chunks.append(joiner.join(current))
            current, current_tokens, cost = [], 0, n
        current.append(piece)
        current_tokens += cost
    if current:
        chunks.append(joiner.join(current))
    return [c for c in chunks if c.strip()]


# ---------- token path (OCR) ----------


class Token(BaseModel):
    id: int  # position in the whole document, 0-based
    page: int
    line: int
    text: str


class TokenChunk(BaseModel):
    tokens: list[Token]
    page_start: int
    page_end: int
    context_before: str | None = None  # last line of the previous chunk
    context_after: str | None = None  # first line of the next chunk

    @property
    def text(self) -> str:
        """Tokens rebuilt into lines, with the neighbours' context lines marked."""
        lines: list[str] = []
        key = None
        for t in self.tokens:
            if (t.page, t.line) != key:
                lines.append(t.text)
                key = (t.page, t.line)
            else:
                lines[-1] += " " + t.text
        body = "\n".join(lines)
        before = f"[context before] {self.context_before}\n" if self.context_before else ""
        after = f"\n[context after] {self.context_after}" if self.context_after else ""
        return before + body + after

    @property
    def token_ids(self) -> tuple[int, int]:
        return self.tokens[0].id, self.tokens[-1].id


def doc_tokens(doc: ParsedDoc) -> list[Token]:
    """Split every line into word tokens, numbered across the whole document."""
    out: list[Token] = []
    for page in doc.pages:
        for line in page.lines:
            for word in line.text.split():
                out.append(Token(id=len(out), page=line.page, line=line.number, text=word))
    return out


def chunk_tokens(tokens: list[Token], max_tokens: int = OCR_CHUNK_TOKENS) -> list[TokenChunk]:
    """Group tokens into chunks of ≤ max_tokens, cutting only at line ends when possible."""
    # 1. group tokens into lines
    lines: list[list[Token]] = []
    for t in tokens:
        if lines and (lines[-1][0].page, lines[-1][0].line) == (t.page, t.line):
            lines[-1].append(t)
        else:
            lines.append([t])
    # 2. pack whole lines; a single line longer than the limit is cut
    groups: list[list[Token]] = []
    current: list[Token] = []
    for line in lines:
        while len(line) > max_tokens:
            if current:
                groups.append(current)
                current = []
            groups.append(line[:max_tokens])
            line = line[max_tokens:]
        if current and len(current) + len(line) > max_tokens:
            groups.append(current)
            current = []
        current.extend(line)
    if current:
        groups.append(current)
    # 3. add page spans and the neighbours' context lines
    def line_text(ts: list[Token], first: bool) -> str:
        t0 = ts[0] if first else ts[-1]
        return " ".join(t.text for t in ts if (t.page, t.line) == (t0.page, t0.line))

    chunks = []
    for i, g in enumerate(groups):
        chunks.append(TokenChunk(
            tokens=g, page_start=g[0].page, page_end=g[-1].page,
            context_before=line_text(groups[i - 1], first=False) if i > 0 else None,
            context_after=line_text(groups[i + 1], first=True) if i + 1 < len(groups) else None,
        ))
    return chunks


# ---------- VLM path ----------


def vlm_batches(page_numbers: list[int], per_call: int = VLM_PAGES_PER_CALL) -> list[list[int]]:
    """Pages to send per vision-model call. No text chunking: the model sees whole page images."""
    return [page_numbers[i : i + per_call] for i in range(0, len(page_numbers), per_call)]
