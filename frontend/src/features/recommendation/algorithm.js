// Pure functions for validating, applying parsed drafts, and normalizing Recommendation Request into SearchContext.
// No DOM or HTTP calls allowed here.

import { AREA_OPTIONS } from './options.js';

function normalizeOptionalQuery(value) {
  if (typeof value !== 'string') return null;
  const collapsed = value.trim().replace(/\s+/g, ' ');
  return collapsed || null;
}

export function applyParsedDraftToState(currentState, parsedResponse) {
  const draft = parsedResponse?.searchContextDraft ?? {};
  const next = {
    ...currentState,
    // Never let parser auto-check consent flags (P0-03, P0-04)
    consentPreferences: Boolean(currentState.consentPreferences),
    consentHistory: Boolean(currentState.consentHistory),
    consentGps: Boolean(currentState.consentGps),
    parsedDraft: parsedResponse ?? null,
    parsedMode: draft.mode ?? null,
    negatedTerms: Array.isArray(draft.negatedTerms) ? [...draft.negatedTerms] : [],
  };

  if (draft.query !== undefined) {
    next.query = draft.query ?? '';
  }
  if (Array.isArray(draft.cuisines)) {
    next.cuisines = [...draft.cuisines];
  }
  if (Array.isArray(draft.flavors)) {
    next.flavors = [...draft.flavors];
  }
  if (draft.occasion) {
    next.occasion = draft.occasion;
  }
  if (draft.time) {
    next.time = draft.time;
  }
  if (draft.areaPreference) {
    const matchedArea = AREA_OPTIONS.find((item) => item.id === draft.areaPreference);
    if (matchedArea) {
      next.area = matchedArea.id;
      if (next.locationSource !== 'gps') {
        next.coordinates = { lat: matchedArea.lat, lng: matchedArea.lng };
      }
    }
  }
  if (Number.isFinite(Number(draft.radiusKm))) {
    next.radiusKm = Number(draft.radiusKm);
  }
  if (Number.isFinite(Number(draft.budgetAmount)) && Number(draft.budgetAmount) > 0) {
    next.budgetAmount = Number(draft.budgetAmount);
    next.budgetMode = draft.budgetMode === 'total' ? 'total' : 'perPerson';
  }
  if (Number.isInteger(Number(draft.dinerCount)) && Number(draft.dinerCount) >= 1) {
    next.dinerCount = Number(draft.dinerCount);
  }
  if (Number.isFinite(Number(draft.minRating))) {
    next.ratingFilter = Number(draft.minRating);
  }
  if (typeof draft.openNow === 'boolean') {
    next.openNow = draft.openNow;
  }

  // Distinguish explicit cold-start candidate from silently missing fields (P0-04):
  // Only mark coldStartCandidate flag; user still explicitly confirms cold-start or edits chips.
  next.isColdStartCandidate = Boolean(draft.isColdStartCandidate);
  if (next.isColdStartCandidate && next.cuisines.length === 0 && next.flavors.length === 0) {
    next.confirmedColdStart = true;
  } else if (next.cuisines.length > 0 || next.flavors.length > 0) {
    next.confirmedColdStart = false;
  }

  return next;
}

export function validateRecommendationInput(rawInput = {}) {
  const errors = {};
  const mode = rawInput.mode === 'direct' ? 'direct' : 'recommendation';
  const query = normalizeOptionalQuery(rawInput.query);
  const cuisines = Array.isArray(rawInput.cuisines) ? rawInput.cuisines.filter(Boolean) : [];
  const flavors = Array.isArray(rawInput.flavors) ? rawInput.flavors.filter(Boolean) : [];
  const confirmedColdStart = Boolean(rawInput.confirmedColdStart);
  const hasExplicitPreferences = cuisines.length > 0 || flavors.length > 0;

  if (mode === 'direct') {
    if (!query) {
      errors.query = 'Chế độ Tìm theo món yêu cầu nhập tên món hoặc loại món cần tìm.';
    }
  } else {
    if (!confirmedColdStart && !hasExplicitPreferences && !query) {
      errors.preferences =
        'Hãy mô tả nhu cầu, chọn ít nhất 1 nhóm món/khẩu vị, hoặc xác nhận chế độ Cold-start (chưa có ưu tiên).';
    }
    if (hasExplicitPreferences && !rawInput.consentPreferences) {
      errors.consentPreferences =
        'Cần đồng ý sử dụng thông tin sở thích tạm thời cho phiên gợi ý này (BR-01).';
    }
  }

  const dinerCount = Number(rawInput.dinerCount);
  if (!Number.isInteger(dinerCount) || dinerCount < 1 || dinerCount > 50) {
    errors.dinerCount = 'Số người ăn phải là số nguyên từ 1 đến 50.';
  }

  const radiusKm = Number(rawInput.radiusKm);
  if (!Number.isFinite(radiusKm) || radiusKm < 0.2 || radiusKm > 20) {
    errors.radiusKm = 'Bán kính tìm kiếm phải nằm trong khoảng 0,2 km đến 20 km.';
  }

  if (rawInput.budgetAmount !== null && rawInput.budgetAmount !== '' && rawInput.budgetAmount !== undefined) {
    const budgetVal = Number(rawInput.budgetAmount);
    if (!Number.isFinite(budgetVal) || budgetVal < 20000 || budgetVal > 10000000) {
      errors.budgetAmount = 'Ngân sách phải từ 20.000đ đến 10.000.000đ (hoặc để trống nếu chưa giới hạn).';
    }
  }

  return {
    isValid: Object.keys(errors).length === 0,
    errors,
  };
}

export function buildSearchContext(rawInput = {}) {
  const validation = validateRecommendationInput(rawInput);
  if (!validation.isValid) {
    const firstError = Object.values(validation.errors)[0];
    const error = new Error(firstError);
    error.fieldErrors = validation.errors;
    throw error;
  }

  const mode = rawInput.mode === 'direct' ? 'direct' : 'recommendation';
  const query = normalizeOptionalQuery(rawInput.query);
  const dinerCount = Number(rawInput.dinerCount);
  const radiusKm = Number(rawInput.radiusKm);
  const budgetMode = rawInput.budgetMode === 'total' ? 'total' : 'perPerson';

  const hasBudget =
    rawInput.budgetAmount !== null &&
    rawInput.budgetAmount !== '' &&
    rawInput.budgetAmount !== undefined &&
    Number.isFinite(Number(rawInput.budgetAmount));

  const rawBudgetAmount = hasBudget ? Math.round(Number(rawInput.budgetAmount)) : null;
  const perPersonBudget =
    rawBudgetAmount === null
      ? null
      : budgetMode === 'perPerson'
        ? rawBudgetAmount
        : Math.round(rawBudgetAmount / dinerCount);
  const totalBudget =
    rawBudgetAmount === null
      ? null
      : budgetMode === 'total'
        ? rawBudgetAmount
        : rawBudgetAmount * dinerCount;

  const confirmedColdStart = Boolean(rawInput.confirmedColdStart);
  const cuisines = confirmedColdStart
    ? []
    : (Array.isArray(rawInput.cuisines) ? rawInput.cuisines.filter(Boolean) : []);
  const flavors = confirmedColdStart
    ? []
    : (Array.isArray(rawInput.flavors) ? rawInput.flavors.filter(Boolean) : []);

  const consentHistory = Boolean(rawInput.consentHistory);
  const rawHistory = Array.isArray(rawInput.historyItems)
    ? rawInput.historyItems.map((item) => String(item).trim()).filter(Boolean)
    : [];
  const permittedHistory = consentHistory && rawHistory.length > 0 ? rawHistory : null;
  const isColdStart = confirmedColdStart || (cuisines.length === 0 && flavors.length === 0 && permittedHistory === null);

  const selectedAreaOption =
    AREA_OPTIONS.find((item) => item.id === rawInput.area) ?? AREA_OPTIONS[0];
  const suppliedCoordinates = rawInput.coordinates;
  const coordinates = Number.isFinite(suppliedCoordinates?.lat) && Number.isFinite(suppliedCoordinates?.lng)
    ? suppliedCoordinates
    : selectedAreaOption;
  const ratingFilterValue =
    rawInput.ratingFilter === null ||
    rawInput.ratingFilter === '' ||
    rawInput.ratingFilter === 'none' ||
    rawInput.ratingFilter === undefined
      ? null
      : Number(rawInput.ratingFilter);

  return {
    mode,
    query,
    preferences:
      mode === 'direct' && cuisines.length === 0 && flavors.length === 0 && permittedHistory === null
        ? null
        : {
            cuisines,
            flavors,
            occasion: confirmedColdStart ? null : (rawInput.occasion || null),
            historyItems: permittedHistory,
            isColdStart,
          },
    location: {
      source: rawInput.locationSource === 'gps' && rawInput.consentGps ? 'gps' : 'map',
      area: selectedAreaOption.id,
      coordinates: {
        lat: coordinates.lat,
        lng: coordinates.lng,
      },
    },
    searchArea: {
      type: 'radius',
      radiusKm,
      areaLabel: selectedAreaOption.label,
    },
    budget:
      rawBudgetAmount === null
        ? null
        : {
            amount: rawBudgetAmount,
            mode: budgetMode,
            perPersonBudget,
            totalBudget,
          },
    dinerCount,
    time: rawInput.time || 'lunch',
    ratingFilter: Number.isFinite(ratingFilterValue) ? ratingFilterValue : null,
    openNow: Boolean(rawInput.openNow),
    consent: {
      preferences: Boolean(rawInput.consentPreferences && (cuisines.length > 0 || flavors.length > 0)),
      eatingHistory: consentHistory,
      locationGps: Boolean(rawInput.consentGps && rawInput.locationSource === 'gps'),
    },
    candidateSource: rawInput.candidateSource ?? undefined,
  };
}
