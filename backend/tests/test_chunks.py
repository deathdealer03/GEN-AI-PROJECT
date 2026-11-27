from backend.app.documents.service import chunk_pages

def test_chunk_pages_basic():
    pages = [
        {"page_number": 1, "text": "This is a simple sentence on page one."},
        {"page_number": 2, "text": "And this is text on page two."}
    ]
    chunks = chunk_pages(pages, chunk_size=20, overlap=5)
    
    # Verify we got chunks and they carry correct page numbers
    assert len(chunks) > 0
    assert chunks[0]["page_number"] == 1
    assert chunks[-1]["page_number"] == 2
    
def test_chunk_pages_empty():
    pages = [{"page_number": 1, "text": "   "}]
    chunks = chunk_pages(pages)
    assert len(chunks) == 0

def test_chunk_pages_keeps_headings_and_chunks_to_rough_token_target():
    text = "# Basics\n" + ("A useful sentence about learning systems. " * 400) + "\n## Advanced\n" + ("Advanced detail follows here. " * 100)
    chunks = chunk_pages([{"page_number": 7, "text": text}])
    assert len(chunks) > 2
    assert all(c["page_number"] == 7 for c in chunks)
    assert chunks[0]["section_title"] == "Basics"
    assert any(c["section_title"] == "Advanced" for c in chunks)
    assert max(len(c["text"]) for c in chunks) <= 3000
