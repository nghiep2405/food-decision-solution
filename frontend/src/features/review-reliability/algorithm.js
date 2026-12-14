// src/features/review-reliability/algorithm.js

/**
 * Giả lập logic phân tích của Backend khi chạy ở chế độ Demo (không gọi API).
 * Hàm này trả về đối tượng khớp 100% với Data Contract `ReviewReliabilitySummary`.
 */

export function normalizeReviewOverview(overviewData = null, fallbackSummary = null) {
  const analysisSummary = overviewData?.analysisSummary ?? fallbackSummary ?? null;
  if (!overviewData && !analysisSummary) {
    return null;
  }

  const positive = Array.isArray(overviewData?.positive) ? overviewData.positive : [];
  const negative = Array.isArray(overviewData?.negative) ? overviewData.negative : [];
  const suspicious = Array.isArray(overviewData?.suspicious) ? overviewData.suspicious : [];
  const neutralCount = Number.isFinite(overviewData?.neutralCount) ? overviewData.neutralCount : 0;

  const counts = {
    positive: Number.isFinite(overviewData?.counts?.positive) ? overviewData.counts.positive : positive.length,
    negative: Number.isFinite(overviewData?.counts?.negative) ? overviewData.counts.negative : negative.length,
    neutral: Number.isFinite(overviewData?.counts?.neutral) ? overviewData.counts.neutral : neutralCount,
    suspicious: Number.isFinite(overviewData?.counts?.suspicious) ? overviewData.counts.suspicious : suspicious.length,
    total: Number.isFinite(overviewData?.counts?.total)
      ? overviewData.counts.total
      : (analysisSummary?.analyzedCount ?? 0),
  };

  return {
    restaurantId: overviewData?.restaurantId ?? null,
    positive,
    negative,
    suspicious,
    neutralCount,
    counts,
    analysisSummary,
    hasOverviewPanels: Boolean(overviewData),
  };
}

function hasAgentFeedback(summary) {
  if (!summary) return false;
  if (summary.usedAgent === false || summary.metadata?.usedAgent === false) return false;
  if (summary.agentStatus === 'unavailable' || summary.agentStatus === 'disconnected') return false;
  return Array.isArray(summary.reasons) && summary.reasons.length > 0;
}

export function buildCommentCatalog(overview = null, summary = null) {
  const agentConnected = hasAgentFeedback(summary);
  const agentReasons = Array.isArray(summary?.reasons) ? summary.reasons.filter(Boolean) : [];
  const signals = Array.isArray(summary?.signals) ? summary.signals : [];

  const byKey = new Map();

  function upsertItem(raw, sentimentGroup = null, isSuspiciousItem = false) {
    if (!raw) return;
    const reviewId = raw.reviewId ?? raw.id ?? null;
    const text = String(raw.textExcerpt ?? raw.text ?? '').trim();
    const rating = Number.isFinite(raw.rating) ? raw.rating : null;
    const key = reviewId ? `id:${reviewId}` : `txt:${text}|${rating ?? ''}|${raw.createdAt ?? ''}`;

    const existing = byKey.get(key) ?? {
      reviewId: reviewId ?? `comment-${byKey.size + 1}`,
      rating,
      star: rating != null ? Math.min(5, Math.max(1, Math.round(rating))) : null,
      text: text || 'Không có nội dung văn bản.',
      createdAt: raw.createdAt ?? null,
      sentimentGroup,
      isSuspicious: false,
      flags: new Set(),
      signalDetails: [],
      evidence: null,
      agentConnected,
      agentExplanation: null,
    };

    if (sentimentGroup && !existing.sentimentGroup) {
      existing.sentimentGroup = sentimentGroup;
    }
    if (isSuspiciousItem) {
      existing.isSuspicious = true;
    }
    if (Array.isArray(raw.flags)) {
      raw.flags.forEach((f) => existing.flags.add(f));
    }
    if (raw.evidence && !existing.evidence) {
      existing.evidence = raw.evidence;
    }
    if (raw.agentExplanation && !existing.agentExplanation) {
      existing.agentExplanation = raw.agentExplanation;
    }

    byKey.set(key, existing);
  }

  (overview?.positive ?? []).forEach((item) => upsertItem(item, 'positive', false));
  (overview?.negative ?? []).forEach((item) => upsertItem(item, 'negative', false));
  (overview?.suspicious ?? []).forEach((item) => upsertItem(item, 'suspicious', true));

  // Đối chiếu thêm tín hiệu từ summary.signals để không sót review bất thường
  signals.forEach((signal) => {
    const ids = [
      ...(signal.reviewId ? [signal.reviewId] : []),
      ...(Array.isArray(signal.reviewIds) ? signal.reviewIds : []),
    ];
    ids.forEach((id) => {
      const key = `id:${id}`;
      const target = byKey.get(key);
      const inferredFlags = Array.isArray(signal.flags) && signal.flags.length
        ? signal.flags
        : (signal.method === 'textSimilarity' ? ['duplicateContent'] : ['metadataOutlier']);

      if (target) {
        target.isSuspicious = true;
        inferredFlags.forEach((f) => target.flags.add(f));
        if (signal.detail) target.signalDetails.push(signal.detail);
      } else {
        upsertItem(
          {
            reviewId: id,
            rating: Number.isFinite(signal.rating) ? signal.rating : null,
            textExcerpt: signal.textExcerpt ?? '',
            flags: inferredFlags,
            evidence: signal.detail ?? null,
          },
          'suspicious',
          true,
        );
      }
    });
  });

  return [...byKey.values()].map((item) => {
    const flags = [...item.flags];
    let agentExplanation = item.agentExplanation;

    if (item.isSuspicious && !agentExplanation && agentConnected) {
      const matchedReason = agentReasons.find((r) => r.includes(item.reviewId));
      agentExplanation = matchedReason ?? agentReasons[0] ?? null;
    }

    return {
      ...item,
      flags,
      agentConnected,
      agentExplanation: item.isSuspicious ? agentExplanation : null,
      rawSignalText: item.evidence || item.signalDetails.join(' ') || null,
    };
  });
}

export function filterComments(comments = [], criteria = {}) {
  const stars = Array.isArray(criteria.stars) ? criteria.stars.map(Number).filter(Number.isFinite) : [];
  const anomalies = Array.isArray(criteria.anomalies) ? criteria.anomalies.filter(Boolean) : [];

  return comments.filter((item) => {
    if (stars.length > 0 && !stars.includes(item.star)) {
      return false;
    }

    if (anomalies.length > 0) {
      if (!item.isSuspicious) return false;
      if (anomalies.includes('all_suspicious')) return true;
      return anomalies.some((flag) => item.flags.includes(flag));
    }

    return true;
  });
}

export function analyzeReviewReliabilityMock(reviews = [], method = 'combined') {
  const analyzedCount = reviews?.length || 0;
  const today = new Date().toISOString(); // Chuẩn ISO 8601 theo Data Contract

  const minRequired = method === 'metadataAnomaly' || method === 'combined' ? 4 : 2;
  if (analyzedCount < minRequired) {
    return {
      status: 'insufficient_evidence',
      riskLevel: null,
      confidence: null,
      reasons: [],
      methods: [method],
      analyzedCount,
      evidenceStatus: 'insufficient_evidence',
      analyzedAt: today,
    };
  }

  const reasons = [];
  let riskScore = 0;

  // 1. Giả lập thuật toán phát hiện mâu thuẫn Text-Rating
  const negativeWords = ['tệ', 'dở', 'chán', 'thất vọng', 'kém'];
  let conflictCount = 0;
  reviews.forEach(r => {
    const text = (r.text || '').toLowerCase();
    // Chấm sao cao nhưng lại dùng từ tiêu cực
    if (r.rating >= 4 && negativeWords.some(w => text.includes(w))) {
      conflictCount++;
    }
  });

  if (conflictCount > 0) {
    reasons.push(`Có ${conflictCount} đánh giá mang mâu thuẫn giữa nội dung và điểm số.`);
    riskScore += 2;
  }

  // 2. Giả lập thuật toán Text Similarity (Trùng lặp nội dung)
  const texts = reviews.map(r => (r.text || '').trim().toLowerCase()).filter(t => t.length > 5);
  const uniqueTexts = new Set(texts);
  const duplicateCount = texts.length - uniqueTexts.size;
  
  if (duplicateCount >= 2) {
    reasons.push('Phát hiện các cụm đánh giá có nội dung trùng lặp hoặc giống nhau bất thường.');
    riskScore += 3;
  }
  
  // 3. Giả lập nhận diện Burst Pattern (Đăng dồn dập)
  if (analyzedCount >= 5 && duplicateCount >= 3) {
    reasons.push('Thời gian đăng các bài đánh giá quá sát nhau so với thông thường.');
    riskScore += 2;
  }

  // Xếp loại rủi ro
  let riskLevel = 'low';
  let status = 'normal';
  let confidence = 0.95;

  if (riskScore >= 4) {
    riskLevel = 'high';
    status = 'potentially_suspicious';
    confidence = 0.88;
  } else if (riskScore > 0) {
    riskLevel = 'medium';
    status = 'potentially_suspicious';
    confidence = 0.75;
  } else {
    // Fix 2: Khôi phục lại lý do cho kịch bản Bình Thường để không bị khung trắng
    reasons.push('Phân bố đánh giá tự nhiên, nội dung đa dạng và nhất quán.');
  }

  return {
    status,
    riskLevel,
    confidence,
    reasons,
    methods: method === 'combined' ? ['textSimilarity', 'metadataAnomaly'] : [method],
    analyzedCount,
    evidenceStatus: 'sufficient',
    analyzedAt: today,
  };
}