import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildFeedbackSubmission,
  buildRefinementRequest,
  feedbackOptionsForTarget,
  refinementSummaryText,
} from '../src/features/feedback-refinement/algorithm.js';
import { resolveSubmittedForm } from '../src/features/feedback-refinement/view.js';

const searchContext = {
  mode: 'recommendation',
  query: '',
  preferences: { cuisines: ['vietnamese'], flavors: ['spicy'] },
  searchArea: { mode: 'circle', radiusKm: 6, bounds: null },
  budget: {
    mode: 'perPerson', amount: 100000,
    perPersonBudget: 100000, totalBudget: 200000,
  },
  dinerCount: 2,
};

test('restaurant and whole-result feedback expose separate valid choices', () => {
  assert.ok(feedbackOptionsForTarget('ranked-list').every((item) => item.kind === 'session_refinement'));
  assert.ok(feedbackOptionsForTarget('quan-a').some((item) => item.value === 'incorrect_price'));
});

test('too expensive without a new amount excludes only the selected restaurant', () => {
  const payload = buildRefinementRequest({
    decisionRunId: 'decision-1',
    targetId: 'quan-a',
    feedbackType: 'too_expensive',
    description: '',
    extraValue: '',
    searchContext,
  });
  assert.equal(payload.parentDecisionRunId, 'decision-1');
  assert.equal(payload.feedback.targetType, 'restaurant');
  assert.deepEqual(payload.contextPatch, {});
});

test('explicit budget and flavor values become controlled context patches', () => {
  const budgetPayload = buildRefinementRequest({
    decisionRunId: 'decision-1',
    targetId: 'quan-a',
    feedbackType: 'too_expensive',
    extraValue: '80000',
    searchContext,
  });
  assert.equal(budgetPayload.contextPatch.budget.perPersonBudget, 80000);
  assert.equal(budgetPayload.contextPatch.budget.totalBudget, 160000);

  const flavorPayload = buildRefinementRequest({
    decisionRunId: 'decision-1',
    targetId: 'ranked-list',
    feedbackType: 'change_flavor',
    extraValue: 'ít cay',
    searchContext,
  });
  assert.deepEqual(flavorPayload.contextPatch.preferences.flavors, ['spicy', 'ít cay']);
});

test('change dish submits the form target and builds a query patch', () => {
  const form = { closest: (selector) => (selector === 'form' ? form : null) };
  const delegatedContainer = { closest: () => null };
  assert.equal(resolveSubmittedForm({
    target: form,
    currentTarget: delegatedContainer,
  }), form);

  const payload = buildRefinementRequest({
    decisionRunId: 'decision-1',
    targetId: 'ranked-list',
    feedbackType: 'change_dish',
    extraValue: 'bánh canh',
    searchContext,
  });
  assert.equal(payload.contextPatch.query, 'bánh canh');
  assert.equal(payload.feedback.targetType, 'result_relevance');
});

test('data correction remains separate and requires a verification description', () => {
  assert.throws(() => buildFeedbackSubmission({
    decisionRunId: 'decision-1',
    targetId: 'quan-a',
    feedbackType: 'incorrect_price',
    description: '',
  }), /mô tả/);

  const payload = buildFeedbackSubmission({
    decisionRunId: 'decision-1',
    targetId: 'quan-a',
    feedbackType: 'incorrect_location',
    description: 'Ghim vị trí lệch cổng vào.',
  });
  assert.equal(payload.feedback.kind, 'data_correction');
  assert.equal(payload.feedback.targetType, 'location');
});

test('change summary uses cautious, concise UI wording', () => {
  assert.match(refinementSummaryText({
    removedRestaurantIds: ['a'],
    addedRestaurantIds: ['b'],
    previousTopRestaurantId: 'a',
    newTopRestaurantId: 'b',
  }), /Đã bỏ 1 quán/);
});
