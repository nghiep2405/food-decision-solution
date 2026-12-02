
import { postJson } from '../../core/api-client.js';
import { APP_CONFIG } from '../../core/config.js';
const ALLOWED_CANDIDATE_SOURCES = new Set(['local', 'external', 'auto']);

function normalizeQuery(value) {
  if (typeof value !== 'string') return null;
  const collapsed = value.trim().replace(/\s+/g, ' ');
  return collapsed || null;
}

export function resolveCandidateSource(requestedSource) {
  const candidate = requestedSource ?? APP_CONFIG.defaultCandidateSource ?? 'local';
  return ALLOWED_CANDIDATE_SOURCES.has(candidate) ? candidate : 'local';
}

export function toRecommendationRequest(searchContext) {
  const coordinates = searchContext?.searchCenter ?? searchContext?.location?.coordinates;
  if (!Number.isFinite(coordinates?.lat) || !Number.isFinite(coordinates?.lng)) {
    throw new Error('Thiếu tọa độ hợp lệ để tìm quán.');
  }

  const mode = searchContext?.mode === 'direct' ? 'direct' : 'recommendation';
  const normalizedQuery = normalizeQuery(searchContext?.query);
  if (mode === 'direct' && !normalizedQuery) {
    throw new Error('Chế độ Tìm theo món (direct) yêu cầu nhập tên món hoặc loại món cần tìm.');
  }

  const locationSource = searchContext?.location?.source === 'gps' ? 'gps' : 'map';
  const center = { lat: coordinates.lat, lng: coordinates.lng };
  const directUserLocation = Number.isFinite(searchContext?.location?.lat)
    && Number.isFinite(searchContext?.location?.lng)
    ? searchContext.location
    : null;
  const userLocation = directUserLocation ?? {
    ...center,
    source: locationSource,
    accuracyMeters: null,
    measuredAt: null,
  };

  const dinerCount = Number.isInteger(Number(searchContext?.dinerCount))
    && Number(searchContext.dinerCount) >= 1
    ? Number(searchContext.dinerCount)
    : 1;

  const directBudget = Number.isFinite(searchContext?.budgetPerPerson)
    && searchContext.budgetPerPerson > 0
    ? {
        mode: 'perPerson',
        amount: Math.round(searchContext.budgetPerPerson),
        perPersonBudget: Math.round(searchContext.budgetPerPerson),
        totalBudget: Math.round(searchContext.budgetPerPerson) * dinerCount,
      }
    : null;

  const area = searchContext?.searchArea ?? {};
  const areaMode = area.mode ?? (area.type === 'radius' ? 'circle' : area.type) ?? 'circle';
  const minRatingRaw = searchContext?.minRating ?? searchContext?.ratingFilter ?? null;
  const minRating = Number.isFinite(Number(minRatingRaw)) && Number(minRatingRaw) > 0
    ? Number(minRatingRaw)
    : null;

  const rawPrefs = searchContext?.preferences ?? null;
  const preferences = rawPrefs
    ? {
        cuisines: Array.isArray(rawPrefs.cuisines) ? rawPrefs.cuisines.filter(Boolean) : [],
        flavors: Array.isArray(rawPrefs.flavors) ? rawPrefs.flavors.filter(Boolean) : [],
        occasion: rawPrefs.occasion ?? null,
        historyItems: Array.isArray(rawPrefs.historyItems) && rawPrefs.historyItems.length > 0
          ? rawPrefs.historyItems.filter(Boolean)
          : null,
        isColdStart: Boolean(rawPrefs.isColdStart),
      }
    : null;

  return {
    mode,
    query: normalizedQuery,
    preferences,
    searchCenter: center,
    userLocation: {
      lat: userLocation.lat,
      lng: userLocation.lng,
      source: userLocation.source === 'gps' ? 'gps' : 'map',
      accuracyMeters: userLocation.accuracyMeters ?? null,
      measuredAt: userLocation.measuredAt ?? null,
    },
    routeOrigin: searchContext.routeOrigin ?? center,
    searchArea: {
      mode: areaMode,
      radiusKm: areaMode === 'circle' ? (area.radiusKm ?? 5) : (area.radiusKm ?? null),
      bounds: areaMode === 'bbox' ? (area.bounds ?? null) : null,
    },
    budget: searchContext.budget ?? directBudget,
    dinerCount,
    time: searchContext.time ?? null,
    filters: {
      minRating,
      openNow: Boolean(searchContext.openNow),
      sortBy: searchContext.sortBy ?? 'recommended',
    },
    consent: {
      locationGps: userLocation.source === 'gps',
      preferences: Boolean(searchContext?.consent?.preferences),
      eatingHistory: Boolean(searchContext?.consent?.eatingHistory),
      ...searchContext.consent,
    },
    candidateSource: resolveCandidateSource(searchContext?.candidateSource),
  };
}

function areaFromAddress(address) {
  if (!address) return 'Chưa rõ khu vực';
  const parts = address.split(',').map((part) => part.trim()).filter(Boolean);
  return parts.length > 1 ? parts.at(-2) : parts[0];
}

function normalizeRankedItem(item) {
  const restaurant = item.restaurant ?? {};
  const source = restaurant.source ?? {};
  return {
    ...item,
    restaurant: {
      ...restaurant,
      area: areaFromAddress(restaurant.address),
      matchingDishes: (restaurant.matchingDishes ?? []).map((dish) => dish.name ?? dish),
      source: source.name ?? 'Chưa rõ nguồn',
      sourceUrl: source.url ?? null,
      updatedAt: source.updatedAt ?? source.collectedAt ?? null,
    },
    reviewSummary: item.reviewSummary ?? restaurant.reviewSummary ?? null,
  };
}

export async function parseNaturalRequest(text, { entryModeHint = null } = {}) {
  const normalized = normalizeQuery(text);
  if (!normalized) {
    throw new Error('Hãy nhập câu mô tả nhu cầu ăn uống trước khi phân tích.');
  }
  return postJson(
    '/api/v1/requests/parse',
    {
      text: normalized,
      entryModeHint,
    },
    { timeoutMs: 12000 },
  );
}

export async function fetchRecommendations(searchContext) {
  const response = await postJson(
    '/api/v1/recommendations/detailed',
    toRecommendationRequest(searchContext),
    { timeoutMs: 15000 },
  );
  return {
    ...response,
    items: (response?.items ?? []).map(normalizeRankedItem),
  };
}
