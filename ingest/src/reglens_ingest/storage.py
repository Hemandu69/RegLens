"""Raw file storage under data/raw/ (gitignored). Files are named by content hash."""

from pathlib import Path

from reglens_ingest.hashing import sha256_bytes


def store_pdf(raw_dir: Path, content: bytes) -> tuple[str, Path]:
    """Write a PDF to raw_dir/pdf/<sha256>.pdf (idempotent) and return (hash, path)."""
    digest = sha256_bytes(content)
    path = raw_dir / "pdf" / f"{digest}.pdf"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_bytes(content)
        tmp.replace(path)
    return digest, path


def relative_to_data(path: Path, data_dir: Path) -> str:
    try:
        return path.resolve().relative_to(data_dir.resolve()).as_posix()
    except ValueError:
        return path.as_posix()
