import test from 'node:test';
import assert from 'node:assert/strict';

import { computeRestaurantRoute } from './routes-api.js';

const origin = { lat: 10.7626, lng: 106.6823 };
const destination = { lat: 10.7731, lng: 106.6980 };

async function withMockResponse(payload, callback, status = 200) {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const requests = [];

  globalThis.window = {
    setTimeout,
    clearTimeout,
  };

  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return new Response(JSON.stringify(payload), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  try {
    await callback(requests);
  } finally {
    globalThis.fetch = originalFetch;

    if (originalWindow === undefined) {
      delete globalThis.window;
    } else {
      globalThis.window = originalWindow;
    }
  }
}

test('OSRM Routes sends valid coordinates using POST and returns decoded geometry', async () => {
  const mockGeometry = [
    [10.7626, 106.6823],
    [10.7685, 106.6901],
    [10.7731, 106.6980],
  ];

  await withMockResponse(
    {
      status: 'available',
      distance_meters: 2450,
      duration_seconds: 420,
      geometry: mockGeometry,
      travel_mode: 'DRIVE',
    },
    async (requests) => {
      const result = await computeRestaurantRoute(
        origin,
        destination,
      );

      assert.equal(requests.length, 1);
      assert.ok(requests[0].url.endsWith('/api/v1/routes/compute'));
      assert.equal(requests[0].options.method, 'POST');

      const body = JSON.parse(requests[0].options.body);

      assert.deepEqual(body.origin, origin);
      assert.deepEqual(body.destination, destination);
      assert.equal(body.travel_mode, 'DRIVE');

      assert.equal(result.status, 'available');
      assert.equal(result.distance_meters, 2450);
      assert.equal(result.duration_seconds, 420);
      assert.deepEqual(result.geometry, mockGeometry);
    },
  );
});

test('OSRM Routes handles unavailable status', async () => {
  await withMockResponse(
    {
      status: 'unavailable',
      distance_meters: null,
      duration_seconds: null,
      geometry: null,
      travel_mode: 'DRIVE',
    },
    async () => {
      const result = await computeRestaurantRoute(
        origin,
        destination,
      );

      assert.equal(result.status, 'unavailable');
      assert.equal(result.geometry, null);
    },
  );
});

test('OSRM Routes handles error status', async () => {
  await withMockResponse(
    {
      status: 'error',
      distance_meters: null,
      duration_seconds: null,
      geometry: null,
      travel_mode: 'DRIVE',
    },
    async () => {
      const result = await computeRestaurantRoute(
        origin,
        destination,
      );

      assert.equal(result.status, 'error');
      assert.equal(result.geometry, null);
    },
  );
});

test('OSRM Routes rejects invalid coordinates', async () => {
  await assert.rejects(
    computeRestaurantRoute(
      { lat: 999, lng: 106.6823 },
      destination,
    ),
    /Tọa độ/,
  );
});

test('OSRM Routes rejects invalid response status', async () => {
  await withMockResponse(
    { status: 'unknown' },
    async () => {
      await assert.rejects(
        computeRestaurantRoute(origin, destination),
        /Phản hồi tuyến đường không hợp lệ/,
      );
    },
  );
});