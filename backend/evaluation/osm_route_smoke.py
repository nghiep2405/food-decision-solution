"""Disabled-provider baseline smoke check, not an OSM benchmark.
Uses only the Python standard library; never reads API keys.
"""
import argparse
import json
import time
import unittest
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ENDPOINT = 'http://127.0.0.1:8000/api/v1/routes/compute'
CASE = {
    'origin': {'lat': 10.775, 'lng': 106.695},
    'destination': {'lat': 10.755, 'lng': 106.665},
    'travel_mode': 'DRIVE',
}
EXPECTED_WARNING = 'Google Routes is disabled or not configured.'


def evaluate(http_status, payload):
    if not isinstance(payload, dict):
        payload = {}
    checks = {
        'http_200': http_status == 200,
        'status_unavailable': payload.get('status') == 'unavailable',
        'provider_google_routes': payload.get('provider') == 'google_routes',
        'travel_mode_drive': payload.get('travel_mode') == 'DRIVE',
        'route_fields_explicitly_null': all(
            key in payload and payload[key] is None
            for key in ('distance_meters', 'duration_seconds', 'encoded_polyline')
        ),
        'disabled_warning_matches': payload.get('warning') == EXPECTED_WARNING,
    }
    return checks


def smoke():
    request = Request(ENDPOINT, data=json.dumps(CASE).encode('utf-8'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    started = time.perf_counter()
    http_status = None
    payload = None
    error = None
    try:
        with urlopen(request, timeout=10) as response:
            http_status = response.status
            payload = json.load(response)
    except HTTPError as exc:
        http_status = exc.code
        error = 'HTTPError'
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        error = type(exc).__name__
    latency = round((time.perf_counter() - started) * 1000, 3)
    checks = evaluate(http_status, payload)
    # Only report known categorical values and null/presence indicators.
    # Do not dump arbitrary provider responses or exception messages.
    actual = payload if isinstance(payload, dict) else {}
    result = {
        'case_id': 'BASELINE-DISABLED-001',
        'kind': 'disabled_provider_smoke_not_official_osm_evaluation',
        'timestamp_utc': datetime.now(timezone.utc).isoformat(),
        'endpoint': ENDPOINT,
        'input': CASE,
        'input_note': 'Illustrative coordinates only; not verified restaurant data.',
        'expected': {'http_status': 200, 'status': 'unavailable',
                     'provider': 'google_routes', 'route_fields': None,
                     'warning': EXPECTED_WARNING},
        'actual': {'http_status': http_status,
                   'status': actual.get('status') if actual.get('status') in ('available', 'unavailable', 'error') else None,
                   'provider_is_google_routes': actual.get('provider') == 'google_routes',
                   'warning_matches': actual.get('warning') == EXPECTED_WARNING,
                   'distance_present': actual.get('distance_meters') is not None,
                   'duration_present': actual.get('duration_seconds') is not None,
                   'geometry_present': actual.get('encoded_polyline') is not None},
        'latency_ms': latency,
        'error_type': error,
        'checks': checks,
        'passed': error is None and all(checks.values()),
        'fallback_observed': None,
        'geometry_validity': None,
        'limitations': ['Does not measure frontend fallback.',
                        'Does not verify an OSM route or geometry.',
                        'One smoke request cannot establish benchmark statistics.'],
    }
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0 if result['passed'] else 1


class SmokeLogicTests(unittest.TestCase):
    def setUp(self):
        self.valid = {'status': 'unavailable', 'provider': 'google_routes',
                      'travel_mode': 'DRIVE', 'distance_meters': None,
                      'duration_seconds': None, 'encoded_polyline': None,
                      'warning': EXPECTED_WARNING}

    def test_expected_disabled_response(self):
        self.assertTrue(all(evaluate(200, self.valid).values()))

    def test_http_failure(self):
        self.assertFalse(evaluate(503, self.valid)['http_200'])

    def test_missing_route_field(self):
        del self.valid['encoded_polyline']
        self.assertFalse(evaluate(200, self.valid)['route_fields_explicitly_null'])

    def test_unexpected_available(self):
        self.valid['status'] = 'available'
        self.assertFalse(evaluate(200, self.valid)['status_unavailable'])

    def test_invalid_payload(self):
        self.assertFalse(all(evaluate(200, []).values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--self-test', action='store_true', help='Offline synthetic checks; no HTTP')
    modes.add_argument('--smoke', action='store_true', help='One localhost request; run only with Google routes disabled')
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(SmokeLogicTests)
        return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1
    return smoke()


if __name__ == '__main__':
    raise SystemExit(main())
