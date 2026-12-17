import io
import os
import tempfile
import uuid
import zipfile
from pathlib import Path

from app.core.config import get_settings
from app.core.crypto import decrypt_bytes, encrypt_bytes

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def storage_root() -> Path:
    configured = Path(get_settings().resume_storage_dir).expanduser()
    project_root = Path(__file__).resolve().parents[2]
    root = configured if configured.is_absolute() else project_root / configured
    return root.resolve()


def validate_resume_file(filename: str | None, content: bytes, max_bytes: int) -> tuple[str, str]:
    if not filename or len(content) == 0:
        raise ValueError("A non-empty PDF or DOCX resume file is required")
    if len(content) > max_bytes:
        raise OverflowError(f"Resume exceeds the {max_bytes}-byte upload limit")

    safe_name = Path(filename.replace("\\", "/")).name
    extension = Path(safe_name).suffix.casefold()
    if extension == ".pdf" and content.startswith(b"%PDF-"):
        return "pdf", safe_name
    if extension == ".docx" and zipfile.is_zipfile(io.BytesIO(content)):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                total_uncompressed = sum(info.file_size for info in archive.infolist())
            if {"[Content_Types].xml", "word/document.xml"}.issubset(names):
                if total_uncompressed <= max_bytes * 10:
                    return "docx", safe_name
        except (OSError, zipfile.BadZipFile):
            pass
    raise ValueError("File content does not match a supported PDF or DOCX resume")


def store_encrypted_resume(content: bytes) -> str:
    root = storage_root()
    root.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid4().hex
    destination = (root / key).resolve()
    if destination.parent != root:
        raise ValueError("Invalid resume storage path")

    encrypted = encrypt_bytes(content)
    descriptor, temporary = tempfile.mkstemp(prefix=".upload-", dir=root)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(encrypted)
        os.replace(temporary, destination)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return key


def load_encrypted_resume(storage_key: str) -> bytes:
    if len(storage_key) != 32 or any(char not in "0123456789abcdef" for char in storage_key):
        raise ValueError("Invalid resume storage key")
    path = (storage_root() / storage_key).resolve()
    if path.parent != storage_root():
        raise ValueError("Invalid resume storage path")
    return decrypt_bytes(path.read_bytes())


def remove_encrypted_resume(storage_key: str) -> None:
    if len(storage_key) != 32 or any(char not in "0123456789abcdef" for char in storage_key):
        return
    path = (storage_root() / storage_key).resolve()
    if path.parent == storage_root():
        path.unlink(missing_ok=True)
