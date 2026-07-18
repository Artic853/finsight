from finsight.rag.chunking import chunk_text


def test_short_text_single_chunk():
    chunks = chunk_text("Hello world.\n\nSecond paragraph.")
    assert len(chunks) == 1
    assert "Hello world." in chunks[0].text
    assert "Second paragraph." in chunks[0].text


def test_chunks_respect_size():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 60 for i in range(30))
    chunks = chunk_text(text, chunk_size=1000, overlap=100)
    assert len(chunks) > 1
    # allow slack for a single oversized paragraph, but nothing wildly over
    assert all(len(c.text) <= 1400 for c in chunks)


def test_no_content_lost():
    paras = [f"Unique_token_{i} filler text here." for i in range(50)]
    chunks = chunk_text("\n\n".join(paras), chunk_size=300, overlap=50)
    joined = " ".join(c.text for c in chunks)
    for i in range(50):
        assert f"Unique_token_{i}" in joined


def test_oversized_paragraph_split_with_overlap():
    text = "x" * 5000  # one giant paragraph
    chunks = chunk_text(text, chunk_size=1000, overlap=200)
    assert len(chunks) >= 5
    assert sum(len(c.text) for c in chunks) >= 5000  # overlap duplicates some chars


def test_sequential_numbering():
    text = "\n\n".join("para " * 100 for _ in range(10))
    chunks = chunk_text(text, chunk_size=800, overlap=100)
    assert [c.seq for c in chunks] == list(range(len(chunks)))
