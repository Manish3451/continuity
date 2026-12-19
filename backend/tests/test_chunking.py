from app.extraction.chunking import (
    chunk_text,
    chunk_tokens,
    count_tokens,
    doc_tokens,
    vlm_batches,
)
from app.extraction.parsed import Line, Page, ParsedDoc


def test_short_text_is_one_chunk():
    assert chunk_text("Load LD-1042 delivered") == ["Load LD-1042 delivered"]


def test_long_text_is_split_without_overlap():
    text = " ".join(f"word{i}" for i in range(5000))
    chunks = chunk_text(text, max_tokens=1000)
    assert len(chunks) > 1
    assert all(count_tokens(c) <= 1000 for c in chunks)
    assert "".join(chunks) == text  # nothing lost, nothing repeated


def test_separator_keeps_pages_whole():
    text = "page one text\n<<<page break>>>\npage two text\n<<<page break>>>\npage three"
    chunks = chunk_text(text, max_tokens=8, separator="\n<<<page break>>>\n")
    assert chunks == ["page one text", "page two text", "page three"]


def ocr_doc(pages: int, lines_per_page: int, words_per_line: int) -> ParsedDoc:
    out = []
    for p in range(1, pages + 1):
        lines = [Line(page=p, number=n, text=" ".join(f"p{p}l{n}w{w}" for w in range(words_per_line)))
                 for n in range(1, lines_per_page + 1)]
        out.append(Page(number=p, lines=lines))
    return ParsedDoc(filename="scan.pdf", file_type="pdf", parser="test", pages=out)


def test_token_path_chunks_at_line_ends_with_context():
    tokens = doc_tokens(ocr_doc(pages=3, lines_per_page=20, words_per_line=10))  # 600 tokens
    chunks = chunk_tokens(tokens, max_tokens=400)
    assert [len(c.tokens) for c in chunks] == [400, 200]
    assert (chunks[0].page_start, chunks[0].page_end) == (1, 2)
    assert chunks[0].token_ids == (0, 399)
    # neighbour context: last line of chunk 1 / first line of chunk 2
    assert chunks[1].context_before.startswith("p2l20w0")
    assert chunks[0].context_after.startswith("p3l1w0")
    assert "[context before]" in chunks[1].text


def test_overlong_line_is_cut():
    tokens = doc_tokens(ocr_doc(pages=1, lines_per_page=1, words_per_line=900))
    assert [len(c.tokens) for c in chunk_tokens(tokens, 400)] == [400, 400, 100]


def test_vlm_batches_of_five():
    assert vlm_batches(list(range(1, 13))) == [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10], [11, 12]]


def test_joined_chunks_never_exceed_the_limit():
    sep = "\n<<<page break>>>\n"
    text = sep.join(f"page {i} " + "word " * 30 for i in range(40))
    assert all(count_tokens(c) <= 100 for c in chunk_text(text, max_tokens=100, separator=sep))
