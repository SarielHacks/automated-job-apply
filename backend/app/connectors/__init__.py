"""ATS connectors package."""

from app.connectors.ashby import AshbyConnector, list_ashby_board_jobs
from app.connectors.base import DiscoveredJob
from app.connectors.gmail_alerts import GmailAlertsConnector, list_gmail_alert_jobs
from app.connectors.greenhouse import GreenhouseConnector, list_greenhouse_board_jobs
from app.connectors.lever import LeverConnector, list_lever_board_jobs
from app.connectors.portal_feed import PortalFeedConnector, list_portal_feed_jobs


def detect_connector(url: str):
    connectors = [GreenhouseConnector(), LeverConnector(), AshbyConnector()]
    for connector in connectors:
        if connector.matches(url):
            return connector
    return None


__all__ = [
    "AshbyConnector",
    "DiscoveredJob",
    "GmailAlertsConnector",
    "GreenhouseConnector",
    "LeverConnector",
    "PortalFeedConnector",
    "detect_connector",
    "list_ashby_board_jobs",
    "list_gmail_alert_jobs",
    "list_greenhouse_board_jobs",
    "list_lever_board_jobs",
    "list_portal_feed_jobs",
]
