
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

test('Google Routes sends valid coordinates using POST', async () => {
  await withMockResponse(
    {
      status: 'available',
      distance_meters: 2450,
      duration_seconds: 420,
      encoded_polyline: 'mock_polyline',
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
    },
  );
});

test('Google Routes handles unavailable status', async () => {
  await withMockResponse(
    {
      status: 'unavailable',
      warning: 'Google Routes is disabled or not configured.',
    },
    async () => {
      const result = await computeRestaurantRoute(
        origin,
        destination,
      );

      assert.equal(result.status, 'unavailable');
    },
  );
});

test('Google Routes handles error status', async () => {
  await withMockResponse(
    {
      status: 'error',
      warning: 'Provider failed.',
    },
    async () => {
      const result = await computeRestaurantRoute(
        origin,
        destination,
      );

      assert.equal(result.status, 'error');
    },
  );
});

test('Google Routes rejects invalid coordinates', async () => {
  await assert.rejects(
    computeRestaurantRoute(
      { lat: 999, lng: 106.6823 },
      destination,
    ),
    /Tọa độ/,
  );
});

test('Google Routes rejects invalid response status', async () => {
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
