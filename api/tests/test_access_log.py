"""Secrets in URL paths stay out of the host's access log."""


def test_access_log_hides_calendar_and_share_tokens() -> None:
    import logging

    from reglens_api.main import RedactTokens

    def line(path: str) -> str:
        rec = logging.LogRecord(
            "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
            ("1.2.3.4:5", "GET", path, "1.1", 200), None,
        )  # fmt: skip
        RedactTokens().filter(rec)
        return rec.getMessage()

    assert "s3cret" not in line("/calendar/s3cret")
    assert "s3cret" not in line("/shared/s3cret?x=1")
    assert "/calendar/[redacted]" in line("/calendar/s3cret")
    assert "/documents/12" in line("/documents/12")
