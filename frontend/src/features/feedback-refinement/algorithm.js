export const FEEDBACK_OPTIONS = Object.freeze({
  result: [
    { value: 'want_vegetarian', label: 'Tôi muốn ưu tiên món chay', kind: 'session_refinement' },
    { value: 'change_dish', label: 'Đổi món đang muốn tìm', kind: 'session_refinement' },
    { value: 'change_flavor', label: 'Đổi khẩu vị mong muốn', kind: 'session_refinement' },
  ],
  restaurant: [
    { value: 'too_far', label: 'Quán này quá xa', kind: 'session_refinement' },
    { value: 'too_expensive', label: 'Quán này vượt ngân sách', kind: 'session_refinement' },
    { value: 'exclude_restaurant', label: 'Không hiển thị quán này trong phiên', kind: 'session_refinement' },
    { value: 'incorrect_menu', label: 'Menu chưa chính xác', kind: 'data_correction' },
    { value: 'incorrect_price', label: 'Giá chưa chính xác', kind: 'data_correction' },
    { value: 'incorrect_location', label: 'Vị trí quán chưa chính xác', kind: 'data_correction' },
    { value: 'incorrect_restaurant_info', label: 'Thông tin quán chưa chính xác', kind: 'data_correction' },
    { value: 'inappropriate_review_warning', label: 'Cảnh báo review chưa phù hợp', kind: 'data_correction' },
  ],
});

export function feedbackOptionsForTarget(targetId) {
  return targetId === 'ranked-list' ? FEEDBACK_OPTIONS.result : FEEDBACK_OPTIONS.restaurant;
}

export function buildFeedbackSubmission({
  decisionRunId,
  targetId,
  feedbackType,
  description,
  evidencePath,
}) {
  const option = feedbackOptionsForTarget(targetId).find((item) => item.value === feedbackType);
  if (!option) throw new Error('Loại phản hồi không phù hợp với đối tượng đã chọn.');
  if (option.kind !== 'data_correction') {
    throw new Error('Phản hồi điều chỉnh phiên phải dùng refinement.');
  }
  if (!description?.trim()) {
    throw new Error('Hãy mô tả ngắn thông tin chưa chính xác để nhóm có thể xác minh.');
  }
  const targetType = {
    incorrect_location: 'location',
    inappropriate_review_warning: 'review_warning',
  }[feedbackType] ?? 'restaurant';
  return {
    decisionRunId,
    feedback: {
      kind: option.kind,
      actorType: 'user',
      targetType,
      targetId,
      feedbackType,
      description: description.trim(),
      evidencePath: evidencePath?.trim() || null,
    },
  };
}

export function buildRefinementRequest({
  decisionRunId,
  targetId,
  feedbackType,
  description,
  extraValue,
  searchContext,
}) {
  const option = feedbackOptionsForTarget(targetId).find((item) => item.value === feedbackType);
  if (!option) throw new Error('Loại phản hồi không phù hợp với đối tượng đã chọn.');
  if (option.kind !== 'session_refinement') {
    throw new Error('Phản hồi sửa dữ liệu phải được gửi để chờ xác minh.');
  }

  const contextPatch = {};
  const normalizedExtra = extraValue?.trim();
  if (feedbackType === 'change_dish') {
    if (!normalizedExtra) throw new Error('Hãy nhập món ăn mới.');
    contextPatch.query = normalizedExtra;
  }
  if (feedbackType === 'change_flavor') {
    if (!normalizedExtra) throw new Error('Hãy nhập khẩu vị mới.');
    const existing = searchContext?.preferences?.flavors ?? [];
    contextPatch.preferences = { flavors: [...new Set([...existing, normalizedExtra])] };
  }
  if (feedbackType === 'too_far' && normalizedExtra) {
    const radiusKm = Number(normalizedExtra);
    if (!Number.isFinite(radiusKm) || radiusKm <= 0 || radiusKm > 20) {
      throw new Error('Bán kính mới phải lớn hơn 0 và không quá 20 km.');
    }
    contextPatch.searchArea = { mode: 'circle', radiusKm, bounds: null };
  }
  if (feedbackType === 'too_expensive' && normalizedExtra) {
    const amount = Number(normalizedExtra);
    if (!Number.isFinite(amount) || amount < 0) throw new Error('Ngân sách mới không hợp lệ.');
    const mode = searchContext?.budget?.mode ?? 'perPerson';
    const dinerCount = searchContext?.dinerCount ?? 1;
    contextPatch.budget = {
      mode,
      amount,
      perPersonBudget: mode === 'perPerson' ? amount : Math.floor(amount / dinerCount),
      totalBudget: mode === 'total' ? amount : amount * dinerCount,
    };
  }

  return {
    parentDecisionRunId: decisionRunId,
    feedback: {
      kind: option.kind,
      actorType: 'user',
      targetType: targetId === 'ranked-list' ? 'result_relevance' : 'restaurant',
      targetId,
      feedbackType,
      description: description?.trim() || null,
      evidencePath: null,
    },
    contextPatch,
    excludedRestaurantIds: [],
  };
}

export function refinementSummaryText(summary) {
  if (!summary) return '';
  const parts = [];
  if (summary.removedRestaurantIds?.length) {
    parts.push(`Đã bỏ ${summary.removedRestaurantIds.length} quán`);
  }
  if (summary.addedRestaurantIds?.length) {
    parts.push(`thêm ${summary.addedRestaurantIds.length} quán`);
  }
  if (summary.previousTopRestaurantId !== summary.newTopRestaurantId) {
    parts.push('quán đứng đầu đã thay đổi');
  }
  return parts.length ? `${parts.join(', ')}.` : 'Đã tính lại thứ hạng với điều kiện mới.';
}
