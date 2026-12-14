import { escapeHtml } from '../../core/dom.js';
import {
  buildFeedbackSubmission,
  buildRefinementRequest,
  feedbackOptionsForTarget,
} from './algorithm.js';

export function resolveSubmittedForm(event) {
  const form = event?.target?.closest?.('form');
  if (!form) {
    throw new Error('Không tìm thấy biểu mẫu phản hồi để gửi.');
  }
  return form;
}

function extraField(feedbackType) {
  const fields = {
    change_dish: ['Món muốn tìm', 'Ví dụ: cơm tấm', 'text', ''],
    change_flavor: ['Khẩu vị muốn thêm', 'Ví dụ: ít cay', 'text', ''],
    too_far: ['Bán kính mới (km, tùy chọn)', 'Bỏ trống để chỉ loại quán này', 'number', '0.1'],
    too_expensive: ['Ngân sách mới (VNĐ, tùy chọn)', 'Bỏ trống để chỉ loại quán này', 'number', '1000'],
  }[feedbackType];
  if (!fields) return '';
  const [label, placeholder, type, step] = fields;
  return `
    <label class="feedback-field">
      <span>${label}</span>
      <input name="extraValue" type="${type}" ${step ? `step="${step}" min="0"` : ''} placeholder="${placeholder}" />
    </label>`;
}

export function createFeedbackRefinementView({
  rankedResult,
  searchContext,
  initialTarget = null,
  onRefine,
  onSubmitCorrection,
  onBack,
} = {}) {
  let root = null;
  let targetId = initialTarget?.targetId ?? 'ranked-list';
  let feedbackType = feedbackOptionsForTarget(targetId)[0].value;
  let state = 'default';
  let message = '';
  let draft = {};

  const restaurants = rankedResult?.items?.map((item) => item.restaurant) ?? [];

  function render() {
    if (!root) return;
    const options = feedbackOptionsForTarget(targetId);
    if (!options.some((item) => item.value === feedbackType)) feedbackType = options[0].value;
    const selectedOption = options.find((item) => item.value === feedbackType);
    const isCorrection = selectedOption?.kind === 'data_correction';
    const targetName = targetId === 'ranked-list'
      ? 'Toàn bộ kết quả xếp hạng'
      : restaurants.find((item) => item.id === targetId)?.name ?? targetId;

    root.innerHTML = `
      <section class="feedback-page" aria-labelledby="feedback-title">
        <header class="feedback-hero">
          <div>
            <p class="feedback-kicker">PHẢN HỒI VÀ ĐIỀU CHỈNH</p>
            <h1 id="feedback-title">Điều chỉnh kết quả tìm kiếm</h1>
            <p>Bạn có thể điều chỉnh nhu cầu để nhận kết quả mới hoặc báo thông tin chưa chính xác. Thông tin báo sai sẽ chờ xác minh trước khi cập nhật.</p>
          </div>
          <button class="ui-button ui-button--outline" type="button" data-action="back">← Quay lại kết quả</button>
        </header>

        <form class="feedback-form" data-role="form" aria-busy="${state === 'loading'}">
          <div class="feedback-form__summary">
            <span>Bạn đang phản hồi về</span>
            <strong>${escapeHtml(targetName)}</strong>
          </div>

          <label class="feedback-field">
            <span>Chọn kết quả hoặc quán</span>
            <select name="targetId" data-role="target">
              <option value="ranked-list" ${targetId === 'ranked-list' ? 'selected' : ''}>Toàn bộ kết quả xếp hạng</option>
              ${restaurants.map((restaurant) => `<option value="${escapeHtml(restaurant.id)}" ${targetId === restaurant.id ? 'selected' : ''}>${escapeHtml(restaurant.name)}</option>`).join('')}
            </select>
          </label>

          <label class="feedback-field">
            <span>Loại phản hồi</span>
            <select name="feedbackType" data-role="feedback-type">
              ${options.map((option) => `<option value="${option.value}" ${feedbackType === option.value ? 'selected' : ''}>${escapeHtml(option.label)}</option>`).join('')}
            </select>
          </label>

          ${extraField(feedbackType)}

          <label class="feedback-field feedback-field--full">
            <span>Mô tả ${isCorrection ? '(bắt buộc)' : '(không bắt buộc)'}</span>
            <textarea name="description" rows="4" ${isCorrection ? 'required' : ''} placeholder="Nêu ngắn gọn điều bạn muốn hệ thống điều chỉnh hoặc thông tin cần xác minh."></textarea>
          </label>

          ${isCorrection ? `
            <label class="feedback-field feedback-field--full">
              <span>Đường dẫn bằng chứng (không bắt buộc)</span>
              <input name="evidencePath" type="url" placeholder="https://..." />
            </label>
          ` : ''}

          <div class="feedback-notice feedback-notice--${isCorrection ? 'warning' : 'info'} feedback-field--full">
            <strong>${isCorrection ? 'Thông tin sẽ được xác minh' : 'Chỉ điều chỉnh phiên hiện tại'}</strong>
            <p>${isCorrection
              ? 'Nhóm quản trị cần kiểm tra bằng chứng trước khi cập nhật menu, giá, vị trí hoặc tín hiệu đánh giá.'
              : 'Hệ thống tạo lần xếp hạng mới theo yêu cầu điều chỉnh và liên kết với kết quả trước đó.'}</p>
          </div>

          ${message ? `<p class="feedback-status feedback-status--${state}" role="status" aria-live="polite">${escapeHtml(message)}</p>` : ''}

          <div class="feedback-form__actions feedback-field--full">
            <button class="ui-button ui-button--outline" type="button" data-action="back">Hủy</button>
            <button class="ui-button ui-button--primary" type="submit" ${state === 'loading' ? 'disabled' : ''}>
              ${state === 'loading' ? 'Đang xử lý…' : (isCorrection ? 'Gửi để xác minh' : 'Áp dụng và xếp hạng lại')}
            </button>
          </div>
        </form>
      </section>`;

    const form = root.querySelector('[data-role="form"]');

    for (const name of [
      'description',
      'extraValue',
      'evidencePath'
    ]) {
      const field = form.elements.namedItem(name);

      if (field && Object.hasOwn(draft, name)) {
        field.value = draft[name];
      }
    }

    if (state === 'loading') {
      form.querySelectorAll('input, select, textarea')
        .forEach((field) => {
          field.disabled = true;
        });
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (state === 'loading') return;
    try {
      // The listener is delegated from `root`, so currentTarget is the
      // container. The submit event target is the actual form.
      const form = new FormData(resolveSubmittedForm(event));
      const data = Object.fromEntries(form.entries());
      draft = data;
      state = 'loading';
      message = 'Đang gửi phản hồi…';
      render();

      const option = feedbackOptionsForTarget(targetId).find((item) => item.value === feedbackType);
      if (option.kind === 'data_correction') {
        const payload = buildFeedbackSubmission({
          decisionRunId: rankedResult?.decisionRunId,
          targetId,
          feedbackType,
          description: data.description,
          evidencePath: data.evidencePath,
        });
        const receipt = await onSubmitCorrection(payload);
        draft = {};
        state = 'success';
        message = receipt.message ?? 'Đã ghi nhận và đang chờ xác minh.';
        render();
      } else {
        const payload = buildRefinementRequest({
          decisionRunId: rankedResult?.decisionRunId,
          targetId,
          feedbackType,
          description: data.description,
          extraValue: data.extraValue,
          searchContext,
        });
        await onRefine(payload);
      }
    } catch (error) {
      state = 'error';
      message = error.message;
      render();
    }
  }

  function handleChange(event) {
    if (state === 'loading') return;
    if (event.target.matches('[data-role="target"]')) {
      targetId = event.target.value;
      feedbackType = feedbackOptionsForTarget(targetId)[0].value;
      draft = {};
      state = 'default';
      message = '';
      render();
    } else if (event.target.matches('[data-role="feedback-type"]')) {
      feedbackType = event.target.value;
      draft = {};
      state = 'default';
      message = '';
      render();
    }
  }

  function handleClick(event) {
    if (event.target.closest('[data-action="back"]')) onBack?.();
  }

  return {
    mount(container) {
      if (!rankedResult?.decisionRunId) {
        throw new Error('Không có decisionRunId để gắn phản hồi.');
      }
      root = container;
      render();
      root.addEventListener('submit', handleSubmit);
      root.addEventListener('change', handleChange);
      root.addEventListener('click', handleClick);
    },
    unmount() {
      if (!root) return;
      root.removeEventListener('submit', handleSubmit);
      root.removeEventListener('change', handleChange);
      root.removeEventListener('click', handleClick);
      root.replaceChildren();
      root = null;
    },
  };
}
