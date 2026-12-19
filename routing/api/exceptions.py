"""Map domain errors to HTTP status codes, always as {"error": "..."}."""
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from routing.clients.http import ExternalServiceError
from routing.services.locations import LocationError
from routing.services.optimizer import NoFeasiblePlan

STATUS_BY_ERROR = {
    LocationError: 400,
    NoFeasiblePlan: 422,
    ExternalServiceError: 502,
}


def _flatten(detail) -> str:
    if isinstance(detail, dict) and set(detail) == {"detail"}:
        return _flatten(detail["detail"])
    if isinstance(detail, dict):
        return "; ".join(f"{field}: {_flatten(msg)}" for field, msg in detail.items())
    if isinstance(detail, list):
        return " ".join(_flatten(d) for d in detail)
    return str(detail)


def api_exception_handler(exc, context):
    for error_type, status in STATUS_BY_ERROR.items():
        if isinstance(exc, error_type):
            return Response({"error": str(exc)}, status=status)
    response = exception_handler(exc, context)
    if response is not None:
        message = _flatten(exc.detail) if isinstance(exc, ValidationError) else _flatten(response.data)
        response.data = {"error": message}
    return response
