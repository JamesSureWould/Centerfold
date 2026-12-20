"""External companion integrations (Stash GraphQL and Whisparr v3 REST)."""

from app.integrations.base import (
    ExternalIntegration,
    IntegrationRegistry,
    IntegrationTestResult,
    validate_integration_url,
)
from app.integrations.config_store import IntegrationsConfigStore
from app.integrations.stash import StashIntegration
from app.integrations.whisparr import WhisparrIntegration

__all__ = [
    "ExternalIntegration",
    "IntegrationRegistry",
    "IntegrationTestResult",
    "IntegrationsConfigStore",
    "StashIntegration",
    "WhisparrIntegration",
    "validate_integration_url",
]
