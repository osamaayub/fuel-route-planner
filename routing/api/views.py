"""HTTP endpoints. Thin: validate input, call the planner, shape the output."""
from urllib.parse import urlencode

from django.shortcuts import render
from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from routing.models import FuelStation
from routing.services.planner import build_trip

from .exceptions import api_exception_handler
from .serializers import ErrorSerializer, RoutePlanRequestSerializer, RoutePlanResponseSerializer

ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid input or location outside the USA"),
    422: OpenApiResponse(ErrorSerializer, description="No feasible fuel plan (gap > tank range)"),
    502: OpenApiResponse(ErrorSerializer, description="Routing / geocoding service unavailable"),
}


def _validated(request: Request) -> dict:
    data = request.data if request.method == "POST" else request.query_params
    serializer = RoutePlanRequestSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _plan(params: dict) -> dict:
    return build_trip(
        start_text=params["start"],
        finish_text=params["finish"],
        start_fuel_miles=params["start_fuel_miles"],
        corridor_miles=params["corridor_miles"],
    )


class RoutePlanView(APIView):
    """Route + cheapest fuel stops + total fuel cost."""

    def _respond(self, request: Request) -> Response:
        params = _validated(request)
        trip = _plan(params)
        query = {k: v for k, v in params.items() if v not in (None, 0, 0.0)}
        trip["map_url"] = request.build_absolute_uri(f"/api/route/map/?{urlencode(query)}")
        return Response(trip)

    @extend_schema(
        summary="Plan a trip (query string)",
        parameters=[RoutePlanRequestSerializer],
        responses={200: RoutePlanResponseSerializer, **ERRORS},
    )
    def get(self, request: Request) -> Response:
        return self._respond(request)

    @extend_schema(
        summary="Plan a trip (JSON body)",
        request=RoutePlanRequestSerializer,
        responses={200: RoutePlanResponseSerializer, **ERRORS},
        examples=[OpenApiExample("Chicago to Los Angeles",
                                 value={"start": "Chicago, IL", "finish": "Los Angeles, CA"},
                                 request_only=True)],
    )
    def post(self, request: Request) -> Response:
        return self._respond(request)


class RouteMapView(APIView):
    """The same plan drawn on an interactive Leaflet map (HTML). Reuses the cached route."""

    @extend_schema(summary="Plan a trip and show it on a map (HTML)", parameters=[RoutePlanRequestSerializer],
                   responses={(200, "text/html"): str, **ERRORS})
    def get(self, request: Request):
        try:
            trip = _plan(_validated(request))
        except Exception as exc:  # render API-style JSON errors for the map too
            response = api_exception_handler(exc, {})
            if response is None:
                raise
            return response
        response = render(request._request, "routing/map.html", {"trip": trip})
        # OpenStreetMap's tile servers reject tile requests that carry no Referer.
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


class HealthView(APIView):
    @extend_schema(summary="Health check", responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response({"status": "ok", "stations_loaded": FuelStation.objects.count()})



