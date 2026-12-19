"""Import the fuel-price CSV and attach coordinates to every truck stop.

    python manage.py load_fuel_stations data/fuel-prices-for-be-assessment.csv

The file has no coordinates, so each stop is placed at its city's coordinate
from the offline US city index. Done once, at import time, so the API never
geocodes stations at request time.
"""
import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.models import FuelStation
from routing.services.geo import lookup_city, normalize_state
from routing.services.stations import clear_station_cache


def _pick(row: dict, *names: str) -> str:
    lowered = {k.strip().lower(): v for k, v in row.items() if k}
    for name in names:
        if name in lowered:
            return (lowered[name] or "").strip()
    return ""


class Command(BaseCommand):
    help = "Load truck-stop fuel prices from CSV into the database."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", nargs="?", default=str(settings.FUEL_DATA_FILE))

    def handle(self, csv_path, **options):
        path = Path(csv_path)
        if not path.exists():
            raise CommandError(f"File not found: {path}")

        best: dict[int, dict] = {}
        rows = unmatched = outside_usa = bad = 0
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                rows += 1
                try:
                    opis_id = int(_pick(row, "opis truckstop id", "opis_truckstop_id", "id"))
                    price = Decimal(_pick(row, "retail price", "retail_price", "price"))
                except (ValueError, InvalidOperation):
                    bad += 1
                    continue
                city = _pick(row, "city")
                state = normalize_state(_pick(row, "state"))
                if not state:  # e.g. Canadian provinces: the API only routes within the USA
                    outside_usa += 1
                    continue
                coords = lookup_city(city, state or "")
                if not coords:
                    unmatched += 1
                    continue
                # The file lists some stops more than once (different racks);
                # keep the cheapest price a driver could get there.
                if opis_id in best and best[opis_id]["price"] <= price:
                    continue
                rack = _pick(row, "rack id", "rack_id")
                best[opis_id] = dict(
                    opis_id=opis_id,
                    name=_pick(row, "truckstop name", "truckstop_name", "name"),
                    address=_pick(row, "address"),
                    city=city.title(),
                    state=state,
                    rack_id=int(rack) if rack.isdigit() else None,
                    price=price,
                    latitude=coords[0],
                    longitude=coords[1],
                )

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create([FuelStation(**v) for v in best.values()], batch_size=2000)
        clear_station_cache()

        self.stdout.write(self.style.SUCCESS(
            f"Rows read: {rows} | stations loaded: {len(best)} | "
            f"outside USA (skipped): {outside_usa} | US city not found: {unmatched} | invalid rows: {bad}"
        ))
