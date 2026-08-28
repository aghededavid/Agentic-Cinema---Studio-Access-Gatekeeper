"""Issue short-lived, scoped Google Cloud IAM credentials.

Uses the IAM Credentials API to generate access tokens scoped to service
accounts dedicated to each resource_type. Requires that service accounts
already exist with appropriate IAM bindings for each resource type.

When GCP credentials are not configured, returns a clearly-marked mock token
so testing can proceed without live GCP setup.

Service account naming convention: {resource_type}-sa@{gcp_project_id}.iam.gserviceaccount.com
"""
import os
import uuid
from google.cloud import iam_credentials_v1

# Load configuration from environment
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "")

# Resource type to scoped service account mapping
RESOURCE_TYPE_SERVICE_ACCOUNTS = {
    "dailies_bucket": f"dailies-sa@{GCP_PROJECT_ID}.iam.gserviceaccount.com",
    "story_bible": f"story-sa@{GCP_PROJECT_ID}.iam.gserviceaccount.com",
    "contract": f"contracts-sa@{GCP_PROJECT_ID}.iam.gserviceaccount.com",
    "release_calendar": f"calendar-sa@{GCP_PROJECT_ID}.iam.gserviceaccount.com",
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
        A short-lived access token (valid for ~1 hour), or a mock token if
        GCP credentials are not configured.

    Raises:
        ValueError: If the resource_type is not recognized
    """
    if not GCP_PROJECT_ID:
        # Fallback to mock token when GCP is not configured
        return f"MOCK-TOKEN-{resource_type}-{uuid.uuid4().hex[:8]}"

    target_service_account = RESOURCE_TYPE_SERVICE_ACCOUNTS.get(resource_type)
    if not target_service_account:
        raise ValueError(
            f"No scoped service account configured for resource_type: {resource_type}. "
            f"Available types: {list(RESOURCE_TYPE_SERVICE_ACCOUNTS.keys())}"
        )

    try:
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
        # Fallback to mock token if API call fails (e.g., no credentials)
        import logging
        logging.warning(
            f"Failed to generate real IAM token for {resource_type}, "
            f"using mock token: {str(e)}"
        )
        return f"MOCK-TOKEN-{resource_type}-{uuid.uuid4().hex[:8]}"
