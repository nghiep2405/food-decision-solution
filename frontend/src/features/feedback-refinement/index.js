import './style.css';
import { submitDataCorrection, refineRecommendations } from './api.js';
import { createFeedbackRefinementView } from './view.js';

export {
  buildFeedbackSubmission,
  buildRefinementRequest,
  feedbackOptionsForTarget,
  refinementSummaryText,
} from './algorithm.js';
export { submitDataCorrection, refineRecommendations } from './api.js';

export function mountFeedbackRefinement(container, options = {}) {
  const feature = createFeedbackRefinementView({
    ...options,
    onRefine: options.onRefine ?? refineRecommendations,
    onSubmitCorrection: options.onSubmitCorrection ?? submitDataCorrection,
  });
  feature.mount(container);
  return feature;
}
