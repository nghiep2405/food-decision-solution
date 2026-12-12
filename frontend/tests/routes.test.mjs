// frontend/tests/routes.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildRouteDisplayState,
  formatDistanceLabel,
  formatDurationLabel,
  normalizeRouteResponse,
} from '../src/features/routes/algorithm.js';

test('formatDistanceLabel formats meters under 1km and km above 1km', () => {
  assert.equal(formatDistanceLabel(0.45), '450 m');
  assert.equal(formatDistanceLabel(1.85), '1,85 km');
});

test('formatDurationLabel formats rounded minutes', () => {
  assert.equal(formatDurationLabel(45), '1 phút');
  assert.equal(formatDurationLabel(310), '6 phút');
});

test('normalizeRouteResponse returns polyline geometry when available', () => {
  const normalized = normalizeRouteResponse({
    status: 'available',
    distance_meters: 1850,
    duration_seconds: 310,
    geometry: [
      [10.7628, 106.6825],
      [10.768, 106.688],
      [10.7714689, 106.692371],
    ],
    travel_mode: 'DRIVE',
  });

  assert.equal(normalized.status, 'available');
  assert.equal(normalized.geometry.length, 3);
  assert.equal(normalized.distanceMeters, 1850);
  assert.equal(normalized.durationSeconds, 310);
});

test('buildRouteDisplayState returns polyline when available and haversine text when unavailable', () => {
  const origin = { lat: 10.7628, lng: 106.6825 };
  const dest1 = { lat: 10.7714689, lng: 106.692371 };
  const dest2 = { lat: 10.7531396, lng: 106.6697152 };

  const state1 = buildRouteDisplayState(origin, dest1, {
    status: 'available',
    distance_meters: 1850,
    duration_seconds: 310,
    geometry: [
      [10.7628, 106.6825],
      [10.768, 106.688],
      [10.7714689, 106.692371],
    ],
    travel_mode: 'DRIVE',
  });

  assert.equal(state1.mode, 'polyline');
  assert.equal(state1.geometry.length, 3);
  assert.match(state1.statusText, /1,85 km/);
  assert.match(state1.statusText, /6 phút/);

  const state2 = buildRouteDisplayState(origin, dest2, {
    status: 'unavailable',
    distance_meters: null,
    duration_seconds: null,
    geometry: null,
  });

  assert.equal(state2.mode, 'haversine_text');
  assert.equal(state2.geometry, null);
  assert.match(state2.statusText, /Khoảng cách ước tính/);
});