"""Is a document still in force? RBI repeals whole directions (the 2016 KYC Master Direction
was repealed on 28 Nov 2025), and Document.withdrawn_on records the date.

Search filters by the asked-about date itself; everything that is about *today* (the review
queue, the tracker, the digest, the import queue) uses this helper so a repealed document
drops out everywhere at once. Nothing is deleted: answers about earlier dates still use it.
"""

from datetime import date

from sqlalchemy import ColumnElement, or_

from reglens_core.db.models import Document


def document_in_force(on: date | None = None) -> ColumnElement[bool]:
    """True for documents not withdrawn or repealed on `on` (default: today)."""
    return or_(Document.withdrawn_on.is_(None), Document.withdrawn_on > (on or date.today()))
