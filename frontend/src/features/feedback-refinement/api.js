import { postJson } from '../../core/api-client.js';

function areaFromAddress(address) {
  const parts = String(address ?? '').split(',').map((part) => part.trim()).filter(Boolean);
  return parts.length > 1 ? parts.at(-2) : (parts[0] ?? 'Chưa rõ khu vực');
}

function normalizeRefinedItem(item) {
  const restaurant = item.restaurant ?? {};
  return {
    ...item,
    restaurant: {
      ...restaurant,
      area: areaFromAddress(restaurant.address),
      matchingDishes: (restaurant.matchingDishes ?? []).map((dish) => dish.name ?? dish),
    },
    reviewSummary: item.reviewSummary ?? restaurant.reviewSummary ?? null,
  };
}

export async function submitDataCorrection(payload) {
  return postJson('/api/v1/feedback', payload, { timeoutMs: 15000 });
}

export async function refineRecommendations(payload) {
  const response = await postJson('/api/v1/recommendations/refine', payload, {
    timeoutMs: 20000,
  });
  return {
    ...response,
    items: (response?.items ?? []).map(normalizeRefinedItem),
  };
}
