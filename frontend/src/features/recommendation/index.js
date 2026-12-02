import './style.css';
import { createRecommendationView } from './view.js';

export {
  applyParsedDraftToState,
  buildSearchContext,
  validateRecommendationInput,
} from './algorithm.js';

export {
  fetchRecommendations,
  parseNaturalRequest,
  resolveCandidateSource,
  toRecommendationRequest,
} from './api.js';

export function mountRecommendation(container, options = {}) {
  const feature = createRecommendationView(options);
  feature.mount(container);
  return feature;
}
