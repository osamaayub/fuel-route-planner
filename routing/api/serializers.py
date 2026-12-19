"""Request validation and response documentation (DRF serializers)."""
from rest_framework import serializers


class RoutePlanRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        max_length=200,
        help_text='Start in the USA: "City, ST", "City, State", "lat,lon" or a street address.',
    )
    finish = serializers.CharField(max_length=200, help_text="Finish in the USA, same formats as start.")
    start_fuel_miles = serializers.FloatField(
        required=False, default=0.0, min_value=0, max_value=500,
        help_text="Fuel already in the tank, in miles of range (0 = empty, 500 = full).",
    )
    corridor_miles = serializers.FloatField(
        required=False, allow_null=True, default=None, min_value=1, max_value=50,
        help_text="Maximum distance of a station from the route (default 10).",
    )


class LatLonSerializer(serializers.Serializer):
    lat = serializers.FloatField()
    lon = serializers.FloatField()


class EndpointSerializer(serializers.Serializer):
    query = serializers.CharField()
    label = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    resolved_by = serializers.ChoiceField(choices=["coordinates", "city_index", "nominatim"])


class SummarySerializer(serializers.Serializer):
    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    fuel_stops = serializers.IntegerField()
    total_gallons = serializers.FloatField()
    total_fuel_cost = serializers.FloatField(help_text="USD spent on fuel for the whole trip.")
    average_price_per_gallon = serializers.FloatField(allow_null=True)


class FuelStopSerializer(serializers.Serializer):
    stop_number = serializers.IntegerField()
    opis_id = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    location = LatLonSerializer()
    route_mile = serializers.FloatField()
    off_route_miles = serializers.FloatField()
    price_per_gallon = serializers.FloatField()
    fuel_on_arrival_miles = serializers.FloatField()
    gallons = serializers.FloatField()
    cost = serializers.FloatField()


class MetaSerializer(serializers.Serializer):
    route_api_calls = serializers.IntegerField()
    geocoding_api_calls = serializers.IntegerField()
    route_cached = serializers.BooleanField()
    elapsed_ms = serializers.FloatField()


class RoutePlanResponseSerializer(serializers.Serializer):
    start = EndpointSerializer()
    finish = EndpointSerializer()
    summary = SummarySerializer()
    assumptions = serializers.DictField()
    fuel_stops = FuelStopSerializer(many=True)
    map = serializers.DictField(help_text="GeoJSON FeatureCollection: route line, start, finish, fuel stops.")
    map_url = serializers.URLField()
    meta = MetaSerializer()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
