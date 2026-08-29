import pytest

from gatekeeper import cloud_iam


@pytest.fixture(autouse=True)
def reset_iam_environment(monkeypatch):
    monkeypatch.delenv("GCP_PROJECT_ID", raising=False)
    monkeypatch.delenv("GATEKEEPER_IAM_MODE", raising=False)


def test_production_fails_closed_without_project_id():
    with pytest.raises(ValueError, match="GCP_PROJECT_ID is required"):
        cloud_iam.issue_scoped_credential("writer_agent", "story_bible", "project-atlas")


def test_development_mode_is_the_only_mock_path(monkeypatch):
    monkeypatch.setenv("GATEKEEPER_IAM_MODE", "development")

    token = cloud_iam.issue_scoped_credential("writer_agent", "story_bible", "project-atlas")

    assert token.startswith("MOCK-TOKEN-story_bible-")


def test_unknown_resource_is_rejected_in_development(monkeypatch):
    monkeypatch.setenv("GATEKEEPER_IAM_MODE", "development")

    with pytest.raises(ValueError, match="No scoped service account"):
        cloud_iam.issue_scoped_credential("writer_agent", "unknown", "project-atlas")


def test_production_iam_errors_are_not_converted_to_mock_tokens(monkeypatch):
    monkeypatch.setenv("GCP_PROJECT_ID", "studio-project")

    class BrokenIamClient:
        def __init__(self):
            raise RuntimeError("credentials unavailable")

    class FakeIamModule:
        IAMCredentialsClient = BrokenIamClient

    monkeypatch.setitem(__import__("sys").modules, "google.cloud.iam_credentials_v1", FakeIamModule)
    with pytest.raises(RuntimeError, match="Failed to issue scoped IAM credential"):
        cloud_iam.issue_scoped_credential("writer_agent", "story_bible", "project-atlas")
