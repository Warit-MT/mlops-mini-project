(() => {
  "use strict";

  const PER_PAGE = 50;
  const RISK_LABELS = { 1: "Safe", 2: "Low", 3: "Medium", 4: "High", 5: "Critical" };
  const RISK_COLORS = { 1: "#22c55e", 2: "#3b82f6", 3: "#eab308", 4: "#f97316", 5: "#dc2626" };

  const TYPE_PALETTE = [
    "#8b5cf6", "#a78bfa", "#22c55e", "#06b6d4", "#eab308",
    "#f97316", "#ef4444", "#3b82f6", "#14b8a6", "#f472b6",
    "#6ee7b7", "#fbbf24", "#94a3b8", "#64748b", "#c084fc",
    "#fb7185", "#e879f9",
  ];

  let allData = [];
  let filtered = [];
  let page = 0;

  const $ = (s) => document.querySelector(s);
  const $$ = (s) => document.querySelectorAll(s);

  /* ---------- Init ---------- */
  async function init() {
    $("#tableBody").innerHTML =
      '<tr><td colspan="6" class="loading-state"><span class="spinner"></span>Loading predictions...</td></tr>';

    try {
      const [dataRes, summaryRes] = await Promise.all([
        fetch("predictions.json"),
        fetch("summary.json"),
      ]);

      if (!dataRes.ok || !summaryRes.ok) throw new Error("Failed to fetch data files");

      allData = await dataRes.json();
      const summary = await summaryRes.json();

      renderSummary(summary);
      renderRiskChart(summary.risk_level_distribution);
      renderTypeChart(summary.scam_type_distribution);
      populateTypeFilter(summary.scam_type_distribution);

      filtered = [...allData];
      page = 0;
      renderTable();
      bindEvents();

      $("#statusText").textContent = `${summary.total.toLocaleString()} predictions loaded`;
    } catch (err) {
      $("#tableBody").innerHTML =
        `<tr><td colspan="6" class="loading-state" style="color:var(--red)">Failed to load data: ${err.message}</td></tr>`;
      $("#statusText").textContent = "Error loading data";
    }
  }

  /* ---------- Summary ---------- */
  function renderSummary(summary) {
    const d = summary.risk_level_distribution;
    const safe = d["1"] || 0;
    const warn = (d["2"] || 0) + (d["3"] || 0);
    const danger = (d["4"] || 0) + (d["5"] || 0);

    animateNum($("#totalCount"), summary.total);
    animateNum($("#safeCount"), safe);
    animateNum($("#warnCount"), warn);
    animateNum($("#dangerCount"), danger);
  }

  function animateNum(el, target) {
    const dur = 700;
    const start = performance.now();
    function tick(now) {
      const p = Math.min((now - start) / dur, 1);
      const ease = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * ease).toLocaleString();
      if (p < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  /* ---------- Risk Chart ---------- */
  function renderRiskChart(dist) {
    const chart = $("#riskChart");
    chart.innerHTML = "";
    const max = Math.max(...Object.values(dist), 1);

    for (let lv = 1; lv <= 5; lv++) {
      const count = dist[lv] || 0;
      const pct = (count / max) * 100;
      const color = RISK_COLORS[lv];

      const col = document.createElement("div");
      col.className = "bar-col fade-in";
      col.style.animationDelay = `${(lv - 1) * 60}ms`;
      col.innerHTML = `
        <span class="bar-val">${count.toLocaleString()}</span>
        <div class="bar" style="height:${Math.max(pct, 3)}%;background:${color}"></div>
        <span class="bar-lbl"><strong>Lv ${lv}</strong>${RISK_LABELS[lv]}</span>
      `;
      chart.appendChild(col);
    }
  }

  /* ---------- Type Chart ---------- */
  function renderTypeChart(dist) {
    const chart = $("#typeChart");
    chart.innerHTML = "";
    const entries = Object.entries(dist).sort((a, b) => b[1] - a[1]);
    const max = Math.max(...entries.map((e) => e[1]), 1);

    entries.forEach(([type, count], i) => {
      const pct = (count / max) * 100;
      const color = TYPE_PALETTE[i % TYPE_PALETTE.length];
      const name = type.replace(/_/g, " ");

      const row = document.createElement("div");
      row.className = "hbar-row fade-in";
      row.style.animationDelay = `${i * 40}ms`;
      row.innerHTML = `
        <span class="hbar-name" title="${name}">${name}</span>
        <div class="hbar-track">
          <div class="hbar-fill" style="width:${Math.max(pct, 1)}%;background:${color}"></div>
        </div>
        <span class="hbar-val" style="color:${color}">${count.toLocaleString()}</span>
      `;
      chart.appendChild(row);
    });
  }

  /* ---------- Type Filter ---------- */
  function populateTypeFilter(dist) {
    const sel = $("#typeFilter");
    Object.keys(dist).sort().forEach((type) => {
      const opt = document.createElement("option");
      opt.value = type;
      opt.textContent = type.replace(/_/g, " ");
      sel.appendChild(opt);
    });
  }

  /* ---------- Filters ---------- */
  function applyFilters() {
    const q = $("#searchInput").value.toLowerCase().trim();
    const risk = $("#riskFilter").value;
    const type = $("#typeFilter").value;
    const sort = $("#sortSelect").value;

    filtered = allData.filter((row) => {
      if (risk !== "all" && row.risk_level !== parseInt(risk)) return false;
      if (type !== "all" && row.scam_type !== type) return false;
      if (q && !row.text_full.toLowerCase().includes(q)) return false;
      return true;
    });

    switch (sort) {
      case "risk_desc":
        filtered.sort((a, b) => b.risk_level - a.risk_level || b.risk_score - a.risk_score);
        break;
      case "risk_asc":
        filtered.sort((a, b) => a.risk_level - b.risk_level || a.risk_score - b.risk_score);
        break;
      case "conf_desc":
        filtered.sort((a, b) => b.confidence_level - a.confidence_level);
        break;
      default:
        filtered.sort((a, b) => parseInt(a.id) - parseInt(b.id));
    }

    page = 0;
    renderTable();
  }

  /* ---------- Table ---------- */
  function renderTable() {
    const tbody = $("#tableBody");
    const total = Math.ceil(filtered.length / PER_PAGE) || 1;
    const start = page * PER_PAGE;
    const rows = filtered.slice(start, start + PER_PAGE);

    $("#showingCount").textContent = filtered.length.toLocaleString();
    $("#totalRows").textContent = allData.length.toLocaleString();
    $("#pageInfo").textContent = `${page + 1} / ${total}`;
    $("#prevBtn").disabled = page === 0;
    $("#nextBtn").disabled = page >= total - 1;

    if (!rows.length) {
      tbody.innerHTML =
        '<tr><td colspan="6" class="loading-state">No matching results</td></tr>';
      return;
    }

    tbody.innerHTML = rows.map((r) => `
      <tr data-id="${r.id}">
        <td style="color:var(--text-3);font-variant-numeric:tabular-nums">${r.id}</td>
        <td><div class="text-cell" title="${esc(r.text)}">${esc(r.text)}</div></td>
        <td><span class="risk-badge risk-${r.risk_level}">${r.risk_level} ${RISK_LABELS[r.risk_level]}</span></td>
        <td style="font-variant-numeric:tabular-nums;color:var(--text-2)">${r.risk_score.toFixed(2)}</td>
        <td><span class="type-badge ${r.scam_type === "benign_or_unknown" ? "benign" : ""}">${r.scam_type.replace(/_/g, " ")}</span></td>
        <td>
          <div class="conf-wrap">
            <div class="conf-track"><div class="conf-fill" style="width:${r.confidence_level * 100}%;background:${confColor(r.confidence_level)}"></div></div>
            <span class="conf-pct" style="color:${confColor(r.confidence_level)}">${(r.confidence_level * 100).toFixed(0)}%</span>
          </div>
        </td>
      </tr>
    `).join("");
  }

  function confColor(c) {
    if (c >= 0.8) return "var(--green)";
    if (c >= 0.6) return "var(--yellow)";
    return "var(--red)";
  }

  function esc(t) {
    const d = document.createElement("div");
    d.textContent = t;
    return d.innerHTML;
  }

  /* ---------- Modal ---------- */
  function openModal(id) {
    const row = allData.find((r) => String(r.id) === String(id));
    if (!row) return;

    const rc = RISK_COLORS[row.risk_level];
    const cc = confColor(row.confidence_level);
    const tc = confColor(row.confidence_type);

    $("#modalTitle").textContent = `Prediction #${row.id}`;
    $("#modalContent").innerHTML = `
      <div class="detail-scores">
        <div class="detail-score">
          <span class="val" style="color:${rc}">${row.risk_level}</span>
          <span class="lbl">Risk Level (${RISK_LABELS[row.risk_level]})</span>
        </div>
        <div class="detail-score">
          <span class="val" style="color:${rc}">${row.risk_score.toFixed(2)}</span>
          <span class="lbl">Risk Score</span>
        </div>
        <div class="detail-score">
          <span class="val" style="color:${cc}">${(row.confidence_level * 100).toFixed(0)}%</span>
          <span class="lbl">Confidence</span>
        </div>
      </div>

      <div class="detail-field">
        <div class="detail-field-label">Scam Type</div>
        <div class="detail-field-value">
          <span class="type-badge ${row.scam_type === "benign_or_unknown" ? "benign" : ""}" style="font-size:.88rem;padding:4px 12px">
            ${row.scam_type.replace(/_/g, " ")}
          </span>
          <span style="margin-left:10px;font-size:.84rem;color:${tc};font-weight:600">${(row.confidence_type * 100).toFixed(0)}% confidence</span>
        </div>
      </div>

      <div class="detail-field">
        <div class="detail-field-label">Full Text</div>
        <div class="detail-full-text">${esc(row.text_full)}</div>
      </div>
    `;

    $("#modalOverlay").classList.add("active");
    document.body.style.overflow = "hidden";
  }

  function closeModal() {
    $("#modalOverlay").classList.remove("active");
    document.body.style.overflow = "";
  }

  /* ---------- Navigation ---------- */
  function setActiveNav(section) {
    $$(".nav-item").forEach((el) => {
      el.classList.toggle("active", el.dataset.section === section);
    });
  }

  /* ---------- Events ---------- */
  function bindEvents() {
    let debounce;
    $("#searchInput").addEventListener("input", () => {
      clearTimeout(debounce);
      debounce = setTimeout(applyFilters, 250);
    });

    $("#riskFilter").addEventListener("change", applyFilters);
    $("#typeFilter").addEventListener("change", applyFilters);
    $("#sortSelect").addEventListener("change", applyFilters);

    $("#prevBtn").addEventListener("click", () => {
      if (page > 0) { page--; renderTable(); scrollToTable(); }
    });
    $("#nextBtn").addEventListener("click", () => {
      if (page < Math.ceil(filtered.length / PER_PAGE) - 1) { page++; renderTable(); scrollToTable(); }
    });

    $("#tableBody").addEventListener("click", (e) => {
      const tr = e.target.closest("tr");
      if (tr && tr.dataset.id) openModal(tr.dataset.id);
    });

    $("#modalClose").addEventListener("click", closeModal);
    $("#modalOverlay").addEventListener("click", (e) => {
      if (e.target === e.currentTarget) closeModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeModal();
    });

    $$(".nav-item").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        const section = el.dataset.section;
        setActiveNav(section);
        const target = document.getElementById(section);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
        if (window.innerWidth <= 768) $("#sidebar").classList.remove("open");
      });
    });

    $("#menuToggle").addEventListener("click", () => {
      $("#sidebar").classList.toggle("open");
    });

    document.addEventListener("click", (e) => {
      const sidebar = $("#sidebar");
      const toggle = $("#menuToggle");
      if (window.innerWidth <= 768 && sidebar.classList.contains("open") &&
          !sidebar.contains(e.target) && !toggle.contains(e.target)) {
        sidebar.classList.remove("open");
      }
    });

    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) setActiveNav(entry.target.id);
      });
    }, { rootMargin: "-40% 0px -60% 0px" });

    document.querySelectorAll("section[id]").forEach((s) => observer.observe(s));
  }

  function scrollToTable() {
    $(".table-wrap").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  /* ---------- Theme ---------- */
  function initTheme() {
    const saved = localStorage.getItem("seeker-theme");
    if (saved) {
      document.documentElement.setAttribute("data-theme", saved);
    }
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("seeker-theme", next);
  }

  /* ---------- Boot ---------- */
  initTheme();
  document.addEventListener("DOMContentLoaded", () => {
    init();
    $("#themeToggle").addEventListener("click", toggleTheme);
    $("#topbarThemeToggle").addEventListener("click", toggleTheme);
  });
})();
