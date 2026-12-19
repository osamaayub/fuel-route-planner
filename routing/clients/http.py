"""Shared HTTP session and error type for all outbound calls."""
import requests
from django.conf import settings


class ExternalServiceError(Exception):
    """A third-party service failed or returned an unusable answer (-> HTTP 502)."""


session = requests.Session()
session.headers["User-Agent"] = settings.HTTP_USER_AGENT
