"""FastAPI router for MVP-05 Recommendation Agent and Ranking."""

from fastapi import APIRouter, Depends, HTTPException

from app.data.contracts import RankedResult, SearchContext
from app.features.recommendation.refinement_store import DEFAULT_REFINEMENT_STORE
from app.features.recommendation.schemas import (
    ProgressiveRecommendation,
    RecommendationEnvelope,
    RefinementResult,
    StrategyComparisonReport,
)
from app.features.recommendation.service import RecommendationService


router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def get_recommendation_service() -> RecommendationService:
    """Dependency provider for RecommendationService."""

    return RecommendationService()


@router.post(
    "",
    response_model=RankedResult,
    summary="Generate and rank restaurant candidates for a SearchContext",
)
def create_recommendations(
    search_context: SearchContext,
    service: RecommendationService = Depends(get_recommendation_service),
) -> RankedResult:
    """Filter candidates deterministically, rank via Recommendation Agent (with deterministic fallback), and log decision_run."""

    return service.recommend(search_context)


@router.post(
    "/detailed",
    response_model=RecommendationEnvelope,
    summary="Generate recommendations with diagnostic execution metadata",
)
def create_recommendations_detailed(
    search_context: SearchContext,
    service: RecommendationService = Depends(get_recommendation_service),
) -> RecommendationEnvelope:
    """Return RankedResult along with execution metadata (candidate source, fallback reason, rejected hallucinated IDs)."""

    return service.recommend_with_metadata(search_context)


@router.get(
    "/comparison",
    response_model=StrategyComparisonReport,
    summary="Compare local-first vs. external-first candidate generation strategies",
)
def get_strategy_comparison(
    service: RecommendationService = Depends(get_recommendation_service),
) -> StrategyComparisonReport:
    """Run the standard MVP-05 benchmark query suite across local and external candidate strategies."""

    return service.compare_candidate_strategies()


@router.post(
    "/progressive",
    response_model=ProgressiveRecommendation,
    summary="Deterministic ranking now, AI re-rank of the top-8 as a background refinement",
)
def create_recommendations_progressive(
    search_context: SearchContext,
    service: RecommendationService = Depends(get_recommendation_service),
) -> ProgressiveRecommendation:
    """Return `mode_adaptive_v1` results in milliseconds; poll `/refinements/{refinementId}` for the AI update."""

    return service.recommend_progressive(search_context)


@router.get(
    "/refinements/{refinement_id}",
    response_model=RefinementResult,
    summary="Poll the AI refinement of a progressive recommendation",
)
def get_recommendation_refinement(refinement_id: str) -> RefinementResult:
    known, result = DEFAULT_REFINEMENT_STORE.get(refinement_id)
    if not known:
        raise HTTPException(status_code=404, detail="Refinement không tồn tại hoặc đã hết hạn.")
    if result is None:
        return RefinementResult(refinement_id=refinement_id, status="pending")
    if isinstance(result, RefinementResult):
        return result
    return RefinementResult(refinement_id=refinement_id, status="failed", fallback_reason=str(result.get("fallbackReason")))
