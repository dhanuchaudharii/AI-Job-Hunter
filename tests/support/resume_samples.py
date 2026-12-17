"""Small in-memory resume fixtures; no checked-in resume data is overwritten."""
from io import BytesIO

from docx import Document


def sample_pdf_bytes(lines: list[str] | None = None) -> bytes:
    lines = [
        "Skills", "Python, SQL, pandas", "Education", "BSc Computer Science",
        "Projects", "Built a data dashboard with Python", "Experience", "Data Analyst at Example Co",
    ] if lines is None else lines
    def escape_pdf(value: str) -> str:
        return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    commands = ["BT /F1 12 Tf 72 760 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -18 Td")
        commands.append(f"({escape_pdf(line)}) Tj")
    commands.append("ET")
    stream = ("\n".join(commands) + "\n").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    document = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, content in enumerate(objects, start=1):
        offsets.append(len(document))
        document.extend(f"{number} 0 obj\n".encode("ascii"))
        document.extend(content)
        document.extend(b"\nendobj\n")
    xref_offset = len(document)
    document.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    document.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
    )
    return bytes(document)


def sample_docx_bytes() -> bytes:
    document = Document()
    document.add_heading("Skills", level=1)
    document.add_paragraph("Python, SQL, pandas")
    document.add_heading("Education", level=1)
    document.add_paragraph("BSc Computer Science")
    document.add_heading("Projects", level=1)
    document.add_paragraph("Built a data dashboard with Python")
    document.add_heading("Experience", level=1)
    document.add_paragraph("Data Analyst at Example Co")
    output = BytesIO()
    document.save(output)
    return output.getvalue()
