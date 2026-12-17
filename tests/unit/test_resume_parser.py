from app.services.resume_extractor import extract_resume_text
from app.services.resume_parser import analysis_needs_review, analyze_resume_text
from tests.support.resume_samples import sample_docx_bytes, sample_pdf_bytes


def test_pdf_text_extraction_preserves_resume_source_lines():
    result = extract_resume_text(sample_pdf_bytes(), "pdf")

    assert result.file_format == "pdf"
    assert result.page_or_block_count == 1
    assert "Python, SQL, pandas" in result.text
    assert "BSc Computer Science" in result.text
    assert result.warnings == ()


def test_docx_text_extraction_preserves_paragraphs_and_table_cells():
    from io import BytesIO

    from docx import Document

    document = Document(BytesIO(sample_docx_bytes()))
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Project evidence"
    table.cell(0, 1).text = "Built a Python service"
    output = BytesIO()
    document.save(output)

    result = extract_resume_text(output.getvalue(), "docx")
    assert "Python, SQL, pandas" in result.text
    assert "Project evidence | Built a Python service" in result.text


def test_structured_analysis_keeps_source_text_and_flags_uncertainty():
    text = (
        "Skills\nPython, SQL, pandas\nEducation\nBSc Computer Science\n"
        "Projects\nBuilt a data dashboard with Python\nExperience\n"
        "Currently learning TensorFlow\nNo Rust experience\n"
    )
    structured = analyze_resume_text(text)

    python_entries = [item for item in structured["skills"] if item["value"] == "Python"]
    assert python_entries
    assert all(item["source_text"] in text for item in python_entries)
    assert python_entries[0]["verification_status"] == "unverified"
    assert any(item["verification_status"] == "needs_review" for item in python_entries[1:])
    tensor = next(item for item in structured["skills"] if item["value"] == "TensorFlow")
    assert tensor["source_text"] == "Currently learning TensorFlow"
    assert tensor["verification_status"] == "needs_review"
    assert tensor["confidence"] < 0.75
    assert not any(item["value"] == "Rust" for item in structured["skills"])
    assert structured["education"][0]["source_text"] == "BSc Computer Science"
    assert structured["projects"][0]["source_text"] == "Built a data dashboard with Python"
    assert structured["experience"][0]["source_text"] == "Currently learning TensorFlow"
    assert analysis_needs_review(structured, text)


def test_textless_pdf_is_reviewable_and_does_not_invent_content():
    result = extract_resume_text(sample_pdf_bytes([]), "pdf")
    structured = analyze_resume_text(result.text)

    assert structured == {"skills": [], "education": [], "projects": [], "experience": []}
    assert analysis_needs_review(structured, result.text)
    assert result.warnings
