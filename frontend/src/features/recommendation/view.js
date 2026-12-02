import { escapeHtml, formatVnd } from '../../core/dom.js';
import {
  applyParsedDraftToState,
  buildSearchContext,
  validateRecommendationInput,
} from './algorithm.js';
import { parseNaturalRequest } from './api.js';
import { requestUserLocation } from '../search-area/geolocation.js';
import {
  AREA_OPTIONS,
  CUISINE_OPTIONS,
  FLAVOR_TAGS,
  OCCASION_OPTIONS,
  SUGGESTION_CHIPS,
  TIME_CONTEXTS,
} from './options.js';

function createInitialState(initialDraft = null) {
  const base = {
    mode: 'recommendation',
    naturalText: '',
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
    isColdStartCandidate: false,
    negatedTerms: [],
    parsedDraft: null,
    parsedMode: null,
    consentPreferences: false,
    consentHistory: false,
    consentGps: false,
    historyItems: [],
  };
  return initialDraft ? applyParsedDraftToState(base, initialDraft) : base;
}

export function createRecommendationView({
  onSubmit,
  onSwitchMode,
  onParseRequest = parseNaturalRequest,
  initialDraft = null,
} = {}) {
  let root = null;
  let state = createInitialState(initialDraft);
  let fieldErrors = {};
  let parseError = null;
  let isParsing = false;
  let isAdvancedOpen = false;
  let gpsStatus = 'idle'; // 'idle' | 'granted' | 'denied'
  let isSubmitting = false;

  function renderColdStartBanner() {
    if (state.confirmedColdStart) {
      return `
        <div class="recommendation-notice recommendation-notice--info" role="status" data-role="cold-start-banner">
          <span class="recommendation-notice__badge" aria-hidden="true">Cold-start</span>
          <div>
            <strong>Đã xác nhận chế độ Chưa có ưu tiên (Confirmed Cold-start)</strong>
            <div>Hệ thống gợi ý các lựa chọn phổ biến, đáng tin cậy trong bán kính đã chọn mà không giả định hay tự bịa sở thích cá nhân.</div>
          </div>
        </div>
      `;
    }

    if (state.consentHistory && state.historyItems.length > 0) {
      return `
        <div class="recommendation-notice recommendation-notice--success" role="status" data-role="cold-start-banner">
          <span class="recommendation-notice__badge" aria-hidden="true">Cá nhân hóa</span>
          <div>
            <strong>Đang kết hợp lịch sử ăn uống được cấp phép (${state.historyItems.length} món)</strong>
            <div>Các món bạn từng thích (${escapeHtml(state.historyItems.join(', '))}) sẽ được dùng làm tín hiệu cộng thêm khi xếp hạng.</div>
          </div>
        </div>
      `;
    }

    return `
      <div class="recommendation-notice recommendation-notice--info" role="status" data-role="cold-start-banner">
        <span class="recommendation-notice__badge" aria-hidden="true">Phiên hiện tại</span>
        <div>
          <strong>Chỉ dùng sở thích & bối cảnh bạn xác nhận ở trên</strong>
          <div>Không tự suy đoán lịch sử ăn uống khi chưa được cấp phép (BR-01).</div>
        </div>
      </div>
    `;
  }

  function renderGpsNotice() {
    if (gpsStatus === 'denied') {
      return `
        <div class="recommendation-notice recommendation-notice--warning" role="alert" data-role="gps-status">
          <span class="recommendation-notice__badge" aria-hidden="true">!</span>
          <div>
            <strong>Quyền truy cập GPS bị từ chối</strong>
            <div>Theo BR-01, bạn vẫn có thể chọn khu vực tìm kiếm thủ công bên dưới để tiếp tục.</div>
          </div>
        </div>
      `;
    }
    if (gpsStatus === 'granted' && state.locationSource === 'gps') {
      return `
        <div class="recommendation-notice recommendation-notice--success" role="status" data-role="gps-status">
          <span class="recommendation-notice__badge" aria-hidden="true">GPS</span>
          <div>
            <strong>Đã nhận tọa độ GPS của thiết bị</strong>
            <div>Khoảng cách di chuyển được tính từ vị trí GPS bạn vừa cho phép.</div>
          </div>
        </div>
      `;
    }
    return '';
  }

  function renderParsedPreview() {
    const draftResp = state.parsedDraft;
    const extractedChips = [];

    const modeBadge = state.parsedMode === 'direct'
      ? '<span class="recommendation-mode-pill recommendation-mode-pill--direct">Phát hiện ý định: Tìm theo món (Direct)</span>'
      : state.parsedMode === 'recommendation'
        ? '<span class="recommendation-mode-pill recommendation-mode-pill--rec">Chế độ: Gợi ý cá nhân hóa</span>'
        : draftResp
          ? '<span class="recommendation-mode-pill recommendation-mode-pill--ambiguous">Cần bạn xác nhận chế độ</span>'
          : '';

    if (state.query) {
      extractedChips.push(`
        <button type="button" class="recommendation-extracted-chip" data-action="clear-chip" data-chip-type="query" title="Bấm để xóa món gợi ý">
          <span>Món/Từ khóa: <strong>${escapeHtml(state.query)}</strong></span>
          <span aria-hidden="true">×</span>
        </button>
      `);
    }
    for (const cid of state.cuisines) {
      const label = CUISINE_OPTIONS.find((c) => c.id === cid)?.label ?? cid;
      extractedChips.push(`
        <button type="button" class="recommendation-extracted-chip" data-action="clear-chip" data-chip-type="cuisine" data-chip-value="${escapeHtml(cid)}" title="Bấm để bỏ nhóm món này">
          <span>${escapeHtml(label)}</span>
          <span aria-hidden="true">×</span>
        </button>
      `);
    }
    for (const fid of state.flavors) {
      const label = FLAVOR_TAGS.find((f) => f.id === fid)?.label ?? fid;
      extractedChips.push(`
        <button type="button" class="recommendation-extracted-chip" data-action="clear-chip" data-chip-type="flavor" data-chip-value="${escapeHtml(fid)}" title="Bấm để bỏ khẩu vị này">
          <span>${escapeHtml(label)}</span>
          <span aria-hidden="true">×</span>
        </button>
      `);
    }
    if (state.budgetAmount) {
      extractedChips.push(`
        <button type="button" class="recommendation-extracted-chip" data-action="clear-chip" data-chip-type="budget" title="Bấm để bỏ giới hạn ngân sách">
          <span>Ngân sách: <strong>${formatVnd(Number(state.budgetAmount))}</strong> (${state.budgetMode === 'total' ? 'tổng bàn' : 'mỗi người'})</span>
          <span aria-hidden="true">×</span>
        </button>
      `);
    }
    if (state.dinerCount > 1) {
      extractedChips.push(`
        <span class="recommendation-extracted-chip recommendation-extracted-chip--static">
          <span>Số người: <strong>${state.dinerCount}</strong></span>
        </span>
      `);
    }
    if (state.area !== 'all') {
      extractedChips.push(`
        <button type="button" class="recommendation-extracted-chip" data-action="clear-chip" data-chip-type="area" title="Đặt lại về Trung tâm TP.HCM">
          <span>Khu vực: <strong>${escapeHtml(state.area)}</strong></span>
          <span aria-hidden="true">×</span>
        </button>
      `);
    }

    const questions = draftResp?.clarificationQuestions ?? [];
    const negatedNotice = state.negatedTerms.length > 0
      ? `<p class="recommendation-negation-note">Đã ghi nhận điều kiện loại trừ: <strong>không chọn ${escapeHtml(state.negatedTerms.join(', '))}</strong>.</p>`
      : '';

    const directSwitchCallout = state.parsedMode === 'direct' && state.query
      ? `
        <div class="recommendation-notice recommendation-notice--info" data-role="direct-intent-callout">
          <span class="recommendation-notice__badge" aria-hidden="true">Direct</span>
          <div>
            <strong>Bạn đã nêu rõ món “${escapeHtml(state.query)}”</strong>
            <div>Bạn có thể chuyển sang màn hình <em>Tìm theo món trên bản đồ</em> để lọc cứng đúng món này, hoặc giữ ở đây như một gợi ý mềm.</div>
            <div class="recommendation-inline-actions">
              <button type="button" class="recommendation-btn recommendation-btn--secondary" data-action="confirm-switch-direct">
                Mở Tìm theo món “${escapeHtml(state.query)}” trên bản đồ →
              </button>
              <button type="button" class="recommendation-btn recommendation-btn--outline" data-action="keep-soft-recommendation">
                Giữ làm gợi ý mềm (Recommendation)
              </button>
            </div>
          </div>
        </div>
      `
      : '';

    const clarificationBox = questions.length > 0
      ? `
        <div class="recommendation-notice recommendation-notice--warning" role="region" aria-label="Câu hỏi làm rõ yêu cầu" data-role="clarification-box">
          <span class="recommendation-notice__badge" aria-hidden="true">?</span>
          <div>
            <strong>Cần bạn xác nhận thêm trước khi tìm quán:</strong>
            <ul class="recommendation-clarification-list">
              ${questions.map((q) => `<li>${escapeHtml(q)}</li>`).join('')}
            </ul>
            <div class="recommendation-inline-actions">
              ${
                state.query
                  ? `<button type="button" class="recommendation-btn recommendation-btn--secondary" data-action="confirm-switch-direct">Tìm đúng quán có món “${escapeHtml(state.query)}”</button>`
                  : ''
              }
              <button type="button" class="recommendation-btn recommendation-btn--outline" data-action="enable-cold-start">
                Chạy gợi ý mở (Cold-start)
              </button>
            </div>
          </div>
        </div>
      `
      : '';

    if (!draftResp && extractedChips.length === 0 && !state.confirmedColdStart) {
      return '';
    }

    return `
      <div class="recommendation-preview-card" data-role="parsed-preview" aria-live="polite">
        <div class="recommendation-preview-card__top">
          <strong>Thông tin sẽ dùng để tìm & xếp hạng (có thể chỉnh bên dưới)</strong>
          ${modeBadge}
        </div>
        ${
          extractedChips.length > 0
            ? `<div class="recommendation-extracted-chips">${extractedChips.join('')}</div>`
            : '<p class="recommendation-block__hint">Chưa có nhãn sở thích cụ thể nào được chọn.</p>'
        }
        ${negatedNotice}
        ${directSwitchCallout}
        ${clarificationBox}
      </div>
    `;
  }

  function renderTemplate() {
    const timeObj = TIME_CONTEXTS.find((t) => t.id === state.time) ?? TIME_CONTEXTS[1];
    const areaObj = AREA_OPTIONS.find((a) => a.id === state.area) ?? AREA_OPTIONS[0];
    const hasExplicitPreferences = !state.confirmedColdStart && (state.cuisines.length > 0 || state.flavors.length > 0);
    const budgetText =
      state.budgetAmount && Number.isFinite(Number(state.budgetAmount))
        ? `${formatVnd(Number(state.budgetAmount))} (${state.budgetMode === 'perPerson' ? 'mỗi người' : 'tổng bàn'})`
        : 'Chưa giới hạn (không lọc cứng)';

    return `
      <section class="recommendation-section" aria-labelledby="recommendation-page-title">
        <header class="recommendation-hero">
          <div>
            <p class="recommendation-hero__kicker">Gợi ý cá nhân hóa · Conversational Request</p>
            <h1 class="recommendation-hero__title" id="recommendation-page-title">Mô tả bữa ăn bạn đang tìm</h1>
            <p class="recommendation-hero__lead">
              Nhập bằng một câu tiếng Việt tự nhiên hoặc chọn gợi ý mẫu. Bạn luôn xem và chỉnh lại các tiêu chí được trích xuất trước khi hệ thống xếp hạng quán.
            </p>
          </div>
        </header>

        <div class="recommendation-workspace">
          <form class="recommendation-form-panel" data-role="recommendation-form" novalidate>
            <section class="recommendation-block" aria-labelledby="rec-step-nl">
              <div class="recommendation-block__header">
                <h2 class="recommendation-block__title" id="rec-step-nl">1. Nhập nhanh nhu cầu của bạn</h2>
                <span class="recommendation-block__indicator recommendation-block__indicator--required">Bước 1 · Trích xuất có kiểm chứng</span>
              </div>
              <p class="recommendation-block__hint" id="rec-nl-hint">
                Ví dụ: “Tối nay đi nhóm 4 người quanh Quận 1, thích món Việt đậm đà tầm 120k/người”.
              </p>

              <div class="recommendation-nl-box">
                <textarea
                  name="naturalText"
                  rows="2"
                  maxlength="500"
                  data-role="natural-input"
                  aria-describedby="rec-nl-hint"
                  placeholder="Nhập nhu cầu ăn uống của bạn bằng tiếng Việt..."
                >${escapeHtml(state.naturalText)}</textarea>
                <div class="recommendation-nl-box__actions">
                  <button
                    type="button"
                    class="recommendation-btn recommendation-btn--secondary"
                    data-action="parse-text"
                    ${isParsing ? 'disabled aria-busy="true"' : ''}
                  >
                    ${isParsing ? 'Đang phân tích câu yêu cầu…' : '✦ Phân tích yêu cầu'}
                  </button>
                  <span class="recommendation-nl-box__hint">Không tự động gửi tìm kiếm cho đến khi bạn bấm xác nhận.</span>
                </div>
              </div>

              <div class="recommendation-suggestion-bar" role="group" aria-label="Câu mẫu gợi ý nhanh">
                ${SUGGESTION_CHIPS.map(
                  (chip) => `
                    <button
                      type="button"
                      class="recommendation-suggestion-chip"
                      data-action="use-suggestion"
                      data-suggestion-text="${escapeHtml(chip.text)}"
                    >
                      ${escapeHtml(chip.label)}
                    </button>
                  `,
                ).join('')}
              </div>

              ${
                parseError
                  ? `<p class="recommendation-error-text" role="alert">${escapeHtml(parseError)}</p>`
                  : ''
              }

              ${renderParsedPreview()}
            </section>

            <section class="recommendation-block" aria-labelledby="rec-step-preferences">
              <div class="recommendation-block__header">
                <h2 class="recommendation-block__title" id="rec-step-preferences">2. Xác nhận sở thích hoặc chế độ Cold-start</h2>
                <span class="recommendation-block__indicator">Chỉnh trực tiếp nếu cần</span>
              </div>

              <label class="recommendation-coldstart-toggle ${state.confirmedColdStart ? 'recommendation-coldstart-toggle--active' : ''}">
                <input
                  type="checkbox"
                  name="confirmedColdStart"
                  data-role="confirmed-cold-start"
                  ${state.confirmedColdStart ? 'checked' : ''}
                />
                <span>
                  <strong>Tôi chưa có ưu tiên cụ thể — Chạy gợi ý người dùng mới (Cold-start)</strong>
                  <small>Hợp lệ ngay cả khi không chọn nhóm món hay khẩu vị; hệ thống không tự bịa sở thích.</small>
                </span>
              </label>

              <label class="recommendation-field recommendation-field--wide recommendation-soft-query">
                <span class="recommendation-field__label">
                  <span>Từ khóa món gợi ý mềm (tùy chọn)</span>
                  <small>Soft intent — không lọc cứng như Tìm theo món</small>
                </span>
                <input
                  type="search"
                  name="query"
                  maxlength="100"
                  value="${escapeHtml(state.query)}"
                  placeholder="Để trống hoặc nhập gợi ý nhẹ (VD: món cuốn, súp nóng…)"
                  data-role="field-soft-query"
                />
              </label>

              <fieldset class="recommendation-cuisine-grid" ${state.confirmedColdStart ? 'disabled' : ''} aria-describedby="${fieldErrors.preferences ? 'rec-error-preferences' : ''}">
                <legend class="recommendation-field__label">Nhóm món ưu tiên</legend>
                ${CUISINE_OPTIONS.map((cuisine) => {
                  const checked = !state.confirmedColdStart && state.cuisines.includes(cuisine.id);
                  return `
                    <label class="recommendation-cuisine-card ${checked ? 'recommendation-cuisine-card--checked' : ''}">
                      <input
                        type="checkbox"
                        name="cuisines"
                        value="${escapeHtml(cuisine.id)}"
                        ${checked ? 'checked' : ''}
                      />
                      <span class="recommendation-cuisine-card__body">
                        <strong>${escapeHtml(cuisine.label)}</strong>
                        <small>${escapeHtml(cuisine.hint)}</small>
                      </span>
                    </label>
                  `;
                }).join('')}
              </fieldset>

              <fieldset class="recommendation-chip-group" ${state.confirmedColdStart ? 'disabled' : ''}>
                <legend class="recommendation-field__label">Khẩu vị & không gian</legend>
                ${FLAVOR_TAGS.map((tag) => {
                  const checked = !state.confirmedColdStart && state.flavors.includes(tag.id);
                  return `
                    <label class="recommendation-chip ${checked ? 'recommendation-chip--checked' : ''}">
                      <input
                        type="checkbox"
                        name="flavors"
                        value="${escapeHtml(tag.id)}"
                        ${checked ? 'checked' : ''}
                      />
                      <span>${escapeHtml(tag.label)}</span>
                    </label>
                  `;
                }).join('')}
              </fieldset>

              ${
                fieldErrors.preferences
                  ? `<p class="recommendation-error-text" id="rec-error-preferences" role="alert">${escapeHtml(fieldErrors.preferences)}</p>`
                  : ''
              }
            </section>

            <details class="recommendation-advanced" data-role="advanced-details" ${isAdvancedOpen || fieldErrors.radiusKm || fieldErrors.budgetAmount || fieldErrors.dinerCount ? 'open' : ''}>
              <summary class="recommendation-advanced__summary">
                <span>Điều chỉnh thêm (Khu vực, bán kính ${state.radiusKm} km, ngân sách, số người, lọc rating)</span>
                <small>Mở để tùy chỉnh chi tiết</small>
              </summary>

              <div class="recommendation-advanced__body">
                <div class="recommendation-location-bar">
                  <button
                    type="button"
                    class="recommendation-btn recommendation-btn--secondary"
                    data-action="use-gps"
                  >
                    ⌖ Dùng GPS hiện tại
                  </button>
                </div>
                ${renderGpsNotice()}

                <div class="recommendation-fields-grid">
                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Thời điểm dùng bữa</span>
                      <small>Ngữ cảnh</small>
                    </span>
                    <select name="time" data-role="field-time">
                      ${TIME_CONTEXTS.map(
                        (item) => `
                          <option value="${escapeHtml(item.id)}" ${item.id === state.time ? 'selected' : ''}>
                            ${escapeHtml(item.label)}
                          </option>
                        `,
                      ).join('')}
                    </select>
                  </label>

                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Hoàn cảnh bữa ăn</span>
                      <small>Tùy chọn</small>
                    </span>
                    <select name="occasion" data-role="field-occasion">
                      ${OCCASION_OPTIONS.map(
                        (item) => `
                          <option value="${escapeHtml(item.id)}" ${item.id === state.occasion ? 'selected' : ''}>
                            ${escapeHtml(item.label)}
                          </option>
                        `,
                      ).join('')}
                    </select>
                  </label>

                  <label class="recommendation-field recommendation-field--wide">
                    <span class="recommendation-field__label">
                      <span>Khu vực tìm kiếm</span>
                      <small>${state.locationSource === 'gps' ? 'Đang lấy tâm từ GPS' : 'Chọn vùng thủ công'}</small>
                    </span>
                    <select name="area" data-role="field-area">
                      ${AREA_OPTIONS.map(
                        (item) => `
                          <option value="${escapeHtml(item.id)}" ${item.id === state.area ? 'selected' : ''}>
                            ${escapeHtml(item.label)}
                          </option>
                        `,
                      ).join('')}
                    </select>
                  </label>

                  <label class="recommendation-field recommendation-field--wide">
                    <span class="recommendation-field__label">
                      <span>Bán kính tối đa (Hard filter)</span>
                      <output data-role="radius-output">${state.radiusKm} km</output>
                    </span>
                    <input
                      type="range"
                      name="radiusKm"
                      min="0.5"
                      max="20"
                      step="0.5"
                      value="${state.radiusKm}"
                      data-role="field-radius"
                      aria-describedby="${fieldErrors.radiusKm ? 'rec-error-radius' : ''}"
                    />
                    <span class="recommendation-range-meta" aria-hidden="true">
                      <span>0,5 km</span>
                      <span>20 km</span>
                    </span>
                    ${
                      fieldErrors.radiusKm
                        ? `<span class="recommendation-error-text" id="rec-error-radius" role="alert">${escapeHtml(fieldErrors.radiusKm)}</span>`
                        : ''
                    }
                  </label>

                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Ngân sách tối đa (VNĐ)</span>
                      <small>Tùy chọn</small>
                    </span>
                    <input
                      type="number"
                      name="budgetAmount"
                      min="20000"
                      max="10000000"
                      step="10000"
                      value="${state.budgetAmount ?? ''}"
                      placeholder="Để trống nếu không giới hạn"
                      data-role="field-budget"
                      aria-describedby="${fieldErrors.budgetAmount ? 'rec-error-budget' : ''}"
                    />
                    ${
                      fieldErrors.budgetAmount
                        ? `<span class="recommendation-error-text" id="rec-error-budget" role="alert">${escapeHtml(fieldErrors.budgetAmount)}</span>`
                        : ''
                    }
                  </label>

                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Cách tính ngân sách</span>
                      <small>Đơn vị</small>
                    </span>
                    <select name="budgetMode" data-role="field-budget-mode">
                      <option value="perPerson" ${state.budgetMode === 'perPerson' ? 'selected' : ''}>Theo mỗi người</option>
                      <option value="total" ${state.budgetMode === 'total' ? 'selected' : ''}>Tổng cả bàn</option>
                    </select>
                  </label>

                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Số người ăn</span>
                      <small>1 – 50 người</small>
                    </span>
                    <input
                      type="number"
                      name="dinerCount"
                      min="1"
                      max="50"
                      step="1"
                      value="${state.dinerCount}"
                      data-role="field-diners"
                      aria-describedby="${fieldErrors.dinerCount ? 'rec-error-diners' : ''}"
                    />
                    ${
                      fieldErrors.dinerCount
                        ? `<span class="recommendation-error-text" id="rec-error-diners" role="alert">${escapeHtml(fieldErrors.dinerCount)}</span>`
                        : ''
                    }
                  </label>

                  <label class="recommendation-field">
                    <span class="recommendation-field__label">
                      <span>Ngưỡng Rating tối thiểu</span>
                      <small>Khi có dữ liệu</small>
                    </span>
                    <select name="ratingFilter" data-role="field-rating">
                      <option value="none" ${state.ratingFilter === null ? 'selected' : ''}>Không lọc cứng rating</option>
                      <option value="4.0" ${state.ratingFilter === 4.0 ? 'selected' : ''}>Từ 4.0 ★ trở lên</option>
                      <option value="4.5" ${state.ratingFilter === 4.5 ? 'selected' : ''}>Từ 4.5 ★ trở lên</option>
                    </select>
                  </label>

                  <label class="recommendation-consent-row recommendation-field--wide">
                    <input
                      type="checkbox"
                      name="openNow"
                      ${state.openNow ? 'checked' : ''}
                    />
                    <span>
                      <strong>Chỉ giữ quán đang mở cửa</strong>
                      <small>Quán chưa rõ giờ mở cửa vẫn được đánh dấu cần xác minh.</small>
                    </span>
                  </label>
                </div>
              </div>
            </details>

            <section class="recommendation-block" aria-labelledby="rec-step-consent">
              <div class="recommendation-block__header">
                <h2 class="recommendation-block__title" id="rec-step-consent">3. Quyền dữ liệu riêng tư (BR-01)</h2>
                <span class="recommendation-block__indicator">Xác nhận thủ công</span>
              </div>

              <div class="recommendation-consent-box">
                <label class="recommendation-consent-row">
                  <input
                    type="checkbox"
                    name="consentPreferences"
                    data-role="consent-preferences"
                    ${state.consentPreferences ? 'checked' : ''}
                    aria-describedby="${fieldErrors.consentPreferences ? 'rec-error-consent' : ''}"
                  />
                  <span>
                    <strong>Đồng ý dùng sở thích vừa chọn cho phiên gợi ý này ${hasExplicitPreferences ? '(Bắt buộc khi có sở thích)' : '(Không bắt buộc ở chế độ Cold-start)'}</strong>
                    <small>Hệ thống không bao giờ tự tích chọn quyền này thay bạn.</small>
                  </span>
                </label>

                <label class="recommendation-consent-row">
                  <input
                    type="checkbox"
                    name="consentHistory"
                    data-role="consent-history"
                    ${state.consentHistory ? 'checked' : ''}
                  />
                  <span>
                    <strong>Cho phép kết hợp lịch sử món từng ăn (Tùy chọn)</strong>
                    <small>Chỉ gửi historyItems khi bạn bật tùy chọn này.</small>
                  </span>
                </label>
              </div>

              ${
                fieldErrors.consentPreferences
                  ? `<p class="recommendation-error-text" id="rec-error-consent" role="alert">${escapeHtml(fieldErrors.consentPreferences)}</p>`
                  : ''
              }

              ${
                state.consentHistory
                  ? `
                    <label class="recommendation-field recommendation-field--wide" data-role="history-picker">
                      <span class="recommendation-field__label">Các món đã từng thích <small>phân cách bằng dấu phẩy</small></span>
                      <input name="historyText" value="${escapeHtml(state.historyItems.join(', '))}" placeholder="Ví dụ: bún bò, cơm gà" />
                    </label>
                  `
                  : ''
              }

              ${renderColdStartBanner()}
            </section>

            <div class="recommendation-actions">
              <button
                type="submit"
                class="recommendation-btn recommendation-btn--primary"
                data-role="submit-btn"
                ${isSubmitting ? 'disabled' : ''}
              >
                <span>${isSubmitting ? 'Đang tổng hợp tín hiệu gợi ý...' : 'Xác nhận & Nhận danh sách quán xếp hạng →'}</span>
              </button>
              <button
                type="button"
                class="recommendation-btn recommendation-btn--outline"
                data-action="reset-form"
              >
                Đặt lại mặc định
              </button>
            </div>
          </form>

          <aside class="recommendation-summary-panel" aria-labelledby="rec-summary-heading">
            <p class="recommendation-hero__kicker">Xác nhận SearchContext</p>
            <h2 class="recommendation-block__title" id="rec-summary-heading">Bản tóm tắt trước khi gửi</h2>
            <p class="recommendation-block__hint">
              Cả ô hội thoại và bộ chọn đều sinh ra cùng một cấu trúc <code>SearchContext</code> gửi tới pipeline xếp hạng chung.
            </p>

            <ul class="recommendation-summary-list" aria-live="polite">
              <li>
                <span>Chế độ gửi đi</span>
                <strong>Gợi ý món (Recommendation)</strong>
              </li>
              <li>
                <span>Trạng thái ưu tiên</span>
                <strong>${state.confirmedColdStart ? 'Cold-start (Đã xác nhận)' : `${state.cuisines.length} nhóm món · ${state.flavors.length} khẩu vị`}</strong>
              </li>
              <li>
                <span>Từ khóa mềm</span>
                <strong>${state.query ? escapeHtml(state.query) : 'Không có'}</strong>
              </li>
              <li>
                <span>Thời điểm</span>
                <strong>${escapeHtml(timeObj.label)}</strong>
              </li>
              <li>
                <span>Vùng tìm kiếm</span>
                <strong>${escapeHtml(areaObj.label)} · ${state.radiusKm} km</strong>
              </li>
              <li>
                <span>Ngân sách (${state.dinerCount} người)</span>
                <strong>${escapeHtml(budgetText)}</strong>
              </li>
              <li>
                <span>Lọc cứng Rating</span>
                <strong>${state.ratingFilter ? `≥ ${state.ratingFilter} ★` : 'Không áp dụng'}</strong>
              </li>
            </ul>

            ${
              onSwitchMode
                ? `
                  <div class="recommendation-actions">
                    <button
                      type="button"
                      class="recommendation-btn recommendation-btn--outline"
                      data-action="switch-direct"
                    >
                      Đã chốt một món cụ thể? Chuyển sang Tìm theo món
                    </button>
                  </div>
                `
                : ''
            }
          </aside>
        </div>
      </section>
    `;
  }

  function syncFormStateFromDom() {
    if (!root) return;
    const form = root.querySelector('[data-role="recommendation-form"]');
    if (!form) return;

    const details = form.querySelector('[data-role="advanced-details"]');
    if (details) isAdvancedOpen = details.open;

    const formData = new FormData(form);
    state.naturalText = String(formData.get('naturalText') ?? '');
    state.confirmedColdStart = form.querySelector('[name="confirmedColdStart"]')?.checked ?? false;
    state.query = String(formData.get('query') ?? '').trim();

    if (!state.confirmedColdStart) {
      state.cuisines = formData.getAll('cuisines').map(String);
      state.flavors = formData.getAll('flavors').map(String);
    } else {
      state.cuisines = [];
      state.flavors = [];
    }

    state.time = String(formData.get('time') ?? state.time ?? 'lunch');
    state.occasion = String(formData.get('occasion') ?? state.occasion ?? 'an-trua-nhanh');
    state.area = String(formData.get('area') ?? state.area ?? 'all');
    state.radiusKm = Number(formData.get('radiusKm') ?? state.radiusKm ?? 5);

    const rawBudget = String(formData.get('budgetAmount') ?? '').trim();
    state.budgetAmount = rawBudget === '' ? null : Number(rawBudget);
    state.budgetMode = String(formData.get('budgetMode') ?? 'perPerson');
    state.dinerCount = Number(formData.get('dinerCount') ?? 1);

    const ratingRaw = String(formData.get('ratingFilter') ?? 'none');
    state.ratingFilter = ratingRaw === 'none' ? null : Number(ratingRaw);
    state.openNow = form.querySelector('[name="openNow"]')?.checked ?? false;

    state.consentPreferences = form.querySelector('[name="consentPreferences"]')?.checked ?? false;
    state.consentHistory = form.querySelector('[name="consentHistory"]')?.checked ?? false;
    if (state.consentHistory && form.querySelector('[data-role="history-picker"]')) {
      state.historyItems = String(formData.get('historyText') ?? '')
        .split(',').map((item) => item.trim()).filter(Boolean);
    }
  }

  function rerender() {
    if (!root) return;
    root.innerHTML = renderTemplate();
  }

  async function runParse(textToParse) {
    if (!textToParse || !textToParse.trim()) {
      parseError = 'Hãy nhập câu mô tả nhu cầu hoặc bấm chọn một gợi ý mẫu ở trên.';
      rerender();
      return;
    }
    isParsing = true;
    parseError = null;
    state.naturalText = textToParse;
    rerender();
    try {
      const parsed = await onParseRequest(textToParse, { entryModeHint: 'recommendation' });
      state = applyParsedDraftToState(state, parsed);
      fieldErrors = {};
    } catch (error) {
      parseError = error.message;
    } finally {
      isParsing = false;
      rerender();
    }
  }

  function handleChange(event) {
    const target = event.target;
    if (!target || target.name === 'naturalText') return;

    const prevConsentHistory = state.consentHistory;
    syncFormStateFromDom();

    if (!prevConsentHistory && state.consentHistory) state.historyItems = [];
    if (target.name === 'area') {
      state.locationSource = 'map';
      state.consentGps = false;
      const selectedArea = AREA_OPTIONS.find((item) => item.id === state.area) ?? AREA_OPTIONS[0];
      state.coordinates = { lat: selectedArea.lat, lng: selectedArea.lng };
    }

    const validation = validateRecommendationInput(state);
    fieldErrors = validation.isValid ? {} : validation.errors;
    rerender();
  }

  function handleInput(event) {
    if (event.target?.name === 'naturalText') {
      state.naturalText = event.target.value;
      return;
    }
    if (event.target?.name === 'radiusKm') {
      const output = root.querySelector('[data-role="radius-output"]');
      if (output) output.value = `${event.target.value} km`;
    }
  }

  async function handleClick(event) {
    const button = event.target.closest('button[data-action]');
    if (!button) return;

    const action = button.dataset.action;
    if (action === 'parse-text') {
      syncFormStateFromDom();
      await runParse(state.naturalText);
      return;
    }

    if (action === 'use-suggestion') {
      const text = button.dataset.suggestionText || '';
      await runParse(text);
      return;
    }

    if (action === 'clear-chip') {
      syncFormStateFromDom();
      const type = button.dataset.chipType;
      const val = button.dataset.chipValue;
      if (type === 'query') state.query = '';
      else if (type === 'cuisine') state.cuisines = state.cuisines.filter((c) => c !== val);
      else if (type === 'flavor') state.flavors = state.flavors.filter((f) => f !== val);
      else if (type === 'budget') state.budgetAmount = null;
      else if (type === 'area') {
        state.area = 'all';
        state.coordinates = { lat: AREA_OPTIONS[0].lat, lng: AREA_OPTIONS[0].lng };
      }
      rerender();
      return;
    }

    if (action === 'enable-cold-start') {
      syncFormStateFromDom();
      state.confirmedColdStart = true;
      state.cuisines = [];
      state.flavors = [];
      state.parsedMode = 'recommendation';
      fieldErrors = {};
      rerender();
      return;
    }

    if (action === 'keep-soft-recommendation') {
      syncFormStateFromDom();
      state.parsedMode = 'recommendation';
      rerender();
      return;
    }

    if (action === 'confirm-switch-direct') {
      syncFormStateFromDom();
      onSwitchMode?.('direct', {
        query: state.query,
        area: state.area,
        radiusKm: state.radiusKm,
        budgetPerPerson: state.budgetAmount && state.budgetMode === 'perPerson'
          ? state.budgetAmount
          : (state.budgetAmount ? Math.round(state.budgetAmount / Math.max(1, state.dinerCount)) : null),
        minRating: state.ratingFilter,
        openNow: state.openNow,
      });
      return;
    }

    if (action === 'use-gps') {
      button.disabled = true;
      try {
        const location = await requestUserLocation(navigator.geolocation, window.isSecureContext);
        state.coordinates = { lat: location.lat, lng: location.lng };
        gpsStatus = 'granted';
        state.consentGps = true;
        state.locationSource = 'gps';
      } catch {
        gpsStatus = 'denied';
        state.consentGps = false;
        state.locationSource = 'map';
      }
      rerender();
      return;
    }

    if (action === 'reset-form') {
      state = createInitialState();
      fieldErrors = {};
      parseError = null;
      gpsStatus = 'idle';
      rerender();
      return;
    }

    if (action === 'switch-direct') {
      onSwitchMode?.('direct');
    }
  }

  function handleSubmit(event) {
    if (!event.target.matches('[data-role="recommendation-form"]')) return;
    event.preventDefault();
    if (isSubmitting) return;

    syncFormStateFromDom();
    const validation = validateRecommendationInput(state);
    if (!validation.isValid) {
      fieldErrors = validation.errors;
      rerender();
      return;
    }

    fieldErrors = {};
    isSubmitting = true;
    rerender();

    const searchContext = buildSearchContext(state);
    window.setTimeout(() => {
      isSubmitting = false;
      if (root) rerender();
      onSubmit?.(searchContext);
    }, 120);
  }

  return {
    mount(container) {
      if (!container) {
        throw new Error('Thiếu phần tử container để mount feature Recommendation.');
      }
      root = container;
      rerender();
      root.addEventListener('change', handleChange);
      root.addEventListener('input', handleInput);
      root.addEventListener('click', handleClick);
      root.addEventListener('submit', handleSubmit);
    },
    unmount() {
      if (!root) return;
      root.removeEventListener('change', handleChange);
      root.removeEventListener('input', handleInput);
      root.removeEventListener('click', handleClick);
      root.removeEventListener('submit', handleSubmit);
      root.replaceChildren();
      root = null;
    },
    getSearchContext() {
      return buildSearchContext(state);
    },
  };
}
