from app.services.duplicate_detection import build_job_dedupe_key, normalize_job_url


def test_job_url_normalization_removes_tracking_and_fragment():
    assert normalize_job_url("HTTPS://Example.com/jobs/123/?utm_source=x#details") == (
        "https://example.com/jobs/123"
    )


def test_job_fingerprint_is_source_independent_and_normalizes_spacing():
    assert build_job_dedupe_key("Python Developer", "Example Corp", "Pune") == (
        build_job_dedupe_key(" python   developer ", "EXAMPLE CORP", " pune ")
    )
