
import os
import sqlite3
import time

import httpx

from app.data.contracts import AreaMode, GeoPoint, SearchArea, SearchContext, SearchMode
from app.data.database import SCHEMA_PATH
from app.data.seed_db import seed_database
from app.features.recommendation.google_places_provider import GooglePlacesCandidateProvider
from app.features.recommendation.provider import LocalDatabaseCandidateProvider
from app.features.routes.google_routes_provider import GoogleRoutesProvider
from app.features.routes.schemas import RouteRequest

QUERIES = [
    'phở', 'bún bò', 'cơm tấm', 'bún riêu',
    'bánh mì', 'hủ tiếu', 'mì quảng', 'cơm gà',
    'món chay', 'lẩu', 'gỏi cuốn', 'bún thịt nướng',
]

CENTER = GeoPoint(lat=10.7693, lng=106.6992)
requests_sent = {'places': 0, 'routes': 0}
field_masks = set()


def context(query):
    return SearchContext(
        mode=SearchMode.DIRECT,
        query=query,
        search_center=CENTER,
        search_area=SearchArea(mode=AreaMode.CIRCLE, radius_km=5),
    )


def places_response(request):
    requests_sent['places'] += 1
    field_masks.add(request.headers.get('X-Goog-FieldMask', ''))

    return httpx.Response(200, json={
        'places': [
            {
                'id': f'place-{requests_sent["places"]}-1',
                'displayName': {'text': 'Quán A'},
                'formattedAddress': 'TP.HCM',
                'location': {'latitude': 10.77, 'longitude': 106.70},
                'rating': 4.5,
                'userRatingCount': 30,
                'currentOpeningHours': {'openNow': True},
                'websiteUri': 'https://example.com',
            },
            {
                'id': f'place-{requests_sent["places"]}-2',
                'displayName': {'text': 'Quán B'},
                'location': {'latitude': 10.78, 'longitude': 106.71},
            },
        ],
    })


def routes_response(request):
    index = requests_sent['routes']
    requests_sent['routes'] += 1

    if index in (7, 8):
        return httpx.Response(200, json={'routes': []})

    if index == 9:
        return httpx.Response(503, json={'error': 'synthetic'})

    return httpx.Response(200, json={
        'routes': [
            {
                'distanceMeters': 1500 + index * 200,
                'duration': f'{300 + index * 40}s',
                'polyline': {'encodedPolyline': 'synthetic'},
            },
        ],
    })


def main():
    local_connection = None

    try:
        try:
            local_connection = sqlite3.connect(':memory:')
            local_connection.row_factory = sqlite3.Row
            local_connection.execute('PRAGMA foreign_keys = ON')
            local_connection.executescript(
                SCHEMA_PATH.read_text(encoding='utf-8')
            )
            seed_database(local_connection)
            local_provider = LocalDatabaseCandidateProvider(
                connection=local_connection
            )
        except (FileNotFoundError, sqlite3.Error) as exc:
            print(f'Local seed unavailable: {exc}')
            local_provider = None

        with httpx.Client(
            transport=httpx.MockTransport(places_response)
        ) as client:
            google_provider = GooglePlacesCandidateProvider(
                api_key='MOCK_ONLY',
                client=client,
            )

            print('PLACES | query | local raw | mock Google | rating% | website% | ms')

            for query in QUERIES:
                ctx = context(query)

                local_count = (
                    len(local_provider.fetch_candidates(ctx).candidates)
                    if local_provider else 'N/A'
                )

                started = time.perf_counter()
                candidates = google_provider.fetch_candidates(ctx).candidates
                elapsed = (time.perf_counter() - started) * 1000

                count = len(candidates)
                rating_rate = (
                    sum(c.rating is not None for c in candidates) / count * 100
                    if count else 0
                )
                website_rate = (
                    sum(c.source.url is not None for c in candidates) / count * 100
                    if count else 0
                )

                print(
                    f'{query} | {local_count} | {count} | '
                    f'{rating_rate:.0f}% | {website_rate:.0f}% | {elapsed:.2f}'
                )
    finally:
        if local_connection is not None:
            local_connection.close()

    old_flag = os.environ.get('ENABLE_GOOGLE_ROUTES')
    os.environ['ENABLE_GOOGLE_ROUTES'] = 'true'

    try:
        with httpx.Client(
            transport=httpx.MockTransport(routes_response)
        ) as client:
            routes_provider = GoogleRoutesProvider(
                api_key='MOCK_ONLY',
                client=client,
            )

            statuses = []
            print('ROUTES | pair | status | distance | duration | ms')

            for i in range(10):
                destination = GeoPoint(
                    lat=10.775 + i * 0.001,
                    lng=106.705 + i * 0.001,
                )

                started = time.perf_counter()
                result = routes_provider.compute_route(
                    RouteRequest(origin=CENTER, destination=destination)
                )
                elapsed = (time.perf_counter() - started) * 1000

                statuses.append(result.status)

                print(
                    f'{i + 1} | {result.status} | '
                    f'{result.distance_meters} | '
                    f'{result.duration_seconds} | {elapsed:.2f}'
                )
    finally:
        if old_flag is None:
            os.environ.pop('ENABLE_GOOGLE_ROUTES', None)
        else:
            os.environ['ENABLE_GOOGLE_ROUTES'] = old_flag

    print(
        f'SUMMARY | Places requests: {requests_sent["places"]} | '
        f'Routes requests: {requests_sent["routes"]}'
    )

    print(
        f'ROUTES | Available: {statuses.count("available")} | '
        f'Unavailable: {statuses.count("unavailable")} | '
        f'Error: {statuses.count("error")}'
    )

    print(f'FIELD MASKS | {sorted(field_masks)}')
    print('OFFLINE MOCK ONLY. Not live Google coverage, latency or quota.')


if __name__ == '__main__':
    main()
