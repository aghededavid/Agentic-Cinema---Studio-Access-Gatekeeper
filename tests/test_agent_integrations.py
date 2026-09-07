from agents.promoter_agent import check_release_calendar, draft_promo_voiceover
from agents.writer_agent import revise_scene


def test_writer_returns_explicit_error_outside_development(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    monkeypatch.setenv("GATEKEEPER_IAM_MODE", "production")

    result = revise_scene("atlas-sc-042", "new revision")

    assert result["status"] == "error"
    assert result["backend"] == "unavailable"


def test_promoter_returns_explicit_errors_outside_development(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    monkeypatch.setenv("GATEKEEPER_IAM_MODE", "production")

    calendar = check_release_calendar("atlas-theatrical-us")
    voiceover = draft_promo_voiceover("atlas-theatrical-us", "A new story")

    assert calendar["status"] == "error"
    assert voiceover["status"] == "error"
    assert calendar["backend"] == "unavailable"
    assert voiceover["backend"] == "unavailable"
