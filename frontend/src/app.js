
import './styles/global.css';
import { createAppShell } from './core/ui/app-shell.js';
import { mountHome } from './features/home/index.js';
import { mountRestaurantDiscovery } from './features/restaurant-discovery/index.js';
import { mountSearchArea } from './features/search-area/index.js';
import {
  fetchRecommendations,
   mountRecommendation,
  parseNaturalRequest,
} from './features/recommendation/index.js';
import { mountResults } from './features/results/index.js';
import { mountMenu } from './features/menu/index.js';
import { fetchRestaurantMenu } from './features/menu/api.js';
import { mountBudget } from './features/budget/index.js';
import { mountReviewReliability } from './features/review-reliability/index.js';
import { analyzeReviews } from './features/review-reliability/api.js';
import { mountAdminOcr } from './features/admin-ocr/index.js';
import { computeRestaurantRoute } from './features/search-area/routes-api.js';
import { distanceKm, isValidPoint } from './core/geo.js';
import {
  mountFeedbackRefinement,
  refineRecommendations,
  refinementSummaryText,
} from './features/feedback-refinement/index.js';

const appRoot = document.querySelector('#app');

if (!appRoot) {
  throw new Error('Không tìm thấy phần tử #app để khởi tạo giao diện.');
}

let activeFeature = null;
let selectedRestaurant = null;
let currentSearchContext = null;
let currentMenu = [];
let selectedMenuItems = [];
let mealRestaurantId = null;
let menuLoadAttemptedForId = null;
let currentRankedResult = null;
let currentResultsError = null;
let currentMenuState = 'idle';
let currentMenuError = null;
let restaurantReturnRoute = '/search';
let pendingDirectDraft = null;
let pendingRecommendationDraft = null;
let routeVersion = 0;
let menuRequestVersion = 0;
let navigationTimer = null;
let currentFeedbackTarget = null;
let refinementHistory = [];
let currentRefinementSummary = null;

function currentRoute() {
  const route = window.location.hash.replace(/^#/, '') || '/';
  return route.startsWith('/') ? route : `/${route}`;
}

function navigate(route) {
  const nextHash = `#${route}`;
  if (window.location.hash === nextHash) renderRoute();
  else window.location.hash = nextHash;
}

function isActiveRoute(version, route) {
  return routeVersion === version && currentRoute() === route;
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error ?? 'Lỗi không xác định.');
}

function menuRestaurant(restaurant) {
  if (!restaurant) return null;

  const route = restaurant.travelMinutes == null
    ? null
    : `${restaurant.distanceKm ?? 'Chưa rõ'} km · ${restaurant.travelMinutes} phút`;

  return {
    ...restaurant,
    route: restaurant.route ?? route,
    verificationStatus: restaurant.verificationStatus
      ?? (restaurant.menuVerified ? 'verified' : 'unverified'),
  };
}

function totalSelectedQuantity() {
  return selectedMenuItems.reduce(
    (total, selection) => total + Number(selection.quantity || 0),
    0,
  );
}

function prepareRestaurantMeal() {
  if (!selectedRestaurant) return false;
  if (mealRestaurantId === selectedRestaurant.id) return true;

  menuRequestVersion += 1;
  mealRestaurantId = selectedRestaurant.id;
  currentMenu = [];
  currentMenuState = 'idle';
  currentMenuError = null;
  selectedMenuItems = [];
  menuLoadAttemptedForId = null;

  return true;
}

const shell = createAppShell(appRoot, {
  onBack() {
    const route = currentRoute();

    if (route === '/search' || route === '/recommendation' || route === '/admin/ocr') navigate('/');
    else if (route === '/results') navigate(currentSearchContext?.mode === 'direct' ? '/search' : '/recommendation');
    else if (route === '/feedback') navigate('/results');
    else if (route === '/restaurant-detail' || route === '/menu') navigate(restaurantReturnRoute);
    else if (route === '/budget') navigate('/restaurant-detail');
    else if (route === '/review-reliability') navigate('/restaurant-detail');
    else navigate('/');
  },

  onClearSelection() {
    activeFeature?.clearSelection?.();

    if (currentRoute() === '/restaurant-detail' || currentRoute() === '/menu') {
      selectedMenuItems = [];
      shell.showToast('Đã bỏ các món đang chọn.', 'info');
    } else {
      selectedRestaurant = null;
      shell.showToast('Đã bỏ lựa chọn quán.', 'info');
    }

    shell.setSelection(null);
  },

  onContinueSelection() {
    const route = currentRoute();

    if ((route === '/search' || route === '/results') && selectedRestaurant) {
      restaurantReturnRoute = route;
      navigate('/restaurant-detail');
    } else if ((route === '/restaurant-detail' || route === '/menu') && totalSelectedQuantity() > 0) {
      navigate('/budget');
    }
  },
});

function showRouteLoading(label, nextRoute) {
  window.clearTimeout(navigationTimer);

  const version = routeVersion;
  const sourceRoute = currentRoute();

  shell.setLoading(true, label);

  navigationTimer = window.setTimeout(() => {
    navigationTimer = null;

    if (!isActiveRoute(version, sourceRoute)) return;

    shell.setLoading(false);
    navigate(nextRoute);
  }, 260);
}

function renderHomeRoute() {
  document.title = 'Food Decision - Chọn cách bắt đầu';

  menuRequestVersion += 1;
  selectedRestaurant = null;
  currentSearchContext = null;
  currentMenu = [];
  currentMenuState = 'idle';
  currentMenuError = null;
  selectedMenuItems = [];
  mealRestaurantId = null;
  menuLoadAttemptedForId = null;
  currentRankedResult = null;
  currentResultsError = null;
  currentFeedbackTarget = null;
  refinementHistory = [];
  currentRefinementSummary = null;
  shell.setSelection(null);
  shell.setBackAction({ visible: false });

  activeFeature = mountHome(shell.main, {
    onContinue(mode) {
      showRouteLoading(
        mode === 'direct'
          ? 'Đang mở luồng tìm theo món...'
          : 'Đang mở luồng gợi ý phù hợp...',
        mode === 'direct' ? '/search' : '/recommendation',
      );
    },
  });
}

function renderSearchRoute() {
  document.title = 'Food Decision - Tìm quán theo món';

  selectedRestaurant = null;
  currentSearchContext = null;

  shell.setSelection(null);
  shell.setBackAction({ visible: true, label: 'Trang chủ' });

  shell.main.innerHTML = `
    <header class="ui-page-hero">
      <div>
        <p class="ui-kicker">Tìm theo món</p>
        <h1>Tìm một nơi đúng gu của bạn</h1>
        <p class="ui-page-hero__lead">Chọn vị trí và vùng trên bản đồ, rồi tìm món bạn muốn ăn.</p>
      </div>
    </header>

    <div class="search-workspace">
      <aside class="search-workspace__panel search-workspace__filters" data-role="search-area" aria-label="Điều kiện tìm kiếm"></aside>

      <div class="search-workspace__content" data-mobile-view="map">
        <div class="search-workspace__switch" role="group" aria-label="Chế độ xem kết quả">
          <button class="ui-button ui-button--outline" type="button" data-view="map" aria-pressed="true">Bản đồ</button>
          <button class="ui-button ui-button--outline" type="button" data-view="list" aria-pressed="false">Danh sách</button>
        </div>

        <section class="search-workspace__panel search-workspace__map" data-role="map-area" aria-label="Bản đồ tìm quán"></section>

        <section class="search-workspace__panel search-workspace__results" data-role="discovery" aria-labelledby="restaurant-result-title"></section>
      </div>
    </div>`;

  const content = shell.main.querySelector('.search-workspace__content');
  shell.setSelectionAnchor(
  content.querySelector('[data-role="discovery"]')
  );

  const viewButtons = [...content.querySelectorAll('[data-view]')];

  let mapResizeFrame = null;
  let routeRequestVersion = 0;
  let searchPageActive = true;

  function setMobileView(view) {
    content.dataset.mobileView = view;

    for (const button of viewButtons) {
      button.setAttribute(
        'aria-pressed',
        String(button.dataset.view === view),
      );
    }

    window.cancelAnimationFrame(mapResizeFrame);

    if (view === 'map') {
      mapResizeFrame = window.requestAnimationFrame(() => {
        searchArea.invalidateSize();

        if (selectedRestaurant) {
          searchArea.selectRestaurant(selectedRestaurant.id);
        }
      });
    }
  }

  function selectRestaurant(restaurant, source) {
    const id = restaurant?.id ?? null;
    const selectionChanged = selectedRestaurant?.id !== restaurant?.id;

    if (selectionChanged) routeRequestVersion += 1;

    selectedRestaurant = restaurant;

    const mobile = window.matchMedia('(max-width: 850px)').matches;

    if (restaurant && mobile) {
      setMobileView(source === 'map' ? 'list' : 'map');
    }

    discovery.selectRestaurant(id, {
      focus: source === 'map',
    });

    if (mobile && source === 'list') {
      searchArea.invalidateSize();
    }

    searchArea.selectRestaurant(id, {
      pan: !mobile || source === 'list',
    });

    shell.setSelection(restaurant ? {
      label: 'Quán đã chọn',
      name: restaurant.name,
      actionLabel: 'Xem thực đơn',
    } : null);

    if (restaurant && selectionChanged) {
      shell.showToast(`Đã chọn ${restaurant.name}.`, 'success');
    }
  }

  function openDetail(restaurant) {
    selectedRestaurant = restaurant;
    restaurantReturnRoute = '/search';
    navigate('/restaurant-detail');
  }

  const initialDirectDraft = pendingDirectDraft;
  pendingDirectDraft = null;

  const discovery = mountRestaurantDiscovery(content.querySelector('[data-role="discovery"]'), {
    showSelectionBar: false,
    onResultsChange: (restaurants) => searchArea.setRestaurants(restaurants),
    onDecisionRunChange: (decisionRunId, metadata) => {
      currentRankedResult = decisionRunId ? { decisionRunId, metadata, items: [] } : null;
    },
    onBusyChange: (busy) => searchArea.setBusy(busy),
    onSelectRestaurant: (restaurant) => selectRestaurant(restaurant, 'list'),
    onOpenDetail: openDetail,
    onReset: () => searchArea.reset(),
    onSwitchMode: () => navigate('/recommendation'),
    onResultsLoaded: (rankedResult) => {
      currentRankedResult = rankedResult;
      currentResultsError = null;
      refinementHistory = [];
      currentRefinementSummary = null;
    },
    onOpenFeedback: (target) => {
      if (!currentRankedResult?.decisionRunId) {
        shell.showToast('Chưa có phiên kết quả để gửi phản hồi.', 'warning');
        return;
      }
      currentFeedbackTarget = target;
      navigate('/feedback');
    },
  });

  const searchArea = mountSearchArea(
    shell.main.querySelector('[data-role="search-area"]'),
    content.querySelector('[data-role="map-area"]'),
    {
      initialDraft: initialDirectDraft,
      onParseRequest: parseNaturalRequest,
      onSearch: (context) => {
        routeRequestVersion += 1;
        currentSearchContext = context;
        return discovery.search(context);
      },
      onClearResults: () => discovery.clearResults(),
      onSwitchMode: (_targetMode, parsedDraft = null) => {
        pendingRecommendationDraft = parsedDraft ?? null;
        navigate('/recommendation');
      },
      onSelectRestaurant: (restaurant) => selectRestaurant(restaurant, 'map'),

      onOpenDetail: openDetail,

      onRequestRoute: async (restaurant) => {
        const origin = searchArea.getRouteOrigin?.()
          ?? currentSearchContext?.routeOrigin
          ?? currentSearchContext?.searchCenter;
        const requestVersion = ++routeRequestVersion;

        if (!isValidPoint(origin)) {
          shell.showToast(
            'Vui lòng bật GPS hoặc chọn điểm xuất phát trên bản đồ.',
            'warning',
          );
          return;
        }

        const isCurrentRequest = () => (
          searchPageActive
          && currentRoute() === '/search'
          && requestVersion === routeRequestVersion
        );

        const showFallback = () => {
          const km = distanceKm(origin, restaurant.location);
          const fallbackMessage = km == null
            ? 'Không xác định được khoảng cách đến quán.'
            : `Chưa có tuyến đường thực tế. Khoảng cách đường chim bay ước tính: ${km.toFixed(2)} km.`;

          searchArea.showRouteFallbackText?.(fallbackMessage);
          shell.showToast(fallbackMessage, 'warning');
        };

        try {
          const result = await computeRestaurantRoute(
            origin,
            restaurant.location,
          );

          if (!isCurrentRequest()) return;

          if (result.status !== 'available') {
            showFallback();
            return;
          }

          const distanceMeters = result.distance_meters ?? result.distanceMeters;
          const durationSeconds = result.duration_seconds ?? result.durationSeconds;
          const geometry = result.geometry;

          if (
            typeof distanceMeters !== 'number'
            || !Number.isFinite(distanceMeters)
            || distanceMeters < 0
            || typeof durationSeconds !== 'number'
            || !Number.isFinite(durationSeconds)
            || durationSeconds < 0
            || !Array.isArray(geometry)
            || geometry.length < 2
          ) {
            showFallback();
            return;
          }

          const distance = (distanceMeters / 1000).toFixed(2);
          const minutes = Math.max(1, Math.ceil(durationSeconds / 60));
          const summaryText = `Lộ trình tới ${restaurant.name}: ${distance} km · Khoảng ${minutes} phút.`;

          const drawn = searchArea.drawRoute?.(geometry, summaryText);
          if (!drawn) {
            showFallback();
            return;
          }

          shell.showToast(summaryText, 'success');
        } catch {
          if (!isCurrentRequest()) return;
          showFallback();
        }
      },

      onOpenGoogleMaps: (restaurant) => {
        const origin = currentSearchContext?.routeOrigin;
        const destination = restaurant?.location;

        if (!isValidPoint(destination)) {
          shell.showToast('Tọa độ quán không hợp lệ.', 'warning');
          return;
        }

        const params = new URLSearchParams({
          api: '1',
          destination: `${destination.lat},${destination.lng}`,
          travelmode: 'driving',
        });

        if (isValidPoint(origin)) {
          params.set('origin', `${origin.lat},${origin.lng}`);
        }

        window.open(
          `https://www.google.com/maps/dir/?${params.toString()}`,
          '_blank',
          'noopener,noreferrer',
        );
      },
    },
  );

  for (const button of viewButtons) {
    button.addEventListener('click', () => {
      setMobileView(button.dataset.view);
    });
  }

  activeFeature = {
    clearSelection: () => selectRestaurant(null, 'list'),

    unmount() {
      searchPageActive = false;
      routeRequestVersion += 1;
      window.cancelAnimationFrame(mapResizeFrame);
      discovery.destroy();
      searchArea.destroy();
    },
  };
  if (initialDirectDraft?.query) {
    searchArea.search();
  }
}

function renderRecommendationRoute() {
  document.title = 'Food Decision - Gợi ý món phù hợp';

  selectedRestaurant = null;

  shell.setSelection(null);
  shell.setBackAction({ visible: true, label: 'Trang chủ' });
  const initialDraft = pendingRecommendationDraft;
  pendingRecommendationDraft = null;
  const version = routeVersion;
  let submitVersion = 0;

  activeFeature = mountRecommendation(shell.main, {
    initialDraft,
    onParseRequest: parseNaturalRequest,
    async onSubmit(searchContext) {
      const requestVersion = ++submitVersion;

      const isCurrentRequest = () => (
        isActiveRoute(version, '/recommendation')
        && requestVersion === submitVersion
      );

      currentSearchContext = searchContext;
      currentRankedResult = null;
      currentResultsError = null;
      refinementHistory = [];
      currentRefinementSummary = null;
      shell.setLoading(true, 'Đang tìm ứng viên và xếp hạng gợi ý...');

      try {
        const result = await fetchRecommendations(searchContext);

        if (!isCurrentRequest()) return;

        currentRankedResult = result;

        shell.showToast(
          'Đã xếp hạng quán từ dữ liệu backend.',
          'success',
        );

        navigate('/results');
      } catch (error) {
        if (!isCurrentRequest()) return;

        currentResultsError = errorMessage(error);

        shell.showToast(
          `Không gọi được backend: ${currentResultsError}`,
          'warning',
        );

        navigate('/results');
      } finally {
        if (isCurrentRequest()) {
          shell.setLoading(false);
        }
      }
    },
    onSwitchMode(_targetMode, directDraft = null) {
      pendingDirectDraft = directDraft ?? null;
      navigate('/search');
    },
  });
}

function renderResultsRoute() {
  document.title = 'Food Decision - Kết quả được xếp hạng';

  selectedRestaurant = null;

  shell.setSelection(null);
  shell.setBackAction({
    visible: true,
    label: 'Sở thích & bối cảnh',
  });

  activeFeature = mountResults(shell.main, {
    searchContext: currentSearchContext,
    rankedItems: currentRankedResult?.items ?? [],
    errorMessage: currentResultsError,

    onSelectRestaurant(restaurant) {
      selectedRestaurant = restaurant;

      shell.setSelection(restaurant ? {
        label: 'Quán được chọn từ bảng xếp hạng',
        name: restaurant.name,
        actionLabel: 'Xem thực đơn',
      } : null);

      if (restaurant) {
        shell.showToast(`Đã chọn ${restaurant.name}.`, 'success');
      }
    },

    onOpenDetail(restaurant) {
      selectedRestaurant = restaurant;
      restaurantReturnRoute = '/results';
      navigate('/restaurant-detail');
    },
    onOpenFeedback(target) {
      if (!currentRankedResult?.decisionRunId) {
        shell.showToast('Chưa có phiên kết quả để gửi phản hồi.', 'warning');
        return;
      }
      currentFeedbackTarget = target;
      navigate('/feedback');
    },

    onChangeSearchContext() {
      navigate(currentSearchContext?.mode === 'direct' ? '/search' : '/recommendation');
    },

    onRetry() {
      navigate(currentSearchContext?.mode === 'direct' ? '/search' : '/recommendation');
    },
    refinementSummary: currentRefinementSummary,
    onUndoRefinement: refinementHistory.length ? () => {
      const previous = refinementHistory.pop();
      currentSearchContext = previous.searchContext;
      currentRankedResult = previous.rankedResult;
      currentRefinementSummary = previous.refinementSummary;
      shell.showToast('Đã quay lại kết quả trước lần điều chỉnh gần nhất.', 'info');
      navigate('/results');
    } : null,
  });
}

function renderFeedbackRoute() {
  if (!currentRankedResult?.decisionRunId || !currentSearchContext) {
    shell.showToast('Cần có kết quả xếp hạng trước khi gửi phản hồi.', 'warning');
    navigate(currentSearchContext?.mode === 'direct' ? '/search' : '/recommendation');
    return;
  }
  document.title = 'Food Decision - Phản hồi và tinh chỉnh';
  shell.setSelection(null);
  shell.setBackAction({ visible: true, label: 'Kết quả xếp hạng' });
  activeFeature = mountFeedbackRefinement(shell.main, {
    rankedResult: currentRankedResult,
    searchContext: currentSearchContext,
    initialTarget: currentFeedbackTarget,
    onBack() {
      navigate('/results');
    },
    async onRefine(payload) {
      shell.setLoading(true, 'Đang áp dụng phản hồi và xếp hạng lại...');
      try {
        const previous = {
          searchContext: structuredClone(currentSearchContext),
          rankedResult: structuredClone(currentRankedResult),
          refinementSummary: currentRefinementSummary,
        };
        const refined = await refineRecommendations(payload);
        refinementHistory.push(previous);
        currentSearchContext = refined.searchContext;
        currentRankedResult = {
          decisionRunId: refined.decisionRunId,
          items: refined.items,
        };
        currentRefinementSummary = {
          iteration: refined.iteration,
          text: refinementSummaryText(refined.changeSummary),
        };
        currentFeedbackTarget = null;
        shell.showToast('Đã áp dụng phản hồi và xếp hạng lại kết quả.', 'success');
        navigate('/results');
      } finally {
        shell.setLoading(false);
      }
    },
  });
}

function renderMenuRoute() {
  if (!prepareRestaurantMeal()) {
    navigate(restaurantReturnRoute);
    return;
  }

  document.title = `Food Decision - ${selectedRestaurant.name}`;

  shell.setSelection(null);
  shell.setBackAction({
    visible: true,
    label: restaurantReturnRoute === '/results'
      ? 'Kết quả xếp hạng'
      : 'Kết quả tìm quán',
  });

  activeFeature = mountMenu(shell.main, {
    restaurant: menuRestaurant(selectedRestaurant),
    menu: currentMenu,
    state: currentMenuState === 'idle' ? 'loading' : currentMenuState,
    errorMessage: currentMenuError,
    initialSelections: selectedMenuItems,

    onSelectionChange(selections, menuItems) {
      selectedMenuItems = selections.filter(
        (selection) => selection.quantity > 0,
      );

      currentMenu = menuItems;

      const quantity = totalSelectedQuantity();

      shell.setSelection(quantity > 0 ? {
        label: 'Món đã chọn',
        name: `${quantity} phần tại ${selectedRestaurant.name}`,
        actionLabel: 'Kiểm tra ngân sách',
      } : null);
    },

    onOpenReviewReliability() {
      navigate('/review-reliability');
    },

    onRetry() {
      menuRequestVersion += 1;
      menuLoadAttemptedForId = null;
      currentMenuState = 'loading';
      currentMenuError = null;

      activeFeature?.unmount?.();
      renderMenuRoute();
    },
  });

  const quantity = totalSelectedQuantity();

  if (quantity > 0) {
    shell.setSelection({
      label: 'Món đã chọn',
      name: `${quantity} phần tại ${selectedRestaurant.name}`,
      actionLabel: 'Kiểm tra ngân sách',
    });
  }

  const restaurantId = selectedRestaurant.id;

  if (menuLoadAttemptedForId !== restaurantId) {
    menuLoadAttemptedForId = restaurantId;
    currentMenuState = 'loading';

    const requestVersion = ++menuRequestVersion;

    const isCurrentRequest = () => (
      requestVersion === menuRequestVersion
      && mealRestaurantId === restaurantId
    );

    const isMenuRoute = () => (
      selectedRestaurant?.id === restaurantId
      && ['/restaurant-detail', '/menu'].includes(currentRoute())
    );

    fetchRestaurantMenu(restaurantId)
      .then((menuItems) => {
        if (!isCurrentRequest()) return;

        currentMenu = menuItems;
        currentMenuState = menuItems.length ? 'default' : 'empty';
        currentMenuError = null;
        selectedMenuItems = [];

        if (isMenuRoute()) {
          activeFeature?.unmount?.();
          renderMenuRoute();

          shell.showToast(
            menuItems.length
              ? 'Đã tải menu chuẩn hóa từ backend.'
              : 'Quán chưa có thực đơn được cung cấp.',
            menuItems.length ? 'success' : 'info',
          );
        }
      })
      .catch((error) => {
        if (!isCurrentRequest()) return;

        currentMenu = [];
        currentMenuState = 'error';
        currentMenuError = errorMessage(error);

        if (isMenuRoute()) {
          activeFeature?.unmount?.();
          renderMenuRoute();

          shell.showToast(
            `Chưa tải được menu backend: ${currentMenuError}`,
            'warning',
          );
        }
      });
  }
}

function renderReviewReliabilityRoute() {
  if (!selectedRestaurant) {
    navigate(restaurantReturnRoute);
    return;
  }

  document.title = `Food Decision - Độ tin cậy đánh giá tại ${selectedRestaurant.name}`;

  shell.setSelection(null);
  shell.setBackAction({
    visible: true,
    label: 'Chi tiết quán',
  });

  const summary = selectedRestaurant.reviewSummary ?? null;
  const restaurantId = selectedRestaurant.id;
  const version = routeVersion;

  let analysisVersion = 0;

  const feature = mountReviewReliability(shell.main, {
    restaurant: selectedRestaurant,
    summaryData: summary,
  });

  const loadAnalysis = async () => {
    const requestVersion = ++analysisVersion;

    const isCurrentRequest = () => (
      isActiveRoute(version, '/review-reliability')
      && selectedRestaurant?.id === restaurantId
      && requestVersion === analysisVersion
    );

    feature?.setViewState?.('loading');

    try {
      const nextSummary = await analyzeReviews(
        restaurantId,
        'combined',
      );

      if (!isCurrentRequest()) return;

      feature?.setSummaryData?.(nextSummary);
    } catch (error) {
      if (!isCurrentRequest()) return;

      feature?.setViewState?.('error');

      shell.showToast(
        `Không phân tích được review: ${errorMessage(error)}`,
        'warning',
      );
    }
  };

  shell.main.addEventListener(
    'review:retry-analysis',
    loadAnalysis,
  );

  activeFeature = {
    unmount() {
      analysisVersion += 1;

      shell.main.removeEventListener(
        'review:retry-analysis',
        loadAnalysis,
      );

      feature?.unmount?.();
    },
  };

  loadAnalysis();
}

function renderBudgetRoute() {
  if (!prepareRestaurantMeal()) {
    navigate(restaurantReturnRoute);
    return;
  }

  document.title = `Food Decision - Ngân sách tại ${selectedRestaurant.name}`;

  shell.setSelection(null);
  shell.setBackAction({
    visible: true,
    label: 'Thực đơn',
  });

  const recommendationBudget = currentSearchContext?.budget;

  const directBudgetPerPerson = currentSearchContext?.mode === 'direct'
    ? currentSearchContext.budgetPerPerson
    : null;

  activeFeature = mountBudget(shell.main, {
    restaurant: menuRestaurant(selectedRestaurant),
    menu: currentMenu,
    initialSelections: selectedMenuItems,
    initialDinerCount: currentSearchContext?.dinerCount ?? 2,
    initialBudget: recommendationBudget?.amount
      ?? directBudgetPerPerson
      ?? 200000,
    initialBudgetMode: recommendationBudget
      ? (recommendationBudget.mode === 'perPerson' ? 'perPerson' : 'total')
      : (directBudgetPerPerson != null ? 'perPerson' : 'total'),
  });
}

function renderAdminOcrRoute() {
  document.title = 'Food Decision - Admin OCR';

  shell.setSelection(null);
  shell.setBackAction({
    visible: true,
    label: 'Trang chủ',
  });

  const version = routeVersion;

  activeFeature = mountAdminOcr(shell.main, {
    onCompleted(result, restaurant) {
      if (!isActiveRoute(version, '/admin/ocr')) return;

      const name = restaurant?.name
        ?? result?.restaurantId
        ?? result?.restaurant_id
        ?? 'quán đã chọn';

      shell.showToast(
        `Đã OCR và lưu bản nháp menu cho ${name}.`,
        'success',
      );
    },
  });
}

function renderRoute() {
  routeVersion += 1;

  shell.setSelectionAnchor();

  window.clearTimeout(navigationTimer);
  navigationTimer = null;

  shell.setLoading(false);

  activeFeature?.unmount?.();
  activeFeature = null;

  const route = currentRoute();

  if (route === '/') renderHomeRoute();
  else if (route === '/search') renderSearchRoute();
  else if (route === '/recommendation') renderRecommendationRoute();
  else if (route === '/results') renderResultsRoute();
  else if (route === '/feedback') renderFeedbackRoute();
  else if (route === '/restaurant-detail' || route === '/menu') renderMenuRoute();
  else if (route === '/budget') renderBudgetRoute();
  else if (route === '/review-reliability') renderReviewReliabilityRoute();
  else if (route === '/admin/ocr') renderAdminOcrRoute();
  else {
    navigate('/');
    return;
  }

  window.scrollTo({
    top: 0,
    behavior: 'auto',
  });

  shell.focusMain();
}

window.addEventListener('hashchange', renderRoute);

renderRoute();
