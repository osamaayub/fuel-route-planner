"""Live demo: call the running API for real US trips and record what it returns.

    python manage.py runserver &       # in another shell
    python scripts/live_demo.py        # writes docs/demo/*.json and prints a summary

Each trip is requested twice: the first request makes exactly one OSRM call,
the repeat is served from the route cache (zero calls).
"""
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "demo"
TRIPS = [
    ("Chicago, IL", "Los Angeles, CA"),
    ("New York, NY", "Miami, FL"),
    ("Seattle, WA", "Boston, MA"),
    ("Dallas, TX", "Houston, TX"),
]


def call(start, finish):
    query = urllib.parse.urlencode({"start": start, "finish": finish})
    t0 = time.perf_counter()
    with urllib.request.urlopen(f"{BASE}/api/route/?{query}", timeout=120) as resp:
        body = json.load(resp)
    return body, (time.perf_counter() - t0) * 1000


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for start, finish in TRIPS:
        first, first_ms = call(start, finish)
        again, again_ms = call(start, finish)
        slug = f"{start.split(',')[0]}_to_{finish.split(',')[0]}".lower().replace(" ", "_")
        (OUT / f"{slug}.json").write_text(json.dumps(first, indent=2))
        s, m = first["summary"], first["meta"]
        gaps = [b - a for a, b in zip([0] + [x["route_mile"] for x in first["fuel_stops"]],
                                      [x["route_mile"] for x in first["fuel_stops"]] + [s["distance_miles"]])]
        rows.append({
            "trip": f"{start} -> {finish}",
            "distance_miles": s["distance_miles"],
            "fuel_stops": s["fuel_stops"],
            "total_gallons": s["total_gallons"],
            "total_fuel_cost": s["total_fuel_cost"],
            "avg_price": s["average_price_per_gallon"],
            "longest_leg_miles": round(max(gaps), 1),
            "stations_considered": first["assumptions"]["stations_considered"],
            "first_call": {"route_api_calls": m["route_api_calls"], "server_ms": m["elapsed_ms"], "total_ms": round(first_ms, 1)},
            "repeat_call": {"route_api_calls": again["meta"]["route_api_calls"], "server_ms": again["meta"]["elapsed_ms"], "total_ms": round(again_ms, 1)},
            "stops": [f'{x["name"]} ({x["city"]}, {x["state"]}) mile {x["route_mile"]} ${x["price_per_gallon"]} x {x["gallons"]} gal = ${x["cost"]}' for x in first["fuel_stops"]],
        })
    (OUT / "summary.json").write_text(json.dumps(rows, indent=2))
    for r in rows:
        print(f'{r["trip"]}: {r["distance_miles"]} mi, {r["fuel_stops"]} stops, ${r["total_fuel_cost"]}, '
              f'longest leg {r["longest_leg_miles"]} mi | calls {r["first_call"]["route_api_calls"]}->{r["repeat_call"]["route_api_calls"]} | '
              f'{r["first_call"]["total_ms"]} ms -> {r["repeat_call"]["total_ms"]} ms')


if __name__ == "__main__":
    main()
