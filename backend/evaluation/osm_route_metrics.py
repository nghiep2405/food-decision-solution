"""Offline route evaluation metrics. No network, keys, or project imports.
Input: JSON array of normalized observations, one per planned attempt.
Unknown geometry/fallback must be null, not false. No sample is live evidence.
"""
import argparse
import json
import math
import statistics
import unittest
from collections import Counter
from pathlib import Path

VERSION = '0.2.0'


def nonnegative(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def valid_geometry(coordinates):
    """Structural check for GeoJSON LineString coordinates [longitude, latitude].
    Does not validate road connectivity or proximity to intended endpoints.
    """
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return False
    points = []
    for p in coordinates:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            return False
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in p):
            return False
        if not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90):
            return False
        points.append(tuple(p))
    return len(set(points)) >= 2


def decode_polyline(encoded, precision):
    """Decode an explicitly specified polyline precision into GeoJSON order."""
    if not isinstance(encoded, str) or not encoded or precision not in (5, 6):
        raise ValueError('Invalid polyline or unsupported precision')
    i = 0
    lat = lng = 0
    points = []
    def read_delta():
        nonlocal i
        result = shift = 0
        while True:
            if i >= len(encoded) or shift > 35:
                raise ValueError('Truncated or oversized polyline')
            b = ord(encoded[i]) - 63
            i += 1
            if not 0 <= b <= 63:
                raise ValueError('Invalid polyline character')
            result |= (b & 31) << shift
            if b < 32:
                return ~(result >> 1) if result & 1 else result >> 1
            shift += 5
    while i < len(encoded):
        lat += read_delta()
        lng += read_delta()
        points.append([lng / 10**precision, lat / 10**precision])
    return points


def ratio(n, d):
    return {'count': n, 'denominator': d, 'percent': round(100*n/d, 3) if d else None}


def summarize(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError('Expected a nonempty JSON array of observations')
    seen = set()
    statuses = Counter()
    errors = Counter()
    latency = []
    available = distance = duration = geom_true = geom_known = fb_true = fb_known = 0
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError('Observation must be an object')
        case = r.get('case_id')
        if not isinstance(case, str) or not case.strip() or case in seen:
            raise ValueError('case_id must be a nonempty unique attempt ID')
        seen.add(case)
        required = {'http_status','status','latency_ms','distance_meters','duration_seconds','geometry_valid','fallback_observed','error_type'}
        if required - r.keys():
            raise ValueError(f'Missing fields for {case}: {sorted(required-r.keys())}')
        http = r['http_status']
        if http is not None and (type(http) is not int or not 100 <= http <= 599):
            raise ValueError('Invalid HTTP status')
        status = r['status']
        if status not in ('available','unavailable','error',None):
            raise ValueError('Unknown route status; normalize explicitly first')
        for key in ('latency_ms','distance_meters','duration_seconds'):
            if r[key] is not None and not nonnegative(r[key]):
                raise ValueError(f'Invalid {key}')
        for key in ('geometry_valid','fallback_observed'):
            if r[key] is not None and type(r[key]) is not bool:
                raise ValueError(f'{key} must be true, false or null')
        error = r['error_type']
        if error is not None and (not isinstance(error, str) or not error.strip()):
            raise ValueError('error_type must be a sanitized category or null')
        if error:
            errors[error] += 1
        ok = http == 200 and status == 'available' and error is None
        statuses['available' if ok else 'unavailable' if http == 200 and status == 'unavailable' and error is None else 'error'] += 1
        available += ok
        distance += ok and nonnegative(r['distance_meters'])
        duration += ok and nonnegative(r['duration_seconds'])
        if r['latency_ms'] is not None:
            latency.append(r['latency_ms'])
        if ok and r['geometry_valid'] is not None:
            geom_known += 1
            geom_true += r['geometry_valid']
        if r['fallback_observed'] is not None:
            fb_known += 1
            fb_true += r['fallback_observed']
    n = len(rows)
    ordered = sorted(latency)
    return {
        'tool_version': VERSION,
        'attempts': n,
        'status_counts': dict(statuses),
        'error_categories': dict(errors),
        'route_success_rate': ratio(available,n),
        'route_distance_presence': ratio(distance,n),
        'route_duration_presence': ratio(duration,n),
        'geometry_validity_among_assessed_available': ratio(geom_true,geom_known),
        'geometry_assessment_coverage_among_available': ratio(geom_known,available),
        'valid_route_geometry_per_attempt': ratio(geom_true,n),
        'fallback_rate_among_observed': ratio(fb_true,fb_known),
        'fallback_observation_coverage': ratio(fb_known,n),
        'fallback_rate_all_attempts': ratio(fb_true,n) if fb_known == n else None,
        'latency': {'count':len(ordered),'attempts':n,
                    'mean_ms':round(statistics.mean(ordered),3) if ordered else None,
                    'p95_ms':round(ordered[math.ceil(.95*len(ordered))-1],3) if ordered else None,
                    'p95_method':'nearest_rank'},
        'limitations': ['Presence metrics count successful route fields, not Haversine estimates.',
                        'Geometry validity requires a separate observed structural check; does not prove road accuracy.',
                        'Fallback must be observed separately; unavailable alone does not prove fallback.',
                        'All planned attempts including errors must appear exactly once.'],
    }


def example(case, **changes):
    # Internal synthetic unit-test record only.
    r = dict(case_id=case,http_status=200,status='available',latency_ms=10,
             distance_meters=100,duration_seconds=20,geometry_valid=True,
             fallback_observed=False,error_type=None)
    r.update(changes)
    return r


class Tests(unittest.TestCase):
    def test_all_success(self):
        s=summarize([example('a')]); self.assertEqual(s['route_success_rate']['percent'],100)
    def test_failure_denominator(self):
        s=summarize([example('a'),example('b',http_status=None,status=None,error_type='timeout',geometry_valid=None,fallback_observed=None)])
        self.assertEqual(s['route_success_rate']['percent'],50)
        self.assertEqual(s['route_distance_presence']['percent'],50)
        self.assertIsNone(s['fallback_rate_all_attempts'])
    def test_no_geometry_observation(self):
        s=summarize([example('a',geometry_valid=None)]); self.assertIsNone(s['geometry_validity_among_assessed_available']['percent'])
    def test_unavailable_not_fallback(self):
        s=summarize([example('a',status='unavailable',fallback_observed=None)]); self.assertEqual(s['route_success_rate']['count'],0); self.assertIsNone(s['fallback_rate_all_attempts'])
    def test_p95(self):
        s=summarize([example(str(i),latency_ms=i) for i in range(1,21)]); self.assertEqual(s['latency']['p95_ms'],19)
    def test_duplicates(self):
        with self.assertRaises(ValueError): summarize([example('a'),example('a')])
    def test_bad_metric(self):
        with self.assertRaises(ValueError): summarize([example('a',latency_ms=-1)])
    def test_geojson(self):
        self.assertTrue(valid_geometry([[106.7,10.7],[106.71,10.71]])); self.assertFalse(valid_geometry([[10,106],[11,107]])); self.assertFalse(valid_geometry([[1,2],[1,2]]))
    def test_polyline(self):
        points=decode_polyline('_p~iF~ps|U_ulLnnqC_mqNvxq`@',5); self.assertEqual(points[0],[-120.2,38.5]); self.assertTrue(valid_geometry(points))
    def test_invalid_polyline(self):
        with self.assertRaises(ValueError): decode_polyline('_',5)
    def test_empty(self):
        with self.assertRaises(ValueError): summarize([])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--self-test',action='store_true')
    g.add_argument('--input',type=Path,help='Normalized observation JSON array')
    p.add_argument('--output',type=Path,help='New summary file; never overwrites')
    args=p.parse_args()
    if args.self_test:
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
        return 0 if result.wasSuccessful() else 1
    try:
        data=json.loads(args.input.read_text(encoding='utf-8-sig'))
        result=json.dumps(summarize(data),ensure_ascii=True,indent=2,allow_nan=False)+'\n'
        if args.output:
            with args.output.open('x',encoding='utf-8') as f: f.write(result)
        else: print(result,end='')
    except (OSError,ValueError,TypeError) as exc:
        p.exit(2,f'Input/output error: {exc}\n')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
