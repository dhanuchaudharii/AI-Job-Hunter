"""Conservative, evidence-preserving structure extraction for resume text."""
from __future__ import annotations

import re
from typing import Any

PARSER_VERSION = "1.0"

# This vocabulary recognizes only explicit mentions. It is not a qualification
# inference model and intentionally excludes ambiguous single-letter skills.
_SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Python": ("python",),
    "SQL": ("sql",),
    "Pandas": ("pandas",),
    "NumPy": ("numpy",),
    "Scikit-learn": ("scikit-learn", "scikit learn", "sklearn"),
    "TensorFlow": ("tensorflow",),
    "PyTorch": ("pytorch",),
    "Machine Learning": ("machine learning", "ml"),
    "Deep Learning": ("deep learning",),
    "Natural Language Processing": ("natural language processing", "nlp"),
    "Computer Vision": ("computer vision",),
    "Data Analysis": ("data analysis", "data analytics"),
    "Statistics": ("statistics", "statistical analysis"),
    "Excel": ("excel", "microsoft excel"),
    "Power BI": ("power bi",),
    "Tableau": ("tableau",),
    "Matplotlib": ("matplotlib",),
    "Seaborn": ("seaborn",),
    "PostgreSQL": ("postgresql", "postgres"),
    "FastAPI": ("fastapi",),
    "Django": ("django",),
    "Flask": ("flask",),
    "Git": ("git",),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes",),
    "AWS": ("aws", "amazon web services"),
    "Microsoft Azure": ("microsoft azure", "azure"),
    "Google Cloud": ("google cloud", "gcp"),
    "Apache Spark": ("apache spark", "spark"),
    "Java": ("java",),
    "JavaScript": ("javascript",),
    "TypeScript": ("typescript",),
    "C++": ("c++",),
}

_SECTION_HEADINGS = {
    "skills": "skills", "technical skills": "skills", "key skills": "skills",
    "education": "education", "academic background": "education", "educational qualifications": "education",
    "projects": "projects", "personal projects": "projects", "academic projects": "projects",
    "experience": "experience", "work experience": "experience",
    "professional experience": "experience", "employment history": "experience",
    "work history": "experience", "internship experience": "experience",
}
_OTHER_HEADINGS = {
    "summary", "profile", "professional summary", "career objective", "objective",
    "certifications", "certificates", "awards", "achievements", "publications",
    "languages", "interests", "hobbies", "references", "personal details", "contact",
}
_UNCERTAINTY_MARKERS = (
    "currently learning", "learning to", "learning about", "beginner", "familiar with",
    "exposure to", "interested in", "aspiring", "basic knowledge", "possibly", "maybe", "unclear",
)
_NEGATION_PREFIX = re.compile(r"\b(?:no|without|lack(?:s|ing)?|not proficient in)\b[^,;|]{0,40}$", re.IGNORECASE)


def _section_heading(line: str) -> str | None:
    cleaned = re.sub(r"^[\s•*#\-]+|[\s:：]+$", "", line).strip().casefold()
    return _SECTION_HEADINGS.get(cleaned)


def _evidence(source_text: str, confidence: float) -> dict[str, Any]:
    uncertain = any(marker in source_text.casefold() for marker in _UNCERTAINTY_MARKERS)
    damaged = "\ufffd" in source_text
    if uncertain or damaged:
        confidence = min(confidence, 0.55)
    return {
        "source_text": source_text,
        "confidence": round(confidence, 2),
        # Confidence describes extraction/section association, not truth.
        "verification_status": "needs_review" if confidence < 0.75 else "unverified",
    }


def analyze_resume_text(text: str) -> dict[str, list[dict[str, Any]]]:
    """Return only explicit skill mentions and text under recognized headings."""
    result: dict[str, list[dict[str, Any]]] = {
        "skills": [], "education": [], "projects": [], "experience": [],
    }
    if not text.strip():
        return result

    # Retain each original extracted line as evidence; only blank checks are
    # normalized for classification.
    lines = [line.rstrip("\r") for line in text.splitlines() if line.strip()]
    active_section: str | None = None
    section_lines: list[tuple[str, str]] = []
    for line in lines:
        heading = _section_heading(line)
        if heading is not None:
            active_section = heading
            continue
        cleaned_heading = re.sub(r"^[\s•*#\-]+|[\s:：]+$", "", line).strip().casefold()
        if cleaned_heading in _OTHER_HEADINGS:
            active_section = None
            continue
        if active_section:
            section_lines.append((active_section, line))

        for skill, aliases in _SKILL_ALIASES.items():
            for alias in aliases:
                pattern = re.compile(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", re.IGNORECASE)
                match = pattern.search(line)
                if match is None:
                    continue
                # A negated statement is evidence against listing a skill.
                if _NEGATION_PREFIX.search(line[:match.start()]):
                    break
                # A Skills heading supports stronger classification. A mention
                # elsewhere may be incidental and is therefore review-needed.
                confidence = 0.97 if active_section == "skills" else 0.70
                result["skills"].append({"value": skill, **_evidence(line, confidence)})
                break

    for section, source_line in section_lines:
        if section == "skills":
            continue
        result[section].append({"value": source_line, **_evidence(source_line, 0.94)})
    return result


def analysis_needs_review(structured_data: dict[str, list[dict[str, Any]]], text: str) -> bool:
    if not text.strip():
        return True
    if not any(structured_data.values()):
        return True
    return any(
        item["verification_status"] == "needs_review"
        for entries in structured_data.values()
        for item in entries
    )
