"""FastAPI router for FINAL-01 Conversational Request Parser."""

from fastapi import APIRouter, Depends

from app.data.contracts import ParsedRequestDraft
from app.features.request_parser.schemas import ParseRequestInput
from app.features.request_parser.service import RequestParserService


router = APIRouter(prefix="/requests", tags=["requests"])


def get_request_parser_service() -> RequestParserService:
    """Dependency provider for RequestParserService."""

    return RequestParserService()


@router.post(
    "/parse",
    response_model=ParsedRequestDraft,
    summary="Parse natural-language Vietnamese request into a SearchContextDraft",
)
def parse_natural_request(
    payload: ParseRequestInput,
    service: RequestParserService = Depends(get_request_parser_service),
) -> ParsedRequestDraft:
    """Extract allowed fields, classify mode via decision table, and return clarification questions when ambiguous."""

    return service.parse_request(payload)
