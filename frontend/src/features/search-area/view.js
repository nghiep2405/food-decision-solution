import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { APP_CONFIG } from '../../core/config.js';
import { DEFAULT_CENTER, isValidPoint, validateSearchArea } from '../../core/geo.js';
import { escapeHtml, formatVnd } from '../../core/dom.js';
import { requestUserLocation } from './geolocation.js';

const OPENING_LABELS = { open: 'Đang mở', closed: 'Đang đóng', unknown: 'Chưa rõ giờ mở cửa' };
const AREA_CENTERS = {
  all: DEFAULT_CENTER,
  'Quận 1': { lat: 10.7718, lng: 106.6983 },
  'Quận 3': { lat: 10.7765, lng: 106.6902 },
  'Quận 5': { lat: 10.7585, lng: 106.6808 },
  'Bình Thạnh': { lat: 10.8015, lng: 106.7148 },
};

function formTemplate(hasParser, hasSwitchMode) {
  return `<div class="search-area-heading"><div><p class="search-area-kicker">01 /Tìm theo món</p><h2>Bạn muốn ăn món gì?</h2></div><button type="button" class="search-area-text" data-action="reset">Đặt lại</button></div>
    ${
      hasParser
        ? `<div class="search-area-nl-box">
            <label class="search-area-field"><span>Nhập nhanh bằng câu tự nhiên <small>(điền nháp để kiểm tra)</small></span>
              <input name="naturalPrompt" type="search" maxlength="300" data-role="direct-nl-input" placeholder="VD: Tìm quán bún bò Huế quanh Quận 1 dưới 90k">
            </label>
            <button type="button" class="search-area-outline" data-action="parse-direct" data-role="parse-direct-btn">✦ Trích xuất tiêu chí</button>
            <p class="search-area-notice" data-role="parse-feedback" role="status" hidden></p>
          </div>`
        : ''
    }
    <form class="search-area-form search-area-form--single-col" data-role="search-form" novalidate>
      <label class="search-area-field search-area-wide"><span>Món hoặc loại món <small class="search-area-required">(bắt buộc)</small></span><input name="query" type="search" maxlength="100" required placeholder="Bún bò, cơm tấm, phở, mì Quảng…" aria-describedby="search-area-error"></label>
      <label class="search-area-field search-area-wide">
        <span>Ngân sách/người</span>
        <input name="budgetPerPerson" type="number" min="20000" max="10000000" step="5000" value="" placeholder="Không giới hạn">
      </label>
      <label class="search-area-field search-area-wide search-area-field--inline">
        <span class="sr-only">Điểm đánh giá tối thiểu</span>
        <select name="minRating" aria-label="Điểm đánh giá tối thiểu">
          <option value="0">Điểm đánh giá tối thiểu</option>
          <option value="3">3 sao</option>
          <option value="4">4 sao</option>
          <option value="4.5">4,5 sao</option>
        </select>
      </label>
      <label class="search-area-field search-area-wide search-area-field--inline">
        <span class="sr-only">Sắp xếp</span>
        <select name="sortBy" aria-label="Sắp xếp">
          <option value="recommended">Sắp xếp</option>
          <option value="distance">Gần tâm nhất</option>
          <option value="rating">Đánh cao nhất</option>
          <option value="price">Giá thấp trước</option>
        </select>
      </label>
      <label class="search-area-check search-area-wide"><input type="checkbox" name="openNow"><span>Chỉ quán đang mở cửa <small>(khi có thông tin giờ mở cửa)</small></span></label>
      <p id="search-area-error" class="search-area-notice search-area-notice--error search-area-wide" role="alert" hidden></p>
      <button type="submit" class="search-area-primary search-area-wide" data-role="submit">Tìm quán có món này <span aria-hidden="true">→</span></button>
      ${
        hasSwitchMode
          ? `<button type="button" class="search-area-outline search-area-wide" data-action="switch-recommendation">Chưa biết ăn món gì? Chuyển sang Gợi ý món →</button>`
          : ''
      }
    </form>`;
}

export function mountSearchArea(formContainer, mapContainer, options = {}) {
  formContainer.innerHTML = formTemplate(Boolean(options.onParseRequest), Boolean(options.onSwitchMode));
  mapContainer.innerHTML = `<div class="search-area-map-heading"><div><p class="search-area-kicker">02 / Khám phá quanh bạn</p><h2 id="search-area-map-title">Chọn một điểm trên bản đồ</h2></div><span class="search-area-map-label">OpenStreetMap</span></div>
    <div class="search-area-map" data-role="map" role="region" aria-labelledby="search-area-map-title"></div>
    <p class="search-area-notice" data-role="tile-status" role="status">Đang tải bản đồ…</p>
    <p class="search-area-notice" data-role="route-status" role="status" hidden></p>
    <p class="search-area-notice search-area-notice--warning" data-role="draft-status" role="status" hidden></p>
    <div class="search-area-map-actions">
      <button class="search-area-primary" type="button" data-action="search-viewport" hidden>Tìm trong vùng này</button>
      <button class="search-area-outline" type="button" data-action="pick-route-origin">Chọn điểm xuất phát</button>
      <button class="search-area-outline" type="button" data-action="clear-route" hidden>Xóa đường đi</button>
      <button class="search-area-outline" type="button" data-action="retry-map" hidden>Thử tải bản đồ lại</button>
    </div>
    <div class="search-area-right-controls">
      <div class="search-area-gps-row">
        <div class="search-area-gps-cluster">
          <span class="search-area-gps-title">◎ Dùng vị trí của tôi</span>
          <div class="search-area-gps-switch" role="group" aria-label="Dùng vị trí của tôi">
            <button type="button" class="search-area-outline search-area-gps-btn" data-action="locate-on" data-role="locate-on">Bật</button>
            <button type="button" class="search-area-outline search-area-gps-btn is-active" data-action="locate-off" data-role="locate-off" aria-pressed="true">Tắt</button>
          </div>
        </div>
        <button type="button" class="search-area-text search-area-center-btn" data-action="default-center">Về trung tâm TP.HCM</button>
      </div>
      <p class="search-area-hint" data-role="location-status" role="status">Chưa lấy vị trí. Bạn có thể chọn điểm trên bản đồ hoặc nhập tọa độ.</p>
      <div class="search-area-location-disclosure">
        <button
          type="button"
          class="search-area-outline search-area-location-toggle"
          data-action="toggle-location-details"
          data-role="location-details-toggle"
          aria-expanded="false"
          aria-controls="search-area-location-details"
        >
          Chi tiết vị trí
        </button>
        <div
          id="search-area-location-details"
          class="search-area-location-panel"
          data-role="location-details-panel"
          hidden
        >
          <div class="search-area-coords-grid">
            <label class="search-area-field"><span>Vĩ độ tâm tìm <small>(bắt buộc)</small></span><input name="latitude" type="number" step="any" min="-85" max="85" required value="${DEFAULT_CENTER.lat}" aria-describedby="search-area-error"></label>
            <label class="search-area-field"><span>Kinh độ tâm tìm <small>(bắt buộc)</small></span><input name="longitude" type="number" step="any" min="-180" max="180" required value="${DEFAULT_CENTER.lng}" aria-describedby="search-area-error"></label>
          </div>
          <label class="search-area-field"><span>Cách chọn vùng</span><select name="mode"><option value="circle">Bán kính quanh tâm đã chọn</option><option value="bbox">Khung bản đồ đang hiển thị</option></select></label>
        </div>
      </div>
      <label class="search-area-field" data-role="radius-field"><span>Bán kính <output data-role="radius-output">5 km</output></span><input name="radiusKm" type="range" min="0.2" max="20" step="0.2" value="5"></label>
      <label class="search-area-field"><span>Khu vực</span><select name="area"><option value="all">Tất cả khu vực</option><option value="Quận 1">Quận 1</option><option value="Quận 3">Quận 3</option><option value="Quận 5">Quận 5</option><option value="Bình Thạnh">Bình Thạnh</option></select></label>
    </div>`;

  const form = formContainer.querySelector('form');
  const field = (name) => form.elements.namedItem(name);
  const control = (name) => form.elements.namedItem(name) || mapContainer.querySelector(`[name="${name}"]`);
  const find = (role) => formContainer.querySelector(`[data-role="${role}"]`) || mapContainer.querySelector(`[data-role="${role}"]`);
  const error = formContainer.querySelector('#search-area-error');
  const locateOnButton = mapContainer.querySelector('[data-role="locate-on"]');
  const locateOffButton = mapContainer.querySelector('[data-role="locate-off"]');
  const viewportButton = mapContainer.querySelector('[data-action="search-viewport"]');
  const pickOriginButton = mapContainer.querySelector('[data-action="pick-route-origin"]');
  const clearRouteButton = mapContainer.querySelector('[data-action="clear-route"]');
  const retryMapButton = mapContainer.querySelector('[data-action="retry-map"]');
  const locationToggle = mapContainer.querySelector('[data-role="location-details-toggle"]');
  const locationPanel = mapContainer.querySelector('[data-role="location-details-panel"]');
  const colors = getComputedStyle(formContainer);
  const token = (name) => colors.getPropertyValue(`--color-${name}`).trim();

  let center = { ...DEFAULT_CENTER };
  let userLocation = null;
  let customOrigin = null;
  let pickingOrigin = false;
  let gpsEnabled = false;
  let gpsGeneration = 0;
  let programmaticMove = false;
  let userViewportChange = false;
  let selectedId = null;
  let busy = false;
  let destroyed = false;
  let tileFailures = 0;
  let fallbackAttempted = false;
  let fallbackLayer = null;
  let fallbackAttribution = null;
  let lastParsedResponse = null;
  let markers = new Map();

  function syncGpsSwitchUi(activeOn) {
    if (locateOnButton) {
      locateOnButton.classList.toggle('is-active', activeOn);
      locateOnButton.setAttribute('aria-pressed', String(activeOn));
    }
    if (locateOffButton) {
      locateOffButton.classList.toggle('is-active', !activeOn);
      locateOffButton.setAttribute('aria-pressed', String(!activeOn));
    }
  }

  const map = L.map(find('map'), {
    scrollWheelZoom: false,
    zoomAnimation: false,
    fadeAnimation: false,
    markerZoomAnimation: false,
    minZoom: 2,
    maxZoom: 19,
    maxBounds: [[-85, -Infinity], [85, Infinity]],
    maxBoundsViscosity: 1,
  }).setView([center.lat, center.lng], 13);

  const tiles = L.tileLayer(APP_CONFIG.mapTileUrl, {
    attribution: APP_CONFIG.mapAttribution,
    maxZoom: 19,
    keepBuffer: 0,
  });
  tiles.on('loading', () => {
    if (fallbackAttempted) return;
    tileFailures = 0;
    find('tile-status').textContent = 'Đang tải bản đồ…';
    find('tile-status').hidden = false;
  });
  tiles.on('tileerror', () => {
    if (fallbackAttempted) return;
    tileFailures += 1;
    find('tile-status').hidden = false;
    find('tile-status').textContent = 'Một phần bản đồ chưa tải được. Kiểm tra Internet và thử lại; bạn vẫn có thể dùng tọa độ và danh sách quán.';
    retryMapButton.hidden = false;
    if (!fallbackAttempted) enableFallback();
  });
  tiles.on('load', () => {
    if (!tileFailures && !fallbackAttempted) {
      find('tile-status').hidden = true;
      retryMapButton.hidden = true;
    }
  });
  tiles.addTo(map);
  L.control.scale({ imperial: false }).addTo(map);

  const draftLayer = L.layerGroup().addTo(map);
  const appliedLayer = L.layerGroup().addTo(map);
  const userLayer = L.layerGroup().addTo(map);
  const restaurantLayer = L.layerGroup().addTo(map);
  const routeLayer = L.layerGroup().addTo(map);

  function renderOriginMarker(point, label = 'Điểm xuất phát', accuracyMeters = null) {
    userLayer.clearLayers();
    if (!isValidPoint(point)) return;
    if (Number.isFinite(accuracyMeters) && accuracyMeters > 0) {
      L.circle([point.lat, point.lng], {
        radius: accuracyMeters,
        color: token('info'),
        fillOpacity: 0.1,
        interactive: false,
      }).addTo(userLayer);
    }
    L.marker([point.lat, point.lng], {
      icon: L.divIcon({
        className: 'search-area-user-pin',
        html: '◎',
        iconSize: [30, 30],
        iconAnchor: [15, 15],
      }),
      title: label,
      alt: label,
    }).bindTooltip(label).addTo(userLayer);
  }

  function getActiveRouteOrigin() {
    if (isValidPoint(customOrigin)) return { lat: customOrigin.lat, lng: customOrigin.lng };
    if (isValidPoint(userLocation)) return { lat: userLocation.lat, lng: userLocation.lng };
    return { lat: center.lat, lng: center.lng };
  }

  function clearRoute() {
    routeLayer.clearLayers();
    clearRouteButton.hidden = true;
    const status = find('route-status');
    if (status) {
      status.hidden = true;
      status.textContent = '';
    }
  }

  function drawRoute(geometry, summaryText = '') {
    routeLayer.clearLayers();
    const validPoints = Array.isArray(geometry)
      ? geometry
          .filter(
            (pt) => Array.isArray(pt)
              && pt.length >= 2
              && isValidPoint({ lat: Number(pt[0]), lng: Number(pt[1]) }),
          )
          .map(([lat, lng]) => [Number(lat), Number(lng)])
      : [];

    if (validPoints.length < 2) {
      clearRouteButton.hidden = true;
      return false;
    }

    const polyline = L.polyline(validPoints, {
      color: token('info') || '#0f766e',
      weight: 5,
      opacity: 0.85,
    }).addTo(routeLayer);

    clearRouteButton.hidden = false;

    if (summaryText) {
      const status = find('route-status');
      status.hidden = false;
      status.className = 'search-area-notice';
      status.textContent = summaryText;
    }

    moveMap(() => {
      map.closePopup();
      map.fitBounds(polyline.getBounds(), {
        padding: [40, 40],
        maxZoom: 16,
        animate: false,
      });
    });

    return true;
  }

  function showRouteFallbackText(text) {
    routeLayer.clearLayers();
    clearRouteButton.hidden = true;
    const status = find('route-status');
    if (!status) return;
    status.hidden = false;
    status.className = 'search-area-notice search-area-notice--warning';
    status.textContent = text;
  }

  async function enableFallback() {
    fallbackAttempted = true;
    retryMapButton.disabled = true;
    find('tile-status').hidden = false;
    find('tile-status').textContent = 'Đang tải nguồn bản đồ dự phòng…';
    try {
      const { addFallbackBasemap, FALLBACK_ATTRIBUTION } = await import('./map-fallback.js');
      if (destroyed) return;
      if (map.hasLayer(tiles)) map.removeLayer(tiles);
      if (fallbackLayer) map.removeLayer(fallbackLayer);
      if (fallbackAttribution) map.attributionControl.removeAttribution(fallbackAttribution);
      fallbackAttribution = FALLBACK_ATTRIBUTION;
      map.attributionControl.addAttribution(fallbackAttribution);
      let hadError = false;
      fallbackLayer = addFallbackBasemap(map, APP_CONFIG.mapFallbackStyle, {
        onReady: () => {
          if (destroyed || hadError) return;
          mapContainer.querySelector('.search-area-map-label').textContent = 'OpenFreeMap · OSM';
          find('tile-status').hidden = true;
          retryMapButton.hidden = true;
        },
        onError: () => {
          hadError = true;
          if (destroyed) return;
          find('tile-status').hidden = false;
          find('tile-status').textContent = 'Chưa tải đủ bản đồ. Kiểm tra Internet rồi thử lại; bạn vẫn có thể dùng tọa độ và danh sách.';
          retryMapButton.hidden = false;
        },
      });
    } catch {
      find('tile-status').textContent = 'Không tải được bản đồ dự phòng. Hãy kiểm tra kết nối hoặc tiếp tục bằng tọa độ và danh sách quán.';
      retryMapButton.hidden = false;
    } finally {
      retryMapButton.disabled = false;
    }
  }

  function moveMap(callback) {
    userViewportChange = false;
    programmaticMove = true;
    try { callback(); } finally { programmaticMove = false; }
  }

  function markDirty(viewport = false) {
    find('draft-status').hidden = false;
    find('draft-status').textContent = viewport
      ? 'Khung nhìn đã đổi. Kết quả hiện tại thuộc vùng đã tìm trước đó. Bấm “Tìm trong vùng này” để áp dụng khung mới.'
      : 'Điều kiện đã thay đổi. Bấm “Tìm quán có món này” để cập nhật kết quả và marker.';
    if (viewport) viewportButton.hidden = false;
  }

  function boundsValue() {
    const bounds = map.getBounds();
    return { south: bounds.getSouth(), west: bounds.getWest(), north: bounds.getNorth(), east: bounds.getEast() };
  }

  function drawArea(layer, context, applied = false) {
    layer.clearLayers();
    const color = token(applied ? 'ink' : 'accent-strong');
    const style = { color, weight: 2, fillOpacity: applied ? 0.025 : 0.055, dashArray: applied ? undefined : '6 6', interactive: false };
    if (context.searchArea.mode === 'bbox') {
      const b = context.searchArea.bounds;
      L.rectangle([[b.south, b.west], [b.north, b.east]], style).addTo(layer);
    } else {
      L.circle([context.searchCenter.lat, context.searchCenter.lng], { ...style, radius: context.searchArea.radiusKm * 1000 }).addTo(layer);
    }
    if (!applied) L.circleMarker([context.searchCenter.lat, context.searchCenter.lng], { color, radius: 6, fillOpacity: 1, interactive: false }).addTo(layer);
  }

  function readContext() {
    const rawBudget = String(field('budgetPerPerson').value ?? '').trim();
    const parsedBudget = rawBudget === '' ? null : Number(rawBudget);
    const minRatingNum = Number(field('minRating').value);
    const modeVal = control('mode')?.value || 'circle';
    const radiusVal = Number(control('radiusKm')?.value ?? 5);
    return {
      mode: 'direct',
      query: field('query').value.trim().replace(/\s+/g, ' '),
      area: control('area')?.value || 'all',
      searchCenter: { ...center },
      location: gpsEnabled && userLocation ? { ...userLocation, source: 'gps' } : null,
      routeOrigin: getActiveRouteOrigin(),
      searchArea: {
        mode: modeVal,
        radiusKm: radiusVal,
        bounds: modeVal === 'bbox' ? boundsValue() : null,
      },
      budgetPerPerson: Number.isFinite(parsedBudget) && parsedBudget > 0 ? parsedBudget : null,
      minRating: minRatingNum > 0 ? minRatingNum : null,
      openNow: field('openNow').checked,
      sortBy: field('sortBy').value,
    };
  }

  function refreshDraft() {
    const context = readContext();
    if (!validateSearchArea(context)) drawArea(draftLayer, context);
    const modeEl = control('mode');
    const radiusEl = control('radiusKm');
    if (find('radius-field') && modeEl) {
      find('radius-field').hidden = modeEl.value === 'bbox';
    }
    if (find('radius-output') && radiusEl) {
      find('radius-output').value = `${radiusEl.value} km`;
    }
  }

  function stopPendingGps() {
    gpsGeneration += 1;
    if (locateOnButton) locateOnButton.disabled = false;
  }

  function disableLocation({ resetCenterIfGps = false } = {}) {
    gpsEnabled = false;
    userLocation = null;
    stopPendingGps();
    syncGpsSwitchUi(false);
    if (!isValidPoint(customOrigin)) {
      userLayer.clearLayers();
    }
    const status = find('location-status');
    if (status) {
      status.textContent = 'Đã tắt vị trí của tôi. Bạn có thể chọn điểm trên bản đồ hoặc nhập tọa độ.';
    }
    if (resetCenterIfGps) {
      setCenter(DEFAULT_CENTER, { cancelGps: false });
    } else {
      refreshDraft();
      markDirty();
    }
  }

  function setCenter(point, { move = true, cancelGps = true } = {}) {
    if (!isValidPoint(point)) return;
    if (cancelGps) stopPendingGps();
    center = { ...point };
    const latInput = control('latitude');
    const lngInput = control('longitude');
    if (latInput) latInput.value = center.lat.toFixed(6);
    if (lngInput) lngInput.value = center.lng.toFixed(6);
    if (move) moveMap(() => map.setView([center.lat, center.lng], 13, { animate: false }));
    refreshDraft();
    markDirty();
  }

  function applyDraftFields(draftValues = {}) {
    const queryEl = field('query');
    if (draftValues.query && queryEl) queryEl.value = draftValues.query;

    const areaEl = control('area');
    if (draftValues.area && AREA_CENTERS[draftValues.area] && areaEl) {
      areaEl.value = draftValues.area;
      if (!userLocation) setCenter(AREA_CENTERS[draftValues.area]);
    }

    const radiusEl = control('radiusKm');
    if (Number.isFinite(Number(draftValues.radiusKm)) && radiusEl) {
      radiusEl.value = String(Math.min(20, Math.max(0.2, Number(draftValues.radiusKm))));
    }

    const budgetEl = field('budgetPerPerson');
    if (Number.isFinite(Number(draftValues.budgetPerPerson)) && Number(draftValues.budgetPerPerson) > 0 && budgetEl) {
      budgetEl.value = String(Math.round(Number(draftValues.budgetPerPerson)));
    }

    const ratingEl = field('minRating');
    if (Number.isFinite(Number(draftValues.minRating)) && Number(draftValues.minRating) > 0 && ratingEl) {
      ratingEl.value = String(draftValues.minRating);
    }

    const openNowEl = field('openNow');
    if (typeof draftValues.openNow === 'boolean' && openNowEl) {
      openNowEl.checked = draftValues.openNow;
    }

    refreshDraft();
  }

  function setBusy(value) {
    busy = value;
    find('submit').disabled = value;
    viewportButton.disabled = value;
    find('submit').textContent = value ? 'Đang tìm quán…' : 'Tìm quán có món này →';
  }

  async function search({ viewport = false } = {}) {
    if (busy) return;
    if (viewport) {
      const modeEl = control('mode');
      if (modeEl) modeEl.value = 'bbox';
      const midpoint = map.getCenter().wrap();
      setCenter({ lat: midpoint.lat, lng: midpoint.lng }, { move: false });
    }
    const context = readContext();
    if (!context.query) {
      error.hidden = false;
      error.textContent = 'Chế độ Tìm theo món yêu cầu nhập tên món hoặc loại món cần tìm. Nếu bạn chưa biết ăn gì, hãy bấm “Chuyển sang Gợi ý món”.';
      field('query').focus();
      return;
    }
    if (field('budgetPerPerson').value.trim() !== '') {
      const bVal = Number(field('budgetPerPerson').value);
      if (!Number.isFinite(bVal) || bVal < 20000 || bVal > 10000000) {
        error.hidden = false;
        error.textContent = 'Ngân sách tối đa/người phải từ 20.000đ đến 10.000.000đ (hoặc để trống nếu không giới hạn).';
        return;
      }
    }
    const message = validateSearchArea(context);
    error.hidden = !message;
    error.textContent = message || '';
    if (message) return;
    clearRoute();
    find('draft-status').hidden = true;
    viewportButton.hidden = true;
    drawArea(appliedLayer, context, true);
    if (context.searchArea.mode === 'circle') {
      moveMap(() => map.fitBounds(appliedLayer.getLayers()[0].getBounds(), { padding: [20, 20], maxZoom: 15, animate: false }));
    }
    refreshDraft();
    await options.onSearch?.(structuredClone(context));
  }

  async function parseDirectPrompt() {
    const nlInput = find('direct-nl-input');
    const feedback = find('parse-feedback');
    const parseBtn = find('parse-direct-btn');
    if (!nlInput || !options.onParseRequest) return;
    const rawText = nlInput.value.trim();
    if (!rawText) {
      feedback.hidden = false;
      feedback.className = 'search-area-notice search-area-notice--warning';
      feedback.textContent = 'Hãy nhập câu yêu cầu trước khi bấm trích xuất.';
      return;
    }
    parseBtn.disabled = true;
    try {
      const parsed = await options.onParseRequest(rawText, { entryModeHint: 'direct' });
      lastParsedResponse = parsed;
      const draft = parsed?.searchContextDraft ?? {};
      applyDraftFields({
        query: draft.query,
        area: draft.areaPreference,
        radiusKm: draft.radiusKm,
        budgetPerPerson: draft.perPersonBudget,
        minRating: draft.minRating,
        openNow: draft.openNow,
      });
      error.hidden = true;
      feedback.hidden = false;
      if (draft.mode === 'recommendation' || (!draft.query && parsed?.clarificationQuestions?.length)) {
        feedback.className = 'search-area-notice search-area-notice--warning';
        const questionText = parsed?.clarificationQuestions?.[0]
          || 'Câu bạn nhập thiên về gợi ý theo sở thích/ngữ cảnh hơn là tìm một món cố định.';
        feedback.innerHTML = `${escapeHtml(questionText)} <button type="button" class="search-area-text" data-action="switch-recommendation-with-draft">Chuyển sang Gợi ý món với nội dung này →</button>`;
      } else {
        feedback.className = 'search-area-notice';
        feedback.textContent = `Đã điền nháp món “${draft.query || ''}”. Kiểm tra các ô bên dưới rồi bấm “Tìm quán có món này” để xác nhận.`;
      }
    } catch (err) {
      feedback.hidden = false;
      feedback.className = 'search-area-notice search-area-notice--error';
      feedback.textContent = err.message;
    } finally {
      parseBtn.disabled = false;
    }
  }

  async function locate() {
    const status = find('location-status');
    const generation = ++gpsGeneration;
    gpsEnabled = true;
    syncGpsSwitchUi(true);
    if (locateOnButton) locateOnButton.disabled = true;
    if (status) status.textContent = 'Đang bật vị trí… Hãy cho phép quyền vị trí trong trình duyệt.';
    try {
      const location = await requestUserLocation(navigator.geolocation, window.isSecureContext);
      if (destroyed || generation !== gpsGeneration || !gpsEnabled) return;
      const point = { lat: location.lat, lng: location.lng };
      userLocation = location;
      customOrigin = null;
      stopPendingGps();
      renderOriginMarker(point, 'Vị trí của bạn', location.accuracyMeters);
      const modeEl = control('mode');
      if (modeEl) modeEl.value = 'circle';
      setCenter(point, { cancelGps: false });
      if (status) {
        status.textContent = `Đã bật vị trí (${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}), sai số khoảng ${Math.round(location.accuracyMeters)} m. Bấm tìm để áp dụng.`;
      }
    } catch (failure) {
      if (destroyed || generation !== gpsGeneration) return;
      gpsEnabled = false;
      userLocation = null;
      stopPendingGps();
      syncGpsSwitchUi(false);
      if (status) status.textContent = failure.message;
    }
  }

  function markerIcon(index, selected, pending) {
    return L.divIcon({
      className: `search-area-pin${selected ? ' search-area-pin--selected' : ''}${pending ? ' search-area-pin--pending' : ''}`,
      html: `<span>${index + 1}</span>`,
      iconSize: [44, 44],
      iconAnchor: [22, 44],
      popupAnchor: [0, -42],
    });
  }

  function popupContent(restaurant) {
    const wrapper = document.createElement('div');
    wrapper.className = 'search-area-popup';
    const heading = document.createElement('strong');
    heading.textContent = restaurant.name;
    const facts = document.createElement('p');
    facts.textContent = `${restaurant.rating == null ? 'Chưa có rating' : `★ ${restaurant.rating}`} · ${formatVnd(restaurant.pricePerPerson)} · ${OPENING_LABELS[restaurant.openingStatus] || OPENING_LABELS.unknown}`;
    const note = document.createElement('p');
    note.textContent = restaurant.pendingReasons.length
      ? `Cần xác minh: ${restaurant.pendingReasons.join(' ')}`
      : (restaurant.explanation || 'Thông tin hiện có của quán.');

    note.textContent += ' Lưu ý: Đồ án có sử dụng đánh giá mô phỏng để kiểm thử; tín hiệu đánh giá không phải kết luận về uy tín của quán.';
    const button = document.createElement('button');
    button.className = 'search-area-outline';
    button.type = 'button';
    button.textContent = 'Xem chi tiết';
    button.addEventListener('click', () => options.onOpenDetail?.(restaurant));
    const routeButton = document.createElement('button');
    routeButton.className = 'search-area-outline';
    routeButton.type = 'button';
    routeButton.textContent = 'Chỉ đường';
    routeButton.addEventListener('click', () => {
      options.onRequestRoute?.(restaurant);
    });
    const mapsButton = document.createElement('button');
    mapsButton.className = 'search-area-outline';
    mapsButton.type = 'button';
    mapsButton.textContent = 'Mở Google Maps';
    mapsButton.addEventListener('click', () => {
      options.onOpenGoogleMaps?.(restaurant);
    });
    wrapper.append(heading, facts, note, button, routeButton, mapsButton);
    return wrapper;
  }

  function setRestaurants(restaurants) {
    restaurantLayer.clearLayers();
    markers = new Map();
    restaurants.forEach((restaurant, index) => {
      if (!isValidPoint(restaurant.location)) return;
      const marker = L.marker([restaurant.location.lat, restaurant.location.lng], {
        icon: markerIcon(index, restaurant.id === selectedId, restaurant.pendingReasons.length > 0),
        title: `${index + 1}. ${restaurant.name}`,
        alt: restaurant.name,
      }).bindPopup(popupContent(restaurant), { autoPan: false }).addTo(restaurantLayer);
      marker.on('click', () => options.onSelectRestaurant?.(restaurant));
      marker.on('keypress', ({ originalEvent }) => {
        if (!['Enter', ' '].includes(originalEvent.key)) return;
        originalEvent.preventDefault();
        options.onSelectRestaurant?.(restaurant);
      });
      marker.getElement()?.setAttribute('aria-label', `${index + 1}. ${restaurant.name}`);
      markers.set(restaurant.id, { marker, index, restaurant });
    });
  }

  function selectRestaurant(id, { pan = true } = {}) {
    if (selectedId !== id) {
      clearRoute();
    }
    selectedId = id;
    for (const [markerId, entry] of markers) {
      entry.marker.setIcon(markerIcon(entry.index, markerId === id, entry.restaurant.pendingReasons.length > 0));
      if (markerId !== id) entry.marker.closePopup();
    }
    const entry = markers.get(id);
    if (entry) {
      entry.marker.getPopup().options.maxWidth = Math.max(140, Math.min(260, map.getSize().x - 60));
      entry.marker.getPopup().options.maxHeight = Math.max(120, map.getSize().y - 100);
      moveMap(() => {
        if (pan) {
          const popupCenter = map.unproject(map.project(entry.marker.getLatLng()).subtract([0, map.getSize().y * 0.25]));
          map.panTo(popupCenter, { animate: false });
        }
        entry.marker.openPopup();
        if (pan) {
          entry.marker.getPopup().update();
          const popupBounds = entry.marker.getPopup().getElement().getBoundingClientRect();
          const mapBounds = map.getContainer().getBoundingClientRect();
          const offsetX = popupBounds.left < mapBounds.left + 10 ? popupBounds.left - mapBounds.left - 10
            : popupBounds.right > mapBounds.right - 10 ? popupBounds.right - mapBounds.right + 10 : 0;
          const offsetY = popupBounds.top < mapBounds.top + 10 ? popupBounds.top - mapBounds.top - 10
            : popupBounds.bottom > mapBounds.bottom - 10 ? popupBounds.bottom - mapBounds.bottom + 10 : 0;
          if (offsetX || offsetY) map.panBy([offsetX, offsetY], { animate: false });
        }
      });
    }
  }

  function reset() {
    gpsEnabled = false;
    userLocation = null;
    customOrigin = null;
    pickingOrigin = false;
    stopPendingGps();
    syncGpsSwitchUi(false);
    pickOriginButton.textContent = 'Chọn điểm xuất phát';
    selectedId = null;
    lastParsedResponse = null;
    clearRoute();
    userLayer.clearLayers();
    appliedLayer.clearLayers();
    restaurantLayer.clearLayers();
    markers = new Map();
    form.reset();
    if (control('mode')) control('mode').value = 'circle';
    if (control('radiusKm')) control('radiusKm').value = '5';
    if (control('area')) control('area').value = 'all';
    if (locationPanel) locationPanel.hidden = true;
    if (locationToggle) locationToggle.setAttribute('aria-expanded', 'false');
    const nlInput = find('direct-nl-input');
    if (nlInput) nlInput.value = '';
    const feedback = find('parse-feedback');
    if (feedback) feedback.hidden = true;
    error.hidden = true;
    find('draft-status').hidden = true;
    viewportButton.hidden = true;
    find('location-status').textContent = 'Đã đặt lại tâm mặc định tại TP.HCM. Nhập món cần tìm rồi bấm xác nhận.';
    setCenter(DEFAULT_CENTER, { cancelGps: false });
    find('draft-status').hidden = true;
    setBusy(false);
    options.onClearResults?.();
  }

  form.addEventListener('submit', (event) => { event.preventDefault(); search(); });
  form.addEventListener('input', (event) => {
    if (event.target.name === 'query' && event.target.value.trim()) {
      error.hidden = true;
    }
    refreshDraft();
    markDirty();
  });
  form.addEventListener('change', () => {
    refreshDraft();
    markDirty();
  });
  formContainer.addEventListener('click', (event) => {
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (action === 'reset') reset();
    if (action === 'parse-direct') parseDirectPrompt();
    if (action === 'switch-recommendation') options.onSwitchMode?.('recommendation');
    if (action === 'switch-recommendation-with-draft') options.onSwitchMode?.('recommendation', lastParsedResponse);
  });

  mapContainer.addEventListener('input', (event) => {
    if (['latitude', 'longitude'].includes(event.target.name)) {
      stopPendingGps();
      const lat = control('latitude')?.valueAsNumber;
      const lng = control('longitude')?.valueAsNumber;
      if (isValidPoint({ lat, lng })) center = { lat, lng };
    }
    if (['latitude', 'longitude', 'mode', 'radiusKm', 'area'].includes(event.target.name)) {
      refreshDraft();
      markDirty();
    }
  });
  mapContainer.addEventListener('change', (event) => {
    if (event.target.name === 'area' && AREA_CENTERS[event.target.value] && !userLocation) {
      setCenter(AREA_CENTERS[event.target.value]);
      return;
    }
    if (['latitude', 'longitude', 'mode', 'radiusKm', 'area'].includes(event.target.name)) {
      refreshDraft();
      markDirty();
    }
  });

  locationToggle?.addEventListener('click', (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (!locationPanel) return;
    const isHidden = locationPanel.toggleAttribute('hidden');
    locationToggle.setAttribute('aria-expanded', String(!isHidden));
  });

  mapContainer.addEventListener('click', (event) => {
    const actionEl = event.target.closest('[data-action]');
    const action = actionEl?.dataset.action;

    if (action === 'locate-on') {
      event.preventDefault();
      locate();
      return;
    }

    if (action === 'locate-off') {
      event.preventDefault();
      disableLocation({ resetCenterIfGps: Boolean(userLocation) });
      return;
    }

    if (action === 'default-center') {
      event.preventDefault();
      gpsEnabled = false;
      userLocation = null;
      stopPendingGps();
      syncGpsSwitchUi(false);
      const modeEl = control('mode');
      if (modeEl) modeEl.value = 'circle';
      setCenter(DEFAULT_CENTER, { cancelGps: false });
      const statusEl = find('location-status');
      if (statusEl) {
        statusEl.textContent = 'Đã chuyển về trung tâm TP.HCM.';
      }
      return;
    }
    if (action === 'search-viewport') search({ viewport: true });
    if (action === 'pick-route-origin') {
      pickingOrigin = !pickingOrigin;
      pickOriginButton.textContent = pickingOrigin ? 'Đang chọn điểm xuất phát (bấm bản đồ)…' : 'Chọn điểm xuất phát';
    }
    if (action === 'clear-route') clearRoute();
    if (action === 'retry-map') {
      if (fallbackAttempted) enableFallback();
      else tiles.redraw();
    }
  });
  map.on('click', (event) => {
    const point = event.latlng.wrap();
    const clicked = { lat: point.lat, lng: point.lng };
    if (pickingOrigin) {
      customOrigin = clicked;
      pickingOrigin = false;
      pickOriginButton.textContent = 'Chọn điểm xuất phát';
      renderOriginMarker(clicked, 'Điểm xuất phát đã chọn');
      clearRoute();
      find('location-status').textContent = `Đã chọn điểm xuất phát (${clicked.lat.toFixed(5)}, ${clicked.lng.toFixed(5)}).`;
      return;
    }
    const modeEl = control('mode');
    if (modeEl) modeEl.value = 'circle';
    setCenter(clicked, { move: false });
  });
  map.on('dragstart', () => { userViewportChange = true; });
  map.on('zoomstart', () => { if (!programmaticMove) userViewportChange = true; });
  find('map').addEventListener('keydown', (event) => {
    if (['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) userViewportChange = true;
  });
  map.on('moveend', () => {
    if (!programmaticMove && userViewportChange) {
      userViewportChange = false;
      refreshDraft();
      markDirty(true);
    }
  });

  if (options.initialDraft) {
    applyDraftFields(options.initialDraft);
  } else {
    refreshDraft();
  }

  return {
    search,
    reset,
    setRestaurants,
    selectRestaurant,
    setBusy,
    applyDraftFields,
    getRouteOrigin: getActiveRouteOrigin,
    drawRoute,
    clearRoute,
    showRouteFallbackText,
    invalidateSize: () => { moveMap(() => map.invalidateSize({ pan: false })); },
    destroy: () => { destroyed = true; stopPendingGps(); map.remove(); },
  };
}