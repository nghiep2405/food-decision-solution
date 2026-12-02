import test from 'node:test';
import assert from 'node:assert/strict';

import {
  applyParsedDraftToState,
  buildSearchContext,
  validateRecommendationInput,
} from '../src/features/recommendation/algorithm.js';
import { toRecommendationRequest } from '../src/features/recommendation/api.js';

test('confirmed cold-start passes validation without preferences or fake consent (P0-04)', () => {
  const coldStartState = {
    mode: 'recommendation',
    query: '',
    cuisines: [],
    flavors: [],
    confirmedColdStart: true,
    dinerCount: 2,
    radiusKm: 5,
    budgetAmount: null,
    budgetMode: 'perPerson',
    area: 'Quận 1',
    coordinates: { lat: 10.7718, lng: 106.6983 },
    consentPreferences: false,
    consentHistory: false,
    consentGps: false,
  };

  const validation = validateRecommendationInput(coldStartState);
  assert.equal(validation.isValid, true);

  const ctx = buildSearchContext(coldStartState);
  const apiPayload = toRecommendationRequest(ctx);

  assert.equal(apiPayload.mode, 'recommendation');
  assert.equal(apiPayload.query, null);
  assert.equal(apiPayload.preferences.isColdStart, true);
  assert.deepEqual(apiPayload.preferences.cuisines, []);
  assert.equal(apiPayload.consent.preferences, false);
});

test('unconfirmed empty form is distinguished from confirmed cold-start and rejected (P0-04)', () => {
  const missingState = {
    mode: 'recommendation',
    query: '',
    cuisines: [],
    flavors: [],
    confirmedColdStart: false,
    dinerCount: 1,
    radiusKm: 5,
    consentPreferences: false,
  };

  const validation = validateRecommendationInput(missingState);
  assert.equal(validation.isValid, false);
  assert.ok(validation.errors.preferences);
});

test('applyParsedDraftToState populates extracted fields without auto-enabling consent (P0-03)', () => {
  const initialState = {
    mode: 'recommendation',
    query: '',
    cuisines: [],
    flavors: [],
    occasion: 'an-trua-nhanh',
    time: 'lunch',
    area: 'all',
    locationSource: 'map',
    coordinates: { lat: 10.7731, lng: 106.698 },
    radiusKm: 5,
    budgetAmount: null,
    budgetMode: 'perPerson',
    dinerCount: 1,
    ratingFilter: null,
    openNow: false,
    confirmedColdStart: false,
    consentPreferences: false,
    consentHistory: false,
    consentGps: false,
  };

  const parsedResponse = {
    parseRunId: 'parse-test-01',
    originalText: 'Tối đi nhóm 4 người quanh Quận 3, thích món Việt đậm đà tầm 120k mỗi người',
    searchContextDraft: {
      mode: 'recommendation',
      query: null,
      cuisines: ['com-viet'],
      flavors: ['dam-da'],
      occasion: 'hop-nhom-ban',
      time: 'dinner',
      areaPreference: 'Quận 3',
      radiusKm: 4,
      budgetAmount: 120000,
      budgetMode: 'perPerson',
      perPersonBudget: 120000,
      totalBudget: 480000,
      dinerCount: 4,
      minRating: 4.0,
      openNow: true,
      isColdStartCandidate: false,
      negatedTerms: [],
    },
  };

  const merged = applyParsedDraftToState(initialState, parsedResponse);
  assert.deepEqual(merged.cuisines, ['com-viet']);
  assert.deepEqual(merged.flavors, ['dam-da']);
  assert.equal(merged.area, 'Quận 3');
  assert.equal(merged.budgetAmount, 120000);
  assert.equal(merged.dinerCount, 4);
  // Consent flags MUST remain false until user explicitly checks them
  assert.equal(merged.consentPreferences, false);
  assert.equal(merged.consentHistory, false);
  assert.equal(merged.consentGps, false);
});

test('same direct request through Direct Search adapter and Conversational adapter produces equivalent SearchContext JSON (P1-06)', () => {
  const directUiContext = {
    mode: 'direct',
    query: 'bún bò Huế',
    area: 'Quận 1',
    searchCenter: { lat: 10.7718, lng: 106.6983 },
    location: null,
    routeOrigin: null,
    searchArea: { mode: 'circle', radiusKm: 5, bounds: null },
    budgetPerPerson: 90000,
    dinerCount: 1,
    time: 'lunch',
    minRating: 4,
    openNow: true,
    sortBy: 'recommended',
  };

  const conversationalDirectContext = buildSearchContext({
    mode: 'direct',
    query: '  bún   bò Huế ',
    cuisines: [],
    flavors: [],
    area: 'Quận 1',
    locationSource: 'map',
    coordinates: { lat: 10.7718, lng: 106.6983 },
    radiusKm: 5,
    budgetAmount: 90000,
    budgetMode: 'perPerson',
    dinerCount: 1,
    time: 'lunch',
    ratingFilter: 4,
    openNow: true,
    consentPreferences: false,
    consentHistory: false,
    consentGps: false,
  });

  const payloadFromDirectUi = toRecommendationRequest(directUiContext);
  const payloadFromConversational = toRecommendationRequest(conversationalDirectContext);

  assert.deepEqual(payloadFromConversational, payloadFromDirectUi);
});
