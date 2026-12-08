"""ATS connectors package."""

from app.connectors.ashby import AshbyConnector
from app.connectors.greenhouse import GreenhouseConnector
from app.connectors.lever import LeverConnector


def detect_connector(url: str):
    connectors = [GreenhouseConnector(), LeverConnector(), AshbyConnector()]
    for connector in connectors:
        if connector.matches(url):
            return connector
    return None


__all__ = [
    "AshbyConnector",
    "GreenhouseConnector",
    "LeverConnector",
    "detect_connector",
]
