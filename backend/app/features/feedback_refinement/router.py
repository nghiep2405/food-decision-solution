from fastapi import APIRouter, Depends

from app.features.feedback_refinement.schemas import (
    FeedbackCreateRequest,
    FeedbackReceipt,
    RefinedRankedResult,
    RefinementRequest,
)
from app.features.feedback_refinement.service import FeedbackRefinementService


router = APIRouter(tags=["feedback-refinement"])


def get_feedback_refinement_service() -> FeedbackRefinementService:
    return FeedbackRefinementService()


@router.post(
    "/feedback",
    response_model=FeedbackReceipt,
    status_code=201,
    summary="Submit a data correction for later verification",
)
def submit_feedback(
    request: FeedbackCreateRequest,
    service: FeedbackRefinementService = Depends(get_feedback_refinement_service),
) -> FeedbackReceipt:
    return service.submit_correction(request)


@router.post(
    "/recommendations/refine",
    response_model=RefinedRankedResult,
    summary="Apply session feedback and rerun the recommendation pipeline",
)
def refine_recommendations(
    request: RefinementRequest,
    service: FeedbackRefinementService = Depends(get_feedback_refinement_service),
) -> RefinedRankedResult:
    return service.refine(request)
