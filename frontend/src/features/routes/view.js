// frontend/src/features/routes/view.js
import L from 'leaflet';
import { buildRouteDisplayState } from './algorithm.js';

export function createMapRouteController(map, options = {}) {
  if (!map) {
    throw new Error('Cần truyền instance bản đồ Leaflet hợp lệ.');
  }

  const routeLayer = L.layerGroup().addTo(map);
  const polylineStyle = {
    color: options.color ?? '#0f766e',
    weight: options.weight ?? 5,
    opacity: options.opacity ?? 0.85,
  };

  function clearRoute() {
    routeLayer.clearLayers();
  }

  function renderRoute(origin, destination, rawResponse, { fit = true } = {}) {
    clearRoute();
    const state = buildRouteDisplayState(origin, destination, rawResponse);

    if (state.mode === 'polyline' && Array.isArray(state.geometry) && state.geometry.length >= 2) {
      const polyline = L.polyline(state.geometry, polylineStyle).addTo(routeLayer);
      if (fit && typeof map.fitBounds === 'function' && typeof polyline.getBounds === 'function') {
        map.fitBounds(polyline.getBounds(), {
          padding: options.fitPadding ?? [40, 40],
          maxZoom: options.maxZoom ?? 16,
          animate: false,
        });
      }
    }

    return state;
  }

  function destroy() {
    clearRoute();
    if (map.hasLayer?.(routeLayer)) {
      map.removeLayer(routeLayer);
    }
  }

  return {
    renderRoute,
    clearRoute,
    destroy,
  };
}