"""Stub for issuing short-lived, scoped Google Cloud IAM credentials.

This is the one piece of the pipeline this scaffold can't meaningfully
build for you, because it needs real GCP resources that don't exist yet:
one service account per resource_type (a service account that can only
touch dailies buckets, a separate one that can only touch the contracts
system, etc.), each with its own narrow IAM bindings.

Real implementation, once those service accounts exist: the IAM
Credentials API's `generateAccessToken` method, called against the
resource_type-appropriate service account — either via
`google.auth.impersonated_credentials.Credentials` or a direct REST call to
https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:generateAccessToken
with a short `lifetime` set explicitly.

Until that's wired up, this returns a clearly-fake token so the rest of the
pipeline (risk scoring -> decision -> audit log) is exercisable end to end.
"""
import uuid


def issue_scoped_credential(agent_id: str, resource_type: str, resource_project: str) -> str:
    # TODO: replace with a real short-lived IAM Credentials API token,
    # scoped to a service account dedicated to `resource_type`.
    return f"FAKE-TOKEN-{resource_type}-{uuid.uuid4().hex[:8]}"
