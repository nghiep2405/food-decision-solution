import { postJson } from '../../core/api-client.js';
import { isValidPoint } from '../../core/geo.js';

export async function computeRestaurantRoute(origin, destination) {
  if (!isValidPoint(origin) || !isValidPoint(destination)) {
    throw new Error('Tọa độ xuất phát hoặc điểm đến không hợp lệ.');
  }

  const response = await postJson(
    '/api/v1/routes/compute',
    {
      origin: {
        lat: origin.lat,
        lng: origin.lng,
      },
      destination: {
        lat: destination.lat,
        lng: destination.lng,
      },
      travel_mode: 'DRIVE',
    },
    {
      timeoutMs: 10000,
    },
  );

  if (!response || !['available', 'unavailable', 'error'].includes(response.status)) {
    throw new Error('Phản hồi tuyến đường không hợp lệ.');
  }

  return response;
}
