"""Route evaluation runner v0.4.0. Local API only; no keys or direct provider calls.
Run only after confirming the backend uses a permitted, no-cost provider.
Synthetic self-tests are not benchmark evidence.
"""
import argparse
import json
import re
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from unittest.mock import patch
import osm_route_metrics as metrics

VERSION = '0.4.0'
ENDPOINT = 'http://127.0.0.1:8000/api/v1/routes/compute'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def validate(cases):
    if not isinstance(cases, list) or not cases or len(cases) > 100:
        raise ValueError('Expected 1-100 planned cases')
    seen = set()
    for c in cases:
        if not isinstance(c, dict) or not isinstance(c.get('case_id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', c['case_id']) or c['case_id'] in seen:
            raise ValueError('Invalid or duplicate case_id')
        seen.add(c['case_id'])
        for key in ('origin', 'destination'):
            p = c.get(key)
            if not isinstance(p, dict) or set(p) != {'lat','lng'}:
                raise ValueError('Expected lat/lng point')
            for name, bound in [('lat',90),('lng',180)]:
                v = p[name]
                if type(v) not in (int,float) or not -bound <= v <= bound:
                    raise ValueError('Invalid coordinate')
        if c.get('travel_mode','DRIVE') != 'DRIVE':
            raise ValueError('Only DRIVE supported by current contract')
        if c.get('expected_status') not in ('available','unavailable','error'):
            raise ValueError('Explicit expected_status required')
    return cases


def fetch(body):
    req = Request(ENDPOINT, data=json.dumps(body).encode(), headers={'Content-Type':'application/json'}, method='POST')
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=10) as r:
        return r.status, json.loads(r.read(2_000_001))


def aliased(payload, snake, camel):
    """Accept both API styles; reject conflicting duplicate fields."""
    if snake in payload and camel in payload:
        if type(payload[snake]) is not type(payload[camel]) or payload[snake] != payload[camel]:
            raise ValueError('Conflicting response aliases')
    return payload.get(camel, payload.get(snake))


def geometry_points(payload, encoded, precision, provider):
    """Normalize explicit geometry to GeoJSON longitude/latitude order."""
    g = payload.get('geometry')
    if isinstance(g, dict):
        if g.get('type') != 'LineString' or g.get('coordinates') is None:
            raise ValueError('Invalid GeoJSON geometry')
        return g['coordinates']
    if isinstance(g, list):
        if provider != 'osrm':
            raise ValueError('Unknown array coordinate order')
        # Current OSRM backend algorithm.py emits [latitude, longitude].
        if any(not isinstance(p, list) or len(p) != 2 for p in g):
            raise ValueError('Invalid OSRM coordinate pair')
        return [[p[1], p[0]] for p in g]
    if g is not None:
        raise ValueError('Invalid geometry representation')
    if encoded is not None and precision is not None:
        return metrics.decode_polyline(encoded, precision)
    return None


def observe(case, precision, expected_provider):
    body = {k:case[k] for k in ('origin','destination')}
    body['travel_mode'] = case.get('travel_mode','DRIVE')
    row = dict(case_id=case['case_id'], input=body, expected_status=case['expected_status'], expected_provider=expected_provider, timestamp_utc=datetime.now(timezone.utc).isoformat(), http_status=None,status=None,latency_ms=None,distance_meters=None,duration_seconds=None,geometry_valid=None,fallback_observed=None,error_type=None,provider=None,warning_present=None,geometry=None)
    start = time.perf_counter()
    try:
        row['http_status'], p = fetch(body)
        if not isinstance(p,dict) or p.get('status') not in ('available','unavailable','error'):
            row['error_type']='invalid_schema'
        else:
            row['status']=p['status']
            provider=p.get('provider')
            row['provider']=provider if provider in (expected_provider,'google_routes','osrm','valhalla','graphhopper','osm','local','haversine') else None
            row['warning_present']=bool(p.get('warning'))
            if row['http_status'] != 200: row['error_type']='http_error'
            elif provider != expected_provider: row['error_type']='unexpected_provider'
            elif p['status']=='error': row['error_type']='provider_error'
            for snake, camel in (('distance_meters', 'distanceMeters'),
                                 ('duration_seconds', 'durationSeconds')):
                try:
                    v = aliased(p, snake, camel)
                    if metrics.nonnegative(v):
                        row[snake] = v
                    elif v is not None:
                        row['error_type'] = row['error_type'] or 'invalid_schema'
                except (ValueError, OverflowError):
                    row['error_type'] = row['error_type'] or 'invalid_schema'
            if p['status'] == 'available':
                try:
                    encoded = aliased(p, 'encoded_polyline', 'encodedPolyline')
                except ValueError:
                    row['error_type'] = row['error_type'] or 'invalid_schema'
                    row['geometry_valid'] = False
                else:
                    try:
                        points = geometry_points(p, encoded, precision, provider)
                        if points is not None:
                            row['geometry_valid'] = metrics.valid_geometry(points)
                            if row['geometry_valid']:
                                row['geometry'] = {'type': 'LineString', 'coordinates': points}
                    except (ValueError, TypeError, OverflowError):
                        row['geometry_valid'] = False
    except HTTPError as e:
        row['http_status']=e.code; row['error_type']='http_error'
    except TimeoutError: row['error_type']='timeout'
    except URLError as e: row['error_type']='timeout' if isinstance(e.reason,TimeoutError) else 'connection_error'
    except (ValueError,UnicodeError): row['error_type']='invalid_json'
    except OSError: row['error_type']='connection_error'
    finally: row['latency_ms']=round((time.perf_counter()-start)*1000,3)
    row['expected_match']=row['http_status']==200 and row['status']==case['expected_status'] and row['provider']==expected_provider and row['error_type'] in (None,'provider_error')
    return row


def run(cases, precision, provider):
    rows=[]
    for i,c in enumerate(validate(cases)):
        if i: time.sleep(1)
        rows.append(observe(c,precision,provider))
    return rows,metrics.summarize(rows)


def sample():
    return dict(case_id='SYNTHETIC-1',origin={'lat':10.77,'lng':106.69},destination={'lat':10.76,'lng':106.68},expected_status='available')

class Tests(unittest.TestCase):
    def test_available(self):
        with patch(__name__+'.fetch',return_value=(200,dict(status='available',provider='osrm',distance_meters=100,duration_seconds=20,geometry={'type':'LineString','coordinates':[[106.69,10.77],[106.68,10.76]]}))):
            r=observe(sample(),None,'osrm'); self.assertTrue(r['geometry_valid']); self.assertTrue(r['expected_match']); self.assertIsNone(r['fallback_observed']); self.assertEqual(metrics.summarize([r])['route_success_rate']['percent'],100)
    def test_unavailable(self):
        with patch(__name__+'.fetch',return_value=(200,dict(status='unavailable',provider='osrm'))):
            r=observe(sample(),None,'osrm'); self.assertIsNone(r['fallback_observed']); self.assertFalse(r['expected_match'])
    def test_timeout(self):
        with patch(__name__+'.fetch',side_effect=TimeoutError): self.assertEqual(observe(sample(),None,'osrm')['error_type'],'timeout')
    def test_bad_schema(self):
        with patch(__name__+'.fetch',return_value=(200,[])): self.assertEqual(observe(sample(),None,'osrm')['error_type'],'invalid_schema')
    def test_wrong_provider(self):
        with patch(__name__+'.fetch',return_value=(200,dict(status='available',provider='google_routes'))): self.assertEqual(observe(sample(),None,'osrm')['error_type'],'unexpected_provider')
    def test_duplicate(self):
        with self.assertRaises(ValueError): validate([sample(),sample()])
    def test_invalid_coord(self):
        c=sample(); c['origin']['lat']=True
        with self.assertRaises(ValueError): validate([c])
    def test_bad_geometry(self):
        with patch(__name__+'.fetch',return_value=(200,dict(status='available',provider='osrm',encoded_polyline='_'))): self.assertFalse(observe(sample(),5,'osrm')['geometry_valid'])
    def test_unknown_precision(self):
        with patch(__name__+'.fetch',return_value=(200,dict(status='available',provider='osrm',encoded_polyline='abc'))): self.assertIsNone(observe(sample(),None,'osrm')['geometry_valid'])

    def test_camel_case_osrm_array(self):
        payload = dict(status='available', provider='osrm', distanceMeters=680,
                       durationSeconds=60, geometry=[[10.77,106.69],[10.76,106.68]])
        with patch(__name__+'.fetch', return_value=(200,payload)):
            r = observe(sample(),None,'osrm')
        self.assertEqual(r['distance_meters'],680)
        self.assertEqual(r['duration_seconds'],60)
        self.assertTrue(r['geometry_valid'])
        self.assertEqual(r['geometry']['coordinates'],[[106.69,10.77],[106.68,10.76]])
        self.assertIsNone(r['fallback_observed'])
        summary = metrics.summarize([r])
        self.assertEqual(summary['route_distance_presence']['percent'],100)
        self.assertEqual(summary['route_duration_presence']['percent'],100)
        self.assertEqual(summary['valid_route_geometry_per_attempt']['percent'],100)

    def test_camel_case_polyline(self):
        payload = dict(status='available',provider='osrm',distanceMeters=100,
                       durationSeconds=20,encodedPolyline='_p~iF~ps|U_ulLnnqC_mqNvxq`@')
        with patch(__name__+'.fetch',return_value=(200,payload)):
            r=observe(sample(),5,'osrm')
        self.assertTrue(r['geometry_valid'])
        self.assertEqual(r['geometry']['coordinates'][0],[-120.2,38.5])

    def test_invalid_osrm_array_not_hidden_by_polyline(self):
        payload = dict(status='available',provider='osrm',geometry=[[106.69,10.77],[106.68,10.76]],
                       encodedPolyline='_p~iF~ps|U_ulLnnqC_mqNvxq`@')
        with patch(__name__+'.fetch',return_value=(200,payload)):
            r=observe(sample(),5,'osrm')
        self.assertFalse(r['geometry_valid'])

    def test_conflicting_aliases(self):
        payload = dict(status='available',provider='osrm',distanceMeters=680,distance_meters=640)
        with patch(__name__+'.fetch',return_value=(200,payload)):
            r=observe(sample(),None,'osrm')
        self.assertEqual(r['error_type'],'invalid_schema')
        self.assertIsNone(r['distance_meters'])
        self.assertFalse(r['expected_match'])

    def test_null_camel_case_fields_unavailable(self):
        payload = dict(status='unavailable',provider='osrm',distanceMeters=None,
                       durationSeconds=None,encodedPolyline=None,geometry=None)
        case = sample(); case['expected_status']='unavailable'
        with patch(__name__+'.fetch',return_value=(200,payload)):
            r=observe(case,None,'osrm')
        self.assertTrue(r['expected_match'])
        self.assertIsNone(r['distance_meters'])
        self.assertIsNone(r['geometry_valid'])
        self.assertIsNone(r['fallback_observed'])

    def test_array_unknown_provider_order(self):
        payload = dict(status='available',provider='valhalla',geometry=[[10.77,106.69],[10.76,106.68]])
        with patch(__name__+'.fetch',return_value=(200,payload)):
            r=observe(sample(),None,'valhalla')
        self.assertFalse(r['geometry_valid'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True); g.add_argument('--self-test',action='store_true'); g.add_argument('--cases',type=Path)
    p.add_argument('--output-dir',type=Path); p.add_argument('--provider',choices=['osrm','valhalla','graphhopper','osm']); p.add_argument('--precision',type=int,choices=[5,6]); p.add_argument('--confirm-no-cost-backend',action='store_true')
    a=p.parse_args()
    if a.self_test: return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful() else 1
    if not (a.output_dir and a.provider and a.confirm_no_cost_backend): p.error('Live run requires output-dir, provider, and explicit no-cost backend confirmation')
    try:
        cases=validate(json.loads(a.cases.read_text(encoding='utf-8-sig')))
        a.output_dir.mkdir(parents=True,exist_ok=False)
        rows,summary=run(cases,a.precision,a.provider)
        summary.update(runner_version=VERSION,expected_provider=a.provider,polyline_precision=a.precision,expected_matches=sum(r['expected_match'] for r in rows))
        for name,data in [('raw_results.json',rows),('summary.json',summary)]:
            with (a.output_dir/name).open('x',encoding='utf-8') as f: json.dump(data,f,indent=2,allow_nan=False); f.write('\n')
        print('Recorded',len(rows),'attempts; inspect summary and failures. Not a UI fallback test.')
    except (OSError,ValueError,TypeError) as e: p.exit(2,'Run/input/output error: '+type(e).__name__+'\n')
    return 0

if __name__=='__main__': raise SystemExit(main())
