from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from app.core.errors import AppError
from app.data.contracts import FeedbackSubmissionCreate, SearchContext
from app.data.database import connect_database, initialize_database
from app.data.repositories import DecisionRepository, FeedbackRepository
from app.features.feedback_refinement.algorithm import (
    apply_context_patch,
    build_change_summary,
)
from app.features.feedback_refinement.schemas import (
    FeedbackCreateRequest,
    FeedbackInput,
    FeedbackReceipt,
    RefinedRankedResult,
    RefinementRequest,
)
from app.features.recommendation.service import RecommendationService


class FeedbackRefinementService:
    def __init__(
        self,
        *,
        connection: sqlite3.Connection | None = None,
        database_path: str | None = None,
        recommendation_service: RecommendationService | None = None,
    ) -> None:
        self._external_connection = connection
        self._database_path = database_path
        self._recommendation_service = recommendation_service

    def _acquire_connection(self) -> tuple[sqlite3.Connection, bool]:
        if self._external_connection is not None:
            return self._external_connection, False
        initialize_database(self._database_path)
        return connect_database(self._database_path), True

    def submit_correction(self, request: FeedbackCreateRequest) -> FeedbackReceipt:
        if request.feedback.kind != "data_correction":
            raise AppError(
                "Phản hồi điều chỉnh kết quả phải gửi qua /recommendations/refine.",
                status_code=422,
                code="refinement_endpoint_required",
            )

        connection, should_close = self._acquire_connection()
        try:
            decision = self._get_optional_decision(
                connection,
                request.decision_run_id,
            )
            self._validate_feedback_target(connection, request.feedback, decision)
            self._reject_duplicate(connection, request.decision_run_id, request.feedback)
            submitted_at = datetime.now(timezone.utc)
            feedback_id = f"feedback-{uuid.uuid4().hex[:12]}"
            FeedbackRepository(connection).submit(
                self._to_submission(
                    request.feedback,
                    feedback_id=feedback_id,
                    decision_run_id=request.decision_run_id,
                    submitted_at=submitted_at,
                    status="pending",
                )
            )
            return FeedbackReceipt(
                id=feedback_id,
                decision_run_id=request.decision_run_id,
                kind="data_correction",
                status="pending",
                submitted_at=submitted_at,
                message=(
                    "Đã ghi nhận phản hồi ở trạng thái chờ xác minh. "
                    "Dữ liệu dùng chung chưa bị thay đổi."
                ),
            )
        finally:
            if should_close:
                connection.close()

    def refine(self, request: RefinementRequest) -> RefinedRankedResult:
        connection, should_close = self._acquire_connection()
        try:
            decision_repo = DecisionRepository(connection)
            parent = decision_repo.get(request.parent_decision_run_id)
            if parent is None:
                raise AppError(
                    "Không tìm thấy phiên quyết định cần điều chỉnh.",
                    status_code=404,
                    code="decision_run_not_found",
                )
            if parent["status"] != "completed":
                raise AppError(
                    "Chỉ có thể điều chỉnh một phiên quyết định đã hoàn tất.",
                    status_code=409,
                    code="decision_run_not_completed",
                )

            self._validate_feedback_target(connection, request.feedback, parent)
            self._reject_duplicate(connection, request.parent_decision_run_id, request.feedback)

            parent_context = SearchContext.model_validate(parent["search_context"])
            patch = request.context_patch.model_dump(
                mode="json",
                by_alias=True,
                exclude_unset=True,
                exclude_none=True,
            )
            next_context = apply_context_patch(
                parent_context,
                patch,
                feedback_type=request.feedback.feedback_type,
            )

            parent_candidates = set(parent["candidate_ids"] or [])
            explicit_exclusions = set(request.excluded_restaurant_ids)
            unknown_exclusions = explicit_exclusions - parent_candidates
            if unknown_exclusions:
                raise AppError(
                    "Không thể loại quán không thuộc phiên kết quả trước.",
                    status_code=422,
                    code="invalid_excluded_restaurant",
                )

            cumulative_exclusions = set(parent["excluded_restaurant_ids"] or [])
            cumulative_exclusions.update(explicit_exclusions)
            if request.feedback.feedback_type in {
                "too_far", "too_expensive", "exclude_restaurant",
            }:
                if request.feedback.target_type != "restaurant":
                    raise AppError(
                        "Phản hồi này phải chọn một quán cụ thể.",
                        status_code=422,
                        code="restaurant_target_required",
                    )
                if request.feedback.target_id not in parent_candidates:
                    raise AppError(
                        "Quán cần loại không thuộc phiên kết quả trước.",
                        status_code=422,
                        code="invalid_feedback_target",
                    )
                cumulative_exclusions.add(request.feedback.target_id)

            iteration = int(parent.get("iteration") or 1) + 1
            applied_feedback = list(parent["applied_feedback"] or [])
            applied_feedback.append(request.feedback.feedback_type)

            recommendation = self._recommendation_service or RecommendationService(
                connection=connection
            )
            envelope = recommendation.recommend_with_metadata(
                next_context,
                excluded_restaurant_ids=sorted(cumulative_exclusions),
                parent_decision_run_id=request.parent_decision_run_id,
                iteration=iteration,
                applied_feedback=applied_feedback,
            )

            submitted_at = datetime.now(timezone.utc)
            feedback_id = f"feedback-{uuid.uuid4().hex[:12]}"
            FeedbackRepository(connection).submit(
                self._to_submission(
                    request.feedback,
                    feedback_id=feedback_id,
                    decision_run_id=request.parent_decision_run_id,
                    submitted_at=submitted_at,
                    status="accepted",
                    context_patch=patch,
                    applied_decision_run_id=envelope.decision_run_id,
                )
            )
            receipt = FeedbackReceipt(
                id=feedback_id,
                decision_run_id=request.parent_decision_run_id,
                kind="session_refinement",
                status="accepted",
                submitted_at=submitted_at,
                applied_decision_run_id=envelope.decision_run_id,
                message="Đã áp dụng phản hồi cho phiên hiện tại và xếp hạng lại kết quả.",
            )
            previous_items = (parent["ranked_result"] or {}).get("items", [])
            return RefinedRankedResult(
                decision_run_id=envelope.decision_run_id,
                parent_decision_run_id=request.parent_decision_run_id,
                iteration=iteration,
                applied_feedback=applied_feedback,
                excluded_restaurant_ids=sorted(cumulative_exclusions),
                search_context=next_context.model_dump(mode="json", by_alias=True),
                items=envelope.items,
                change_summary=build_change_summary(previous_items, envelope.items),
                feedback_receipt=receipt,
            )
        finally:
            if should_close:
                connection.close()

    @staticmethod
    def _get_optional_decision(
        connection: sqlite3.Connection,
        decision_run_id: str | None,
    ) -> dict | None:
        if decision_run_id is None:
            return None
        decision = DecisionRepository(connection).get(decision_run_id)
        if decision is None:
            raise AppError(
                "Không tìm thấy phiên quyết định đính kèm phản hồi.",
                status_code=404,
                code="decision_run_not_found",
            )
        return decision

    @staticmethod
    def _validate_feedback_target(
        connection: sqlite3.Connection,
        feedback: FeedbackInput,
        decision: dict | None,
    ) -> None:
        allowed_targets = {
            "too_far": {"restaurant"},
            "too_expensive": {"restaurant"},
            "exclude_restaurant": {"restaurant"},
            "want_vegetarian": {"result_relevance"},
            "change_dish": {"result_relevance"},
            "change_flavor": {"result_relevance"},
            "incorrect_menu": {"restaurant", "menu_item"},
            "incorrect_price": {"restaurant", "menu_item", "price"},
            "incorrect_location": {"restaurant", "location"},
            "incorrect_restaurant_info": {"restaurant"},
            "inappropriate_review_warning": {"review_warning"},
        }
        if feedback.target_type not in allowed_targets[feedback.feedback_type]:
            raise AppError(
                "Loại đối tượng không phù hợp với nội dung phản hồi.",
                status_code=422,
                code="feedback_target_mismatch",
            )

        if feedback.target_type == "result_relevance":
            if decision is None:
                raise AppError(
                    "Phản hồi kết quả cần gắn với một phiên quyết định.",
                    status_code=422,
                    code="decision_run_required",
                )
            return

        if feedback.target_type in {"restaurant", "location", "review_warning"}:
            exists = connection.execute(
                "SELECT 1 FROM restaurants WHERE id = ?",
                (feedback.target_id,),
            ).fetchone()
        else:
            exists = connection.execute(
                "SELECT 1 FROM menu_items WHERE id = ?",
                (feedback.target_id,),
            ).fetchone()
        if not exists:
            raise AppError(
                "Không tìm thấy đối tượng được phản hồi.",
                status_code=404,
                code="feedback_target_not_found",
            )

    @staticmethod
    def _reject_duplicate(
        connection: sqlite3.Connection,
        decision_run_id: str | None,
        feedback: FeedbackInput,
    ) -> None:
        duplicate = FeedbackRepository(connection).find_duplicate(
            decision_run_id=decision_run_id,
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            feedback_type=feedback.feedback_type,
        )
        if duplicate:
            raise AppError(
                "Phản hồi tương tự đã được ghi nhận cho phiên này.",
                status_code=409,
                code="duplicate_feedback",
            )

    @staticmethod
    def _to_submission(
        feedback: FeedbackInput,
        *,
        feedback_id: str,
        decision_run_id: str | None,
        submitted_at: datetime,
        status: str,
        context_patch: dict | None = None,
        applied_decision_run_id: str | None = None,
    ) -> FeedbackSubmissionCreate:
        return FeedbackSubmissionCreate(
            id=feedback_id,
            decision_run_id=decision_run_id,
            actor_type=feedback.actor_type,
            actor_id=feedback.actor_id,
            target_type=feedback.target_type,
            target_id=feedback.target_id,
            feedback_type=feedback.feedback_type,
            description=feedback.description,
            evidence_path=feedback.evidence_path,
            feedback_kind=feedback.kind,
            context_patch=context_patch,
            status=status,
            applied_decision_run_id=applied_decision_run_id,
            submitted_at=submitted_at,
        )
