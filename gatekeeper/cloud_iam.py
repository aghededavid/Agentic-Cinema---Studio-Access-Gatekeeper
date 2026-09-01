"""Issue short-lived, scoped Google Cloud IAM credentials.

Uses the IAM Credentials API to generate access tokens scoped to service
accounts dedicated to each resource_type. Requires that service accounts
already exist with appropriate IAM bindings for each resource type.

Mock credentials are available only when ``GATEKEEPER_IAM_MODE=development``.
Production is the default and fails closed whenever IAM configuration or the
IAM Credentials API is unavailable.

Service account naming convention: {resource_type}-sa@{gcp_project_id}.iam.gserviceaccount.com
"""
import os
import uuid


def _development_mode() -> bool:
    return os.getenv("GATEKEEPER_IAM_MODE", "production").lower() == "development"


def _service_accounts(project_id: str) -> dict[str, str]:
    return {
        "dailies_bucket": f"dailies-sa@{project_id}.iam.gserviceaccount.com",
        "story_bible": f"story-sa@{project_id}.iam.gserviceaccount.com",
        "contract": f"contracts-sa@{project_id}.iam.gserviceaccount.com",
        "rights_contract": f"contracts-sa@{project_id}.iam.gserviceaccount.com",
        "release_calendar": f"calendar-sa@{project_id}.iam.gserviceaccount.com",
    }


def issue_scoped_credential(
    agent_id: str, resource_type: str, resource_project: str
) -> str:
    """Issue a short-lived access token scoped to the resource type.

    Args:
        agent_id: The requesting agent's ID (for audit)
        resource_type: The resource type (dailies_bucket, contract, etc.)
        resource_project: The GCP project containing the resource

    Returns:
        A short-lived access token valid for approximately one hour. In
        explicit development mode only, returns a clearly marked mock token.

    Raises:
        ValueError: If the resource_type is not recognized
        RuntimeError: If production IAM configuration or token issuance fails
    """
    project_id = os.getenv("GCP_PROJECT_ID", "")
    service_accounts = _service_accounts(project_id)
    target_service_account = service_accounts.get(resource_type)
    if not target_service_account:
        raise ValueError(
            f"No scoped service account configured for resource_type: {resource_type}. "
            f"Available types: {list(service_accounts.keys())}"
        )

    if _development_mode():
        # Mock credentials are deliberately opt-in and never a production fallback.
        return f"MOCK-TOKEN-{resource_type}-{uuid.uuid4().hex[:8]}"

    if not project_id:
        raise ValueError(
            "GCP_PROJECT_ID is required when GATEKEEPER_IAM_MODE is production"
        )

    try:
        from google.cloud import iam_credentials_v1

        # Use the IAM Credentials API to generate a token for the target service account
        iam_client = iam_credentials_v1.IAMCredentialsClient()

        # Construct the resource name for the target service account
        name = f"projects/-/serviceAccounts/{target_service_account}"

        # Generate an access token with a 1-hour lifetime
        response = iam_client.generate_access_token(
            request={
                "name": name,
                "scope": ["https://www.googleapis.com/auth/cloud-platform"],
                "lifetime": {"seconds": 3600},  # 1 hour
            }
        )

        return response.access_token
    except Exception as e:
        raise RuntimeError(
            f"Failed to issue scoped IAM credential for {resource_type}; "
            "request must be denied"
        ) from e
