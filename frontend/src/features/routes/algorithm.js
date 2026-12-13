// frontend/src/features/routes/algorithm.js
import { distanceKm, isValidPoint } from '../../core/geo.js';

export function formatDistanceLabel(km) {
  if (typeof km !== 'number' || !Number.isFinite(km) || km < 0) {
    return null;
  }
  if (km < 1) {
    return `${Math.round(km * 1000)} m`;
  }
  return `${km.toLocaleString('vi-VN', { maximumFractionDigits: 2 })} km`;
}

export function formatDurationLabel(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) {
    return null;
  }
  const minutes = Math.max(1, Math.ceil(seconds / 60));
  return `${minutes} phút`;
}

export function normalizeRouteResponse(payload = {}) {
  const rawStatus = payload?.status ?? 'error';
  const distanceMeters = payload?.distance_meters ?? payload?.distanceMeters ?? null;
  const durationSeconds = payload?.duration_seconds ?? payload?.durationSeconds ?? null;
  const travelMode = payload?.travel_mode ?? payload?.travelMode ?? 'DRIVE';
  const rawGeometry = Array.isArray(payload?.geometry) ? payload.geometry : null;

  const geometry = rawGeometry
    ? rawGeometry
        .filter(
          (point) =>
            Array.isArray(point) &&
            point.length >= 2 &&
            isValidPoint({ lat: Number(point[0]), lng: Number(point[1]) }),
        )
        .map(([lat, lng]) => [Number(lat), Number(lng)])
    : null;

  const hasValidDistance =
    typeof distanceMeters === 'number' &&
    Number.isFinite(distanceMeters) &&
    distanceMeters >= 0;
  const hasValidDuration =
    typeof durationSeconds === 'number' &&
    Number.isFinite(durationSeconds) &&
    durationSeconds >= 0;

  if (rawStatus === 'available' && hasValidDistance && hasValidDuration && geometry && geometry.length >= 2) {
    return {
      status: 'available',
      distanceMeters,
      durationSeconds,
      geometry,
      travelMode,
    };
  }

  return {
    status: rawStatus === 'unavailable' ? 'unavailable' : 'error',
    distanceMeters: hasValidDistance ? distanceMeters : null,
    durationSeconds: hasValidDuration ? durationSeconds : null,
    geometry: null,
    travelMode,
  };
}

export function buildRouteDisplayState(origin, destination, rawResponse) {
  if (!isValidPoint(destination)) {
    return {
      mode: 'invalid_destination',
      statusText: 'Chưa có tọa độ điểm đến hợp lệ để vẽ đường đi.',
      geometry: null,
    };
  }

  const normalized = normalizeRouteResponse(rawResponse);

  if (normalized.status === 'available') {
    const km = normalized.distanceMeters / 1000;
    const distanceText = formatDistanceLabel(km) ?? 'Chưa rõ quãng đường';
    const durationText = formatDurationLabel(normalized.durationSeconds) ?? 'Chưa rõ thời gian';
    return {
      mode: 'polyline',
      statusText: `Lộ trình (${normalized.travelMode}): ${distanceText} · ${durationText}`,
      distanceText,
      durationText,
      geometry: normalized.geometry,
    };
  }

  const fallbackKm = isValidPoint(origin) ? distanceKm(origin, destination) : null;
  const fallbackText = formatDistanceLabel(fallbackKm);

  return {
    mode: 'haversine_text',
    statusText: fallbackText
      ? `Khoảng cách ước tính (đường chim bay): ${fallbackText}`
      : 'Chưa thể tính tuyến đường và chưa có khoảng cách ước tính.',
    distanceText: fallbackText,
    durationText: null,
    geometry: null,
  };
}