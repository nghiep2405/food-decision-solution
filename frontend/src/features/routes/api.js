// frontend/src/features/routes/api.js
import { postJson } from '../../core/api-client.js';
import { isValidPoint } from '../../core/geo.js';
import { normalizeRouteResponse } from './algorithm.js';

export async function requestComputedRoute(origin, destination, options = {}) {
  if (!isValidPoint(origin) || !isValidPoint(destination)) {
    throw new Error('Tọa độ điểm xuất phát hoặc điểm đến không hợp lệ.');
  }

  const travelMode = options.travelMode ?? 'DRIVE';
  const signal = options.signal;

  // Nếu có AbortSignal bên ngoài, truyền qua fetch nếu api-client hỗ trợ hoặc race an toàn
  if (signal?.aborted) {
    const abortError = new Error('Yêu cầu tuyến đường đã bị hủy.');
    abortError.name = 'AbortError';
    throw abortError;
  }

  const body = {
    origin: { lat: Number(origin.lat), lng: Number(origin.lng) },
    destination: { lat: Number(destination.lat), lng: Number(destination.lng) },
    travel_mode: travelMode,
  };

  let abortHandler = null;
  const abortPromise = signal
    ? new Promise((_, reject) => {
        abortHandler = () => {
          const err = new Error('Yêu cầu tuyến đường đã bị hủy.');
          err.name = 'AbortError';
          reject(err);
        };
        signal.addEventListener('abort', abortHandler, { once: true });
      })
    : null;

  try {
    const apiPromise = postJson('/api/v1/routes/compute', body, {
      timeoutMs: options.timeoutMs ?? 10000,
    });
    const raw = abortPromise ? await Promise.race([apiPromise, abortPromise]) : await apiPromise;
    return normalizeRouteResponse(raw);
  } finally {
    if (signal && abortHandler) {
      signal.removeEventListener('abort', abortHandler);
    }
  }
}