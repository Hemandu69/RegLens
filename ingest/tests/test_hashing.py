from pathlib import Path

from reglens_ingest.hashing import sha256_bytes, sha256_file


def test_file_and_bytes_hash_match(tmp_path: Path) -> None:
    data = b"RBI/2025-26/01" * 1000
    p = tmp_path / "doc.pdf"
    p.write_bytes(data)
    assert sha256_file(p, chunk_size=7) == sha256_bytes(data)
