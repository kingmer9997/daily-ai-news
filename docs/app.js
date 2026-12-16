(() => {
  const STORAGE_KEY = "daily_ai_news_saved_v1";
  const THEME_KEY = "daily_ai_news_theme_v1";

  const feedEl = document.getElementById("feed");
  const counterEl = document.getElementById("cardCounter");
  const progressEl = document.getElementById("progressBar");
  const dateSelectEl = document.getElementById("dateSelect");
  const swipeHintEl = document.getElementById("swipeHint");
  const toastEl = document.getElementById("toast");
  const themeToggleEl = document.getElementById("themeToggle");
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));

  let allCards = [];
  let visibleCards = [];
  let activeFilter = "all";
  let currentIndex = 0;
  let savedMap = loadSaved();
  let toastTimer = null;

  /* 라이트/다크 테마 초기화 (기본: 가독성 좋은 라이트) */
  function applyTheme(theme) {
    const t = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", t);
    themeToggleEl.textContent = t === "dark" ? "☀️" : "🌙";
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute("content", t === "dark" ? "#0c0f16" : "#f4f5f7");
    try {
      localStorage.setItem(THEME_KEY, t);
    } catch {
      // 무시
    }
  }

  themeToggleEl.addEventListener("click", () => {
    const cur = document.documentElement.getAttribute("data-theme");
    applyTheme(cur === "dark" ? "light" : "dark");
  });

  try {
    applyTheme(localStorage.getItem(THEME_KEY) || "light");
  } catch {
    applyTheme("light");
  }

  function loadSaved() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  }

  function persistSaved() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(savedMap));
    } catch {
      // 저장 공간 제한 시 무시
    }
  }

  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 1800);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /**
   * 1) Gemini가 넣어준 **강조** 문법을 하이라이트로 변환
   * 2) **강조**가 없으면 핵심 숫자+단위(예: 3배, 6분, 50%, 100억)를 자동 하이라이트
   */
  function formatHighlight(raw) {
    const safe = escapeHtml(raw);
    let out = safe.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');
    if (out.includes("**")) {
      return out.replace(/\*\*([^*]+)\*\*/g, '<mark class="hl">$1</mark>');
    }
    return out.replace(
      /(\d+(?:\.\d+)?\s?(?:배|%|분|초|시간|일|개월|년|억|만|조|원|달러|GB|TB|개|건|위))/g,
      '<mark class="hl">$1</mark>'
    );
  }

  function formatTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const m = d.getMonth() + 1;
    const day = d.getDate();
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    return `${m}/${day} ${hh}:${mm}`;
  }

  function importanceBadge(score) {
    if (score >= 5) return `<span class="importance-badge">🔥 오늘의 핵심</span>`;
    if (score === 4) return `<span class="importance-badge">⚡ 주목</span>`;
    return "";
  }

  /** 주제에 맞는 깔끔한 벡터 일러스트 SVG 반환 */
  function topicIllustrationSvg(text) {
    const t = String(text || "").toLowerCase();
    if (/보안|해킹|취약점|사이버|공격|방어/.test(t)) {
      return `<svg class="infographic-svg" viewBox="0 0 96 96" fill="none" aria-hidden="true">
        <rect x="8" y="8" width="80" height="80" rx="22" fill="currentColor" fill-opacity="0.1"/>
        <path d="M48 20L70 29V47C70 61 60.5 72.5 48 77C35.5 72.5 26 61 26 47V29L48 20Z" stroke="currentColor" stroke-width="3.2" fill="currentColor" fill-opacity="0.14"/>
        <path d="M39 48L45.5 54.5L58 41" stroke="currentColor" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>`;
    }
    if (/속도|성능|단축|배|시간|벤치마크|최적화|빌드|ci/.test(t)) {
      return `<svg class="infographic-svg" viewBox="0 0 96 96" fill="none" aria-hidden="true">
        <rect x="8" y="8" width="80" height="80" rx="22" fill="currentColor" fill-opacity="0.1"/>
        <rect x="22" y="54" width="12" height="20" rx="4" fill="currentColor" fill-opacity="0.35"/>
        <rect x="42" y="40" width="12" height="34" rx="4" fill="currentColor" fill-opacity="0.65"/>
        <rect x="62" y="24" width="12" height="50" rx="4" fill="currentColor"/>
        <path d="M24 38L44 26L68 18" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
      </svg>`;
    }
    if (/모델|llm|gpt|클로드|제미나이|오픈ai|인공지능|ai|에이전트|학습/.test(t)) {
      return `<svg class="infographic-svg" viewBox="0 0 96 96" fill="none" aria-hidden="true">
        <rect x="8" y="8" width="80" height="80" rx="22" fill="currentColor" fill-opacity="0.1"/>
        <circle cx="48" cy="48" r="14" fill="currentColor" fill-opacity="0.2" stroke="currentColor" stroke-width="3"/>
        <circle cx="26" cy="30" r="6" fill="currentColor"/><circle cx="70" cy="30" r="6" fill="currentColor"/>
        <circle cx="26" cy="66" r="6" fill="currentColor"/><circle cx="70" cy="66" r="6" fill="currentColor"/>
        <path d="M31 34L38 40M65 34L58 40M31 62L38 56M65 62L58 56" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>
      </svg>`;
    }
    return `<svg class="infographic-svg" viewBox="0 0 96 96" fill="none" aria-hidden="true">
      <rect x="8" y="8" width="80" height="80" rx="22" fill="currentColor" fill-opacity="0.1"/>
      <rect x="22" y="24" width="52" height="48" rx="10" stroke="currentColor" stroke-width="3" fill="currentColor" fill-opacity="0.12"/>
      <path d="M32 38H64M32 48H56M32 58H48" stroke="currentColor" stroke-width="3.2" stroke-linecap="round"/>
    </svg>`;
  }

  function buildInfographicHtml(card, timeStr) {
    const firstMetric = Array.isArray(card.metrics) && card.metrics[0];
    const kicker = firstMetric ? escapeHtml(firstMetric.label || "핵심 데이터") : escapeHtml(card.source);
    const stat = firstMetric ? escapeHtml(firstMetric.value) : "핵심 브리핑";
    return `
      <div class="infographic-hero">
        <div class="infographic-copy">
          <span class="infographic-kicker">${kicker}</span>
          <div class="infographic-stat">${stat}</div>
        </div>
        ${topicIllustrationSvg(`${card.title} ${card.one_liner || ""}`)}
      </div>
      <div class="visual-badge-row">
        <span class="visual-source-pill">${escapeHtml(card.source)}</span>
        ${timeStr ? `<span class="visual-time-pill">${escapeHtml(timeStr)}</span>` : ""}
      </div>`;
  }

  function buildVisualHtml(card, timeStr) {
    if (card.image_url) {
      return `
        <div class="card-visual" data-fallback-idx="${card._renderIdx}">
          <img src="${escapeHtml(card.image_url)}" alt="${escapeHtml(card.title)}" loading="lazy" referrerpolicy="no-referrer" />
          <div class="card-visual-overlay"></div>
          <div class="visual-badge-row">
            <span class="visual-source-pill">${escapeHtml(card.source)}</span>
            ${timeStr ? `<span class="visual-time-pill">${escapeHtml(timeStr)}</span>` : ""}
          </div>
        </div>`;
    }
    return `<div class="card-visual">${buildInfographicHtml(card, timeStr)}</div>`;
  }

  function getFilteredCards() {
    if (activeFilter === "saved") return Object.values(savedMap);
    if (activeFilter === "all") return allCards;
    return allCards.filter((c) => c.category === activeFilter);
  }

  function updateCounter(idx) {
    const total = visibleCards.length;
    if (total === 0) {
      counterEl.textContent = "0 / 0";
      progressEl.style.width = "0%";
      return;
    }
    const safeIdx = Math.max(0, Math.min(total - 1, idx));
    currentIndex = safeIdx;
    counterEl.textContent = `${safeIdx + 1} / ${total}`;
    progressEl.style.width = `${((safeIdx + 1) / total) * 100}%`;
  }

  function renderCards() {
    visibleCards = getFilteredCards();
    feedEl.scrollTop = 0;

    if (visibleCards.length === 0) {
      const msg =
        activeFilter === "saved"
          ? "저장한 뉴스가 아직 없어요.<br/>아래 ★ 버튼을 눌러 보관해 보세요."
          : "이 카테고리에 표시할 뉴스가 없어요.";
      feedEl.innerHTML = `
        <section class="card card--state">
          <div class="state-box">
            <h2>비어 있어요</h2>
            <p>${msg}</p>
          </div>
        </section>`;
      updateCounter(0);
      swipeHintEl.classList.add("hidden");
      return;
    }

    feedEl.innerHTML = visibleCards
      .map((card, idx) => {
        const cat = ["ainews", "library", "github", "tech", "geeknews", "aitimes"].includes(card.category)
          ? card.category
          : "ainews";
        const isSaved = Boolean(savedMap[card.url]);
        const rawLines = Array.isArray(card.summary_lines) ? card.summary_lines.filter(Boolean) : [];
        const tldr = (card.one_liner || rawLines[0] || "").trim();
        const detailLines = rawLines.length > 0 ? rawLines : tldr ? [tldr] : [];
        const howToUse = Array.isArray(card.how_to_use) ? card.how_to_use.filter(Boolean) : [];

        const chevronSvg = `<svg class="acc-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>`;

        const summaryHtml = detailLines
          .map(
            (line) => `
              <li class="summary-item">
                <span class="summary-dot" aria-hidden="true"></span>
                <span>${formatHighlight(line)}</span>
              </li>`
          )
          .join("");

        const howtoHtml = howToUse
          .map(
            (step, i) => `
              <li class="howto-item">
                <span class="howto-step">${i + 1}</span>
                <span>${formatHighlight(step)}</span>
              </li>`
          )
          .join("");

        const tagsHtml = (card.tags || [])
          .slice(0, 3)
          .map((t) => `<span class="tag-chip">#${escapeHtml(t)}</span>`)
          .join("");

        const timeStr = formatTime(card.published_at);
        card._renderIdx = idx;

        const metrics = Array.isArray(card.metrics) ? card.metrics.filter((m) => m && m.value).slice(0, 2) : [];
        const metricsHtml =
          metrics.length > 0
            ? `<div class="metrics-row">
                ${metrics
                  .map(
                    (m) => `
                      <div class="metric-tile">
                        <span class="metric-label">${escapeHtml(m.label || "핵심 수치")}</span>
                        <span class="metric-value">${escapeHtml(m.value)}</span>
                      </div>`
                  )
                  .join("")}
              </div>`
            : "";

        return `
          <article class="card card--${cat}" data-index="${idx}" data-url="${escapeHtml(card.url)}">
            <div class="card-sheet">
              ${buildVisualHtml(card, timeStr)}

              <div class="card-body">
                ${
                  importanceBadge(card.importance)
                    ? `<div class="meta-row">${importanceBadge(card.importance)}</div>`
                    : ""
                }

                <h1 class="card-title">${escapeHtml(card.title)}</h1>

                ${metricsHtml}

                <div class="acc-group">
                  ${
                    card.easy_explain
                      ? `<details class="info-acc info-acc--easy">
                          <summary class="acc-trigger">
                            <span class="acc-title">💡 쉬운 설명</span>
                            ${chevronSvg}
                          </summary>
                          <div class="acc-body">${formatHighlight(card.easy_explain)}</div>
                        </details>`
                      : ""
                  }

                  ${
                    tldr
                      ? `<details class="info-acc">
                          <summary class="acc-trigger">
                            <span class="acc-title">📌 핵심 요약</span>
                            ${chevronSvg}
                          </summary>
                          <div class="acc-body">${formatHighlight(tldr)}</div>
                        </details>`
                      : ""
                  }

                  ${
                    summaryHtml
                      ? `<details class="info-acc">
                          <summary class="acc-trigger">
                            <span class="acc-title">📄 자세한 내용</span>
                            ${chevronSvg}
                          </summary>
                          <div class="acc-body"><ul class="summary-list">${summaryHtml}</ul></div>
                        </details>`
                      : ""
                  }

                  ${
                    howtoHtml
                      ? `<details class="info-acc info-acc--howto">
                          <summary class="acc-trigger">
                            <span class="acc-title">🛠️ 사용 방법</span>
                            ${chevronSvg}
                          </summary>
                          <div class="acc-body"><ol class="howto-list">${howtoHtml}</ol></div>
                        </details>`
                      : ""
                  }
                </div>

                ${tagsHtml ? `<div class="tag-row">${tagsHtml}</div>` : ""}
              </div>
            </div>

            <div class="card-footer">
              <a class="read-btn" href="${escapeHtml(card.url)}" target="_blank" rel="noopener noreferrer">
                <span>원문 보기</span>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M7 17L17 7M7 7h10v10"/>
                </svg>
              </a>

              <button class="icon-btn ${isSaved ? "saved" : ""}" data-action="save" data-index="${idx}" aria-label="저장" title="저장">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="${isSaved ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>
                </svg>
              </button>

              <button class="icon-btn" data-action="share" data-index="${idx}" aria-label="공유" title="공유">
                <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/>
                  <line x1="8.59" y1="13.51" x2="15.42" y2="17.49"/>
                  <line x1="15.41" y1="6.51" x2="8.59" y2="10.49"/>
                </svg>
              </button>

              ${
                idx < visibleCards.length - 1
                  ? `<button class="icon-btn" data-action="next" data-index="${idx}" aria-label="다음 뉴스" title="다음 뉴스">
                      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M12 5v14M19 12l-7 7-7-7"/>
                      </svg>
                    </button>`
                  : ""
              }
            </div>
          </article>`;
      })
      .join("");

    updateCounter(0);
    // 이미지 로드 실패 시 깨진 아이콘 대신 자동 SVG 인포그래픽으로 즉시 대체
    feedEl.querySelectorAll(".card-visual img").forEach((imgEl) => {
      imgEl.addEventListener("error", () => {
        const box = imgEl.closest(".card-visual");
        if (!box) return;
        const cIdx = Number(box.dataset.fallbackIdx);
        const card = visibleCards[cIdx];
        if (!card) return;
        box.innerHTML = buildInfographicHtml(card, formatTime(card.published_at));
      });
    });

    if (visibleCards.length > 1) {
      swipeHintEl.classList.remove("hidden");
    } else {
      swipeHintEl.classList.add("hidden");
    }
  }

  function scrollToCard(idx) {
    const target = feedEl.querySelector(`.card[data-index="${idx}"]`);
    if (target) target.scrollIntoView({ behavior: "smooth" });
  }

  async function loadDates() {
    try {
      const res = await fetch("./data/dates.json", { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      const dates = data.dates || [];
      if (dates.length === 0) return;

      dateSelectEl.innerHTML = dates
        .map((d, i) => `<option value="${escapeHtml(d)}">${i === 0 ? `오늘 (${d})` : d}</option>`)
        .join("");
    } catch {
      // dates.json 없으면 기본 옵션 유지
    }
  }

  async function loadNews(dateKey = "latest") {
    const file = dateKey === "latest" ? "./data/latest.json" : `./data/${dateKey}.json`;
    try {
      const res = await fetch(file, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      allCards = Array.isArray(data.cards) ? data.cards : [];
      renderCards();
    } catch (err) {
      feedEl.innerHTML = `
        <section class="card card--state">
          <div class="state-box">
            <h2>뉴스를 불러오지 못했어요</h2>
            <p>잠시 후 다시 시도해 주세요. (${escapeHtml(err.message)})</p>
          </div>
        </section>`;
      updateCounter(0);
    }
  }

  let scrollRaf = null;
  feedEl.addEventListener("scroll", () => {
    if (scrollRaf) return;
    scrollRaf = requestAnimationFrame(() => {
      scrollRaf = null;
      const h = feedEl.clientHeight || window.innerHeight;
      const idx = Math.round(feedEl.scrollTop / h);
      if (idx !== currentIndex) {
        updateCounter(idx);
        swipeHintEl.classList.add("hidden");
      }
    });
  });

  feedEl.addEventListener("click", async (e) => {
    const btn = e.target.closest(".icon-btn");
    if (!btn) return;
    const action = btn.dataset.action;
    const idx = Number(btn.dataset.index);
    const card = visibleCards[idx];
    if (!card) return;

    if (action === "save") {
      if (savedMap[card.url]) {
        delete savedMap[card.url];
        showToast("저장에서 제거했어요");
      } else {
        savedMap[card.url] = card;
        showToast("뉴스를 저장했어요 ★");
      }
      persistSaved();
      if (activeFilter === "saved") {
        renderCards();
      } else {
        const isSaved = Boolean(savedMap[card.url]);
        btn.classList.toggle("saved", isSaved);
        const poly = btn.querySelector("polygon");
        if (poly) poly.setAttribute("fill", isSaved ? "currentColor" : "none");
      }
    } else if (action === "share") {
      const shareText = `[${card.source}] ${card.title}\n${card.url}`;
      if (navigator.share) {
        try {
          await navigator.share({ title: card.title, text: card.one_liner || card.title, url: card.url });
          return;
        } catch {
          // 사용자 취소 시 무시
        }
      }
      try {
        await navigator.clipboard.writeText(shareText);
        showToast("링크를 복사했어요");
      } catch {
        showToast("링크 복사를 지원하지 않는 환경이에요");
      }
    } else if (action === "next") {
      scrollToCard(idx + 1);
    }
  });

  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.filter;
      tabBtns.forEach((b) => {
        const isActive = b === btn;
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-selected", String(isActive));
      });
      renderCards();
    });
  });

  dateSelectEl.addEventListener("change", (e) => {
    loadNews(e.target.value);
  });

  window.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "PageDown") {
      e.preventDefault();
      scrollToCard(Math.min(visibleCards.length - 1, currentIndex + 1));
    } else if (e.key === "ArrowUp" || e.key === "PageUp") {
      e.preventDefault();
      scrollToCard(Math.max(0, currentIndex - 1));
    }
  });

  (async function init() {
    await loadDates();
    await loadNews("latest");
  })();
})();
