"""Recommendation service orchestrating candidate generation, hard filtering, versioned weight ranking, and decision logging."""

from __future__ import annotations

import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone

from app.data.contracts import (
    AreaMode,
    BudgetInput,
    BudgetMode,
    CandidateSource,
    Consent,
    DecisionRunCreate,
    GeoPoint,
    Preferences,
    RankedResult,
    RestaurantCandidate,
    SearchArea,
    SearchContext,
    SearchFilters,
    SearchMode,
)

from app.data.database import connect_database, initialize_database
from app.data.repositories import DecisionRepository
from app.data.seed_db import seed_database
from app.features.recommendation.decision_storage import build_persistable_ranked_result
from app.features.recommendation.agent import (
    FacultyRecommendationAgent,
    RecommendationAgentError,
    RecommendationAgentProtocol,
    validate_and_merge_agent_rankings,
)

from app.features.recommendation.algorithm import (
    evaluate_hard_filters,
    rank_candidates_deterministically,
)

from app.features.recommendation.prompts import (
    FALLBACK_MODEL_VERSION,
    PROMPT_VERSION,
)

from app.features.recommendation.provider import (
    CandidateFetchBundle,
    CandidateProviderProtocol,
    ExternalCandidateProviderError,
    ExternalPlacesCandidateProvider,
    LocalDatabaseCandidateProvider,
)

from app.features.recommendation.google_places_provider import (
    GooglePlacesCandidateProvider,
)
from app.features.recommendation.refinement_store import DEFAULT_REFINEMENT_STORE, RefinementStore
from app.features.recommendation.rerank import (
    RERANK_PROMPT_VERSION,
    RERANK_TOP_K,
    FacultyRerankAgent,
    RerankAgentProtocol,
    apply_rerank,
    should_rerank,
)
from app.features.recommendation.schemas import (
    ProgressiveRecommendation,
    RecommendationEnvelope,
    RefinementResult,
    RecommendationMetadata,
    SourceStrategyMetrics,
    StrategyComparisonReport,
)
from app.features.recommendation.weights import (
    ScoringMode,
    WeightProfile,
    resolve_weight_profile,
)


class RecommendationService:
    """Orchestrates candidate generation, deterministic hard filters, versioned weight + AI ranking, and persistence."""

    def __init__(
        self,
        *,
        connection: sqlite3.Connection | None = None,
        database_path: str | None = None,
        local_provider: CandidateProviderProtocol | None = None,
        external_provider: CandidateProviderProtocol | None = None,
        agent: RecommendationAgentProtocol | None = None,
        allow_local_fallback_on_external_error: bool = True,
        weight_version: str | None = None,
        custom_weight_profile: WeightProfile | None = None,
        scoring_mode: ScoringMode = "hybrid",
        persist_runs: bool = True,
    ) -> None:
        self._external_connection = connection
        self._database_path = database_path
        self._local_provider = local_provider or LocalDatabaseCandidateProvider(
            connection=connection,
            database_path=database_path,
        )

        self._selected_provider = os.getenv(
            "RESTAURANT_PROVIDER", "local"
        ).strip().lower()

        self._google_ready = (
            os.getenv("ENABLE_GOOGLE_PLACES", "false")
            .strip().lower() == "true"
            and bool(os.getenv("GOOGLE_MAPS_API_KEY", "").strip())
        )

        if external_provider is not None:
            self._external_provider = external_provider
        elif self._selected_provider == "google":
            self._external_provider = GooglePlacesCandidateProvider()
        elif self._selected_provider == "auto" and self._google_ready:
            self._external_provider = GooglePlacesCandidateProvider()
        else:
            self._external_provider = ExternalPlacesCandidateProvider()

        self._agent = agent or FacultyRecommendationAgent()
        self._allow_local_fallback = allow_local_fallback_on_external_error
        self._weight_version = weight_version
        self._custom_weight_profile = custom_weight_profile
        self._scoring_mode: ScoringMode = scoring_mode
        self._persist_runs = persist_runs

    def _acquire_connection(self) -> tuple[sqlite3.Connection, bool]:
        if self._external_connection is not None:
            return self._external_connection, False

        initialize_database(self._database_path)
        connection = connect_database(self._database_path)
        count = connection.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]

        if count == 0:
            seed_database(connection)

        return connection, True

    def _enrich_google_candidates(
        self,
        bundle: CandidateFetchBundle,
        search_context: SearchContext,
    ) -> CandidateFetchBundle:
        google_candidates = [
            candidate
            for candidate in bundle.candidates
            if candidate.id.startswith("google:")
        ]

        if not google_candidates:
            return bundle

        connection, should_close = self._acquire_connection()

        try:
            records = connection.execute(
                """
                SELECT id, external_id
                FROM restaurants
                WHERE is_active = 1
                  AND LOWER(external_provider) IN (
                      'google', 'google_places', 'google-places'
                  )
                  AND external_id IS NOT NULL
                """
            ).fetchall()
        finally:
            if should_close:
                connection.close()

        identities = {}

        for record in records:
            identities.setdefault(
                record["external_id"], []
            ).append(record["id"])

        matched_ids = {}

        for candidate in google_candidates:
            place_id = candidate.id.split(":", 1)[1]
            matches = identities.get(place_id, [])

            if len(matches) == 1:
                matched_ids[candidate.id] = matches[0]

        if not matched_ids:
            return bundle

        local_bundle = self._local_provider.fetch_candidates(
            search_context
        )

        local_candidates = {
            candidate.id: candidate
            for candidate in local_bundle.candidates
        }

        candidates = []
        tags = dict(bundle.tags_by_restaurant_id)
        menus = dict(bundle.has_active_menu_by_id)
        warnings = list(bundle.warnings)
        seen = set()

        for candidate in bundle.candidates:
            local_id = matched_ids.get(candidate.id)
            local = local_candidates.get(local_id)

            if local is not None:
                candidate = local.model_copy(
                    update={
                        "warnings": list(dict.fromkeys([
                            *local.warnings,
                            "Đã đối chiếu định danh Google Places với dữ liệu SQLite.",
                        ]))
                    }
                )

                tags[candidate.id] = (
                    local_bundle.tags_by_restaurant_id.get(
                        candidate.id, []
                    )
                )

                menus[candidate.id] = (
                    local_bundle.has_active_menu_by_id.get(
                        candidate.id, False
                    )
                )

            if candidate.id not in seen:
                candidates.append(candidate)
                seen.add(candidate.id)

        return CandidateFetchBundle(
            source=bundle.source,
            candidates=candidates,
            tags_by_restaurant_id=tags,
            has_active_menu_by_id=menus,
            warnings=warnings,
        )

    def _fetch_candidate_bundle(
        self,
        search_context: SearchContext,
    ) -> tuple[CandidateFetchBundle, CandidateSource, list[str]]:
        requested = search_context.candidate_source
        warnings: list[str] = []

        if requested == CandidateSource.LOCAL:
            use_external = False

        elif requested == CandidateSource.EXTERNAL:
            use_external = True

        else:
            use_external = (
                self._selected_provider == "overpass"
                or (
                    self._selected_provider in {"google", "auto"}
                    and self._google_ready
                )
            )

        if not use_external:
            bundle = self._local_provider.fetch_candidates(
                search_context
            )

            warnings.extend(bundle.warnings)

            return bundle, CandidateSource.LOCAL, warnings

        try:
            if (
                self._selected_provider == "google"
                and not self._google_ready
            ):
                raise ExternalCandidateProviderError(
                    "Google Places is disabled or missing an API key."
                )

            bundle = self._external_provider.fetch_candidates(
                search_context
            )

            if isinstance(
                self._external_provider,
                GooglePlacesCandidateProvider,
            ):
                bundle = self._enrich_google_candidates(
                    bundle,
                    search_context,
                )

            warnings.extend(bundle.warnings)

            if (
                requested == CandidateSource.AUTO
                and isinstance(
                    self._external_provider,
                    GooglePlacesCandidateProvider,
                )
                and not bundle.candidates
                and self._allow_local_fallback
            ):
                warnings.append(
                    "Google Places không tìm thấy quán trong vùng đã chọn."
                )

                warnings.append(
                    "Đã chuyển sang nguồn dữ liệu cục bộ (SQLite)."
                )

                local_bundle = self._local_provider.fetch_candidates(
                    search_context
                )

                warnings.extend(local_bundle.warnings)

                return (
                    local_bundle,
                    CandidateSource.LOCAL,
                    warnings,
                )

            return bundle, CandidateSource.EXTERNAL, warnings

        except ExternalCandidateProviderError as exc:
            warnings.append(
                f"Nguồn dữ liệu bên ngoài không khả dụng: {exc}"
            )

            if not self._allow_local_fallback:
                return (
                    CandidateFetchBundle(
                        source=CandidateSource.EXTERNAL,
                        candidates=[],
                    ),
                    CandidateSource.EXTERNAL,
                    warnings,
                )

            warnings.append(
                "Đã chuyển sang nguồn dữ liệu cục bộ (SQLite)."
            )

            bundle = self._local_provider.fetch_candidates(
                search_context
            )

            warnings.extend(bundle.warnings)

            return bundle, CandidateSource.LOCAL, warnings

    def recommend_with_metadata(
        self,
        search_context: SearchContext,
        *,
        excluded_restaurant_ids: list[str] | None = None,
        parent_decision_run_id: str | None = None,
        iteration: int = 1,
        applied_feedback: list[str] | None = None,
        scoring_mode_override: ScoringMode | None = None,
    ) -> RecommendationEnvelope:
        """Run full recommendation pipeline and return RankedResult + diagnostic metadata."""

        scoring_mode: ScoringMode = scoring_mode_override or self._scoring_mode
        start_ns = time.perf_counter_ns()
        decision_run_id = f"decision-{uuid.uuid4().hex[:12]}"

        active_profile = self._custom_weight_profile or resolve_weight_profile(
            self._weight_version,
            search_context.mode,
        )

        bundle, effective_source, pipeline_warnings = (
            self._fetch_candidate_bundle(search_context)
        )
        total_fetched = len(bundle.candidates)

        excluded_ids = set(excluded_restaurant_ids or [])
        filtered_candidates: list[RestaurantCandidate] = []
        unverified_flags: dict[str, bool] = {}

        for candidate in bundle.candidates:
            if candidate.id in excluded_ids:
                continue
            has_menu = bundle.has_active_menu_by_id.get(
                candidate.id,
                bool(candidate.matching_dishes),
            )

            decision = evaluate_hard_filters(
                candidate,
                search_context,
                tags=bundle.tags_by_restaurant_id.get(candidate.id),
                has_active_menu=has_menu,
            )

            if not decision.passed:
                continue

            updated_candidate = candidate.model_copy(
                update={"warnings": decision.warnings}
            )

            filtered_candidates.append(updated_candidate)

            unverified_flags[candidate.id] = (
                decision.is_unverified_alternative
            )

        used_agent = False
        fallback_reason: str | None = None
        rejected_hallucinated_ids: list[str] = []
        model_version = FALLBACK_MODEL_VERSION
        prompt_version = PROMPT_VERSION

        if not filtered_candidates:
            ranked_items = []

            pipeline_warnings.append(
                "Không tìm thấy quán ăn thỏa mãn các bộ lọc cứng hiện tại."
            )
        elif scoring_mode == "deterministic":
            ranked_items = rank_candidates_deterministically(
                filtered_candidates,
                search_context,
                tags_by_restaurant_id=bundle.tags_by_restaurant_id,
                unverified_flags=unverified_flags,
                weight_profile=active_profile,
            )
            used_agent = False
            model_version = FALLBACK_MODEL_VERSION
            prompt_version = PROMPT_VERSION
        else:
            try:
                agent_response = self._agent.rank_candidates(
                    search_context,
                    filtered_candidates,
                    tags_by_restaurant_id=bundle.tags_by_restaurant_id,
                    weight_version=active_profile.weight_version,
                )

                validation = validate_and_merge_agent_rankings(
                    agent_response,
                    filtered_candidates,
                    search_context,
                    tags_by_restaurant_id=bundle.tags_by_restaurant_id,
                    unverified_flags=unverified_flags,
                    weight_profile=active_profile,
                    scoring_mode=scoring_mode,
                )

                ranked_items = validation.ranked_items

                rejected_hallucinated_ids = (
                    validation.rejected_hallucinated_ids
                )

                pipeline_warnings.extend(validation.warnings)

                used_agent = True

                model_version = (
                    agent_response.model_version
                    or self._agent.model_version
                )

                prompt_version = (
                    agent_response.prompt_version
                    or self._agent.prompt_version
                )

            except RecommendationAgentError as exc:
                fallback_reason = str(exc)

                pipeline_warnings.append(
                    f"AI Recommendation Agent không khả dụng ({exc}); đã sử dụng thuật toán xếp hạng xác định (deterministic fallback)."
                )

                ranked_items = rank_candidates_deterministically(
                    filtered_candidates,
                    search_context,
                    tags_by_restaurant_id=bundle.tags_by_restaurant_id,
                    unverified_flags=unverified_flags,
                    weight_profile=active_profile,
                )

                used_agent = False
                model_version = FALLBACK_MODEL_VERSION
                prompt_version = PROMPT_VERSION

        elapsed_ms = max(
            1,
            int((time.perf_counter_ns() - start_ns) / 1_000_000),
        )

        ranked_result = RankedResult(
            decision_run_id=decision_run_id,
            items=ranked_items,
        )

        if self._persist_runs:
            self._persist_decision_run(
                decision_run_id=decision_run_id,
                search_context=search_context,
                candidate_ids=[c.id for c in filtered_candidates],
                ranked_result=ranked_result,
                model_version=model_version,
                prompt_version=prompt_version,
                weight_version=active_profile.weight_version,
                latency_ms=elapsed_ms,
                parent_decision_run_id=parent_decision_run_id,
                iteration=iteration,
                applied_feedback=applied_feedback or [],
                excluded_restaurant_ids=sorted(excluded_ids),
            )

        metadata = RecommendationMetadata(
            decision_run_id=decision_run_id,
            mode=search_context.mode,
            requested_source=search_context.candidate_source,
            effective_source=effective_source,
            scoring_mode=scoring_mode,
            used_agent=used_agent,
            fallback_reason=fallback_reason,
            model_version=model_version,
            prompt_version=prompt_version,
            weight_version=active_profile.weight_version,
            latency_ms=elapsed_ms,
            total_fetched=total_fetched,
            total_after_hard_filter=len(filtered_candidates),
            rejected_hallucinated_ids=rejected_hallucinated_ids,
            warnings=pipeline_warnings,
        )

        return RecommendationEnvelope(
            decision_run_id=decision_run_id,
            items=ranked_items,
            metadata=metadata,
        )

    # ------------------------------------------------------------------
    # FINAL-05 v3: deterministic first, AI re-rank of top-K as refinement
    # ------------------------------------------------------------------

    def refine_with_rerank(
        self,
        search_context: SearchContext,
        det_envelope: RecommendationEnvelope,
        *,
        rerank_agent: RerankAgentProtocol | None = None,
        scoring_mode: ScoringMode | None = None,
        tags_by_restaurant_id: dict[str, list[str]] | None = None,
    ) -> RefinementResult:
        """Run the AI re-rank on the deterministic top-K and return the validated refinement."""

        agent = rerank_agent or FacultyRerankAgent()
        mode: ScoringMode = scoring_mode or ("agent_only" if self._scoring_mode == "agent_only" else "hybrid")
        profile = self._custom_weight_profile or resolve_weight_profile(self._weight_version, search_context.mode)
        det_items = list(det_envelope.items)
        start_ns = time.perf_counter_ns()
        if not should_rerank(search_context, det_items):
            return RefinementResult(
                refinement_id=det_envelope.decision_run_id,
                status="skipped",
                items=det_items,
                prompt_version=RERANK_PROMPT_VERSION,
                warnings=["Không cần AI: ít hơn 2 ứng viên hoặc người dùng đã chọn cách sắp xếp khác."],
            )
        if tags_by_restaurant_id is None:
            tags_by_restaurant_id = self._fetch_candidate_bundle(search_context)[0].tags_by_restaurant_id
        try:
            response = agent.rerank(
                search_context,
                det_items[:RERANK_TOP_K],
                tags_by_restaurant_id=tags_by_restaurant_id,
            )
        except RecommendationAgentError as exc:
            return RefinementResult(
                refinement_id=det_envelope.decision_run_id,
                status="failed",
                items=det_items,
                model_version=agent.model_version,
                prompt_version=RERANK_PROMPT_VERSION,
                fallback_reason=str(exc)[:300],
                latency_ms=int((time.perf_counter_ns() - start_ns) / 1_000_000),
                warnings=["AI không phản hồi kịp; giữ nguyên kết quả của thuật toán."],
            )
        outcome = apply_rerank(det_items, response, search_context, scoring_mode=mode, alpha=profile.agent_blend_alpha)
        return RefinementResult(
            refinement_id=det_envelope.decision_run_id,
            status="done",
            items=outcome.items,
            model_version=agent.model_version,
            prompt_version=RERANK_PROMPT_VERSION,
            scoring_mode=mode,
            latency_ms=int((time.perf_counter_ns() - start_ns) / 1_000_000),
            rejected_hallucinated_ids=outcome.rejected_ids,
            explanations_from_agent=outcome.explanations_used,
            explanations_rejected=len(outcome.explanations_rejected),
            warnings=outcome.warnings,
        )

    def recommend_progressive(
        self,
        search_context: SearchContext,
        *,
        rerank_agent: RerankAgentProtocol | None = None,
        store: "RefinementStore | None" = None,
    ) -> ProgressiveRecommendation:
        """Return the deterministic ranking immediately; schedule the AI refinement in the background."""

        det = self.recommend_with_metadata(search_context, scoring_mode_override="deterministic")
        target = store or DEFAULT_REFINEMENT_STORE
        if not should_rerank(search_context, list(det.items)):
            return ProgressiveRecommendation(result=det, refinement_id=None, refinement_status="skipped")
        # Read tags here: SQLite connections must not cross into the worker thread.
        tags = self._fetch_candidate_bundle(search_context)[0].tags_by_restaurant_id
        target.submit(
            det.decision_run_id,
            lambda: self.refine_with_rerank(search_context, det, rerank_agent=rerank_agent, tags_by_restaurant_id=tags),
        )
        return ProgressiveRecommendation(result=det, refinement_id=det.decision_run_id, refinement_status="pending")

    def recommend(self, search_context: SearchContext) -> RankedResult:
        """Execute recommendation pipeline and return the canonical RankedResult contract."""

        envelope = self.recommend_with_metadata(search_context)

        return RankedResult(
            decision_run_id=envelope.decision_run_id,
            items=envelope.items,
        )

    def _persist_decision_run(
        self,
        *,
        decision_run_id: str,
        search_context: SearchContext,
        candidate_ids: list[str],
        ranked_result: RankedResult,
        model_version: str,
        prompt_version: str,
        weight_version: str,
        latency_ms: int,
        parent_decision_run_id: str | None = None,
        iteration: int = 1,
        applied_feedback: list[str] | None = None,
        excluded_restaurant_ids: list[str] | None = None,
    ) -> None:
        connection, should_close = self._acquire_connection()

        try:
            decision_repo = DecisionRepository(connection)

            decision_repo.save(
                DecisionRunCreate(
                    id=decision_run_id,
                    mode=search_context.mode,
                    search_context=search_context,
                    candidate_source=search_context.candidate_source,
                    candidate_ids=candidate_ids,
                    ranked_result=build_persistable_ranked_result(ranked_result),
                    model_version=model_version,
                    prompt_version=prompt_version,
                    weight_version=weight_version,
                    latency_ms=latency_ms,
                    status="completed",
                    created_at=datetime.now(timezone.utc),
                    parent_decision_run_id=parent_decision_run_id,
                    iteration=iteration,
                    applied_feedback=applied_feedback or [],
                    excluded_restaurant_ids=excluded_restaurant_ids or [],
                )
            )
        finally:
            if should_close:
                connection.close()

    def compare_candidate_strategies(
        self,
        queries: list[tuple[str, str, SearchContext]] | None = None,
    ) -> StrategyComparisonReport:
        """Evaluate Local-first vs. External-first across the standard test query suite."""
        benchmark_queries = (
            queries or build_default_evaluation_queries()
        )

        local_metrics: list[SourceStrategyMetrics] = []
        external_metrics: list[SourceStrategyMetrics] = []

        for query_id, query_label, base_context in benchmark_queries:
            for source_literal, source_enum, target_list in (
                ("local", CandidateSource.LOCAL, local_metrics),
                ("external", CandidateSource.EXTERNAL, external_metrics),
            ):
                ctx = base_context.model_copy(
                    update={"candidate_source": source_enum}
                )

                envelope = self.recommend_with_metadata(ctx)
                items = envelope.items
                meta = envelope.metadata

                verified_count = sum(
                    1
                    for item in items
                    if not item.is_unverified_alternative
                )

                unverified_count = sum(
                    1
                    for item in items
                    if item.is_unverified_alternative
                )

                avg_used = (
                    round(
                        sum(len(item.signals_used) for item in items)
                        / len(items),
                        2,
                    )
                    if items
                    else 0.0
                )

                avg_missing = (
                    round(
                        sum(len(item.missing_signals) for item in items)
                        / len(items),
                        2,
                    )
                    if items
                    else 0.0
                )

                target_list.append(
                    SourceStrategyMetrics(
                        query_id=query_id,
                        query_label=query_label,
                        candidate_source=source_literal,
                        candidate_count=len(items),
                        verified_candidate_count=verified_count,
                        unverified_alternative_count=unverified_count,
                        top_restaurant_ids=[
                            item.restaurant.id for item in items[:3]
                        ],
                        top_score=items[0].score if items else None,
                        avg_available_signals=avg_used,
                        avg_missing_signals=avg_missing,
                        latency_ms=meta.latency_ms if meta else 1,
                        used_fallback=bool(
                            meta and not meta.used_agent
                        ),
                        warnings=list(meta.warnings) if meta else [],
                    )
                )

        return StrategyComparisonReport(
            local_runs=local_metrics,
            external_runs=external_metrics,
            recommended_default="local",
            summary=(
                "Local-first (CandidateSource.LOCAL) được chọn làm mặc định vì cung cấp đầy đủ "
                "dữ liệu menu, giá món ăn theo người, trạng thái xác minh và tín hiệu độ tin cậy đánh giá. "
                "External-first chỉ cung cấp tọa độ/tên quán từ bản đồ nên thiếu giá món và review chi tiết."
            ),
        )


def build_default_evaluation_queries() -> list[tuple[str, str, SearchContext]]:
    """Build balanced test query scenarios covering both Direct Search and Recommendation."""

    center = GeoPoint(lat=10.7693, lng=106.6992)

    default_area = SearchArea(
        mode=AreaMode.CIRCLE,
        radius_km=6.0,
    )

    default_consent = Consent(
        location_gps=True,
        preferences=True,
        eating_history=False,
    )

    return [
        (
            "Q1-direct-bun-bo",
            "Direct search: Tìm món 'bún bò' có ngân sách 90,000đ/người",
            SearchContext(
                mode=SearchMode.DIRECT,
                query="bún bò",
                search_center=center,
                search_area=default_area,
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=90_000,
                    per_person_budget=90_000,
                    total_budget=180_000,
                ),
                diner_count=2,
                filters=SearchFilters(
                    min_rating=4.0,
                    open_now=False,
                    sort_by="recommended",
                ),
                consent=default_consent,
            ),
        ),
        (
            "Q2-direct-com-tam",
            "Direct search: Tìm món 'cơm tấm' bữa trưa nhanh ngân sách 75,000đ",
            SearchContext(
                mode=SearchMode.DIRECT,
                query="cơm tấm",
                search_center=center,
                search_area=default_area,
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=75_000,
                    per_person_budget=75_000,
                    total_budget=75_000,
                ),
                diner_count=1,
                filters=SearchFilters(min_rating=4.0, open_now=False, sort_by="recommended"),
                consent=default_consent,
            ),
        ),
        (
            "Q3-cold-start",
            "Cold start: Gợi ý quán ăn khi người dùng mới xác nhận chưa có ưu tiên",
            SearchContext(
                mode=SearchMode.RECOMMENDATION,
                query=None,
                preferences=Preferences(
                    cuisines=[],
                    flavors=[],
                    occasion=None,
                    history_items=None,
                    is_cold_start=True,
                ),
                search_center=center,
                search_area=default_area,
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=100_000,
                    per_person_budget=100_000,
                    total_budget=200_000,
                ),
                diner_count=2,
                filters=SearchFilters(
                    min_rating=4.0,
                    open_now=False,
                    sort_by="recommended",
                ),
                consent=Consent(
                    location_gps=True,
                    preferences=False,
                    eating_history=False,
                ),
            ),
        ),
        (
            "Q3-strict-budget",
            "Budget filter: Lọc ngân sách chặt 70,000đ/người (loại quán giá cao đã xác minh)",
            SearchContext(
                mode=SearchMode.RECOMMENDATION,
                query="",
                preferences=Preferences(
                    cuisines=["vietnamese"],
                    flavors=[],
                    occasion="quick-lunch",
                    is_cold_start=False,
                ),
                search_center=center,
                search_area=default_area,
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=70_000,
                    per_person_budget=70_000,
                    total_budget=70_000,
                ),
                diner_count=1,
                filters=SearchFilters(
                    min_rating=4.0,
                    open_now=False,
                    sort_by="recommended",
                ),
                consent=default_consent,
            ),
        ),
        (
            "Q4-missing-menu-vegetarian",
            "Recommendation: Tìm quán chay yên tĩnh (bao gồm quán thiếu menu/rating)",
            SearchContext(
                mode=SearchMode.RECOMMENDATION,
                query="chay",
                preferences=Preferences(
                    cuisines=["mon-chay"],
                    flavors=["khong-gian-yen-tinh"],
                    occasion="gap-go-lich-su",
                    is_cold_start=False,
                ),
                search_center=center,
                search_area=default_area,
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=100_000,
                    per_person_budget=100_000,
                    total_budget=200_000,
                ),
                diner_count=2,
                filters=SearchFilters(
                    min_rating=4.5,
                    open_now=False,
                    sort_by="recommended",
                ),
                consent=default_consent,
            ),
        ),
        (
            "Q5-seafood-group-missing-data",
            "Recommendation: Đi ăn nhóm / hải sản (kiểm tra cảnh báo thiếu menu & review bất thường)",
            SearchContext(
                mode=SearchMode.RECOMMENDATION,
                query=None,
                preferences=Preferences(
                    cuisines=["mon-nuong-lau", "com-viet"],
                    flavors=[],
                    occasion="hop-nhom-ban",
                    is_cold_start=False,
                ),
                search_center=center,
                search_area=SearchArea(
                    mode=AreaMode.CIRCLE,
                    radius_km=8.0,
                ),
                budget=BudgetInput(
                    mode=BudgetMode.PER_PERSON,
                    amount=120_000,
                    per_person_budget=120_000,
                    total_budget=480_000,
                ),
                diner_count=4,
                filters=SearchFilters(
                    min_rating=4.0,
                    open_now=False,
                    sort_by="recommended",
                ),
                consent=default_consent,
            ),
        ),
    ]
