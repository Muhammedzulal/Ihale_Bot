/* İhale Bot — Modern Web Arayüzü Uygulaması (OOP) */

class IhaleApp {
  constructor() {
    this.token = localStorage.getItem("ihalebot_token") || "";
    this.company = null;
    this.view = "overview";
    this.filters = { il: [], ihale_turu: [], alt_kategori: [] };
    this.docCatalog = {};
    this.charts = [];
    this.tendersOffset = 0;
    this.initTheme();
    this.bindGlobalEvents();
    this.bootstrap();
  }

  /* ---------------- Yardımcılar ---------------- */
  esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  fmtNum(n) {
    if (n === null || n === undefined || Number.isNaN(Number(n))) return "-";
    return Number(n).toLocaleString("tr-TR");
  }

  fmtTL(n) {
    if (n === null || n === undefined) return "-";
    return `${Math.round(Number(n)).toLocaleString("tr-TR")} ₺`;
  }

  toast(msg, isError = false) {
    const root = document.getElementById("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${isError ? "err" : ""}`;
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async api(path, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (this.token) headers["Authorization"] = `Bearer ${this.token}`;
    if (opts.json !== undefined) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.json);
      delete opts.json;
    }
    const res = await fetch(path, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `İstek hatası (${res.status})`);
    }
    return data;
  }

  /* ---------------- Tema (Gece / Gündüz) ---------------- */
  initTheme() {
    const saved = localStorage.getItem("ihalebot_theme") || "light";
    this.applyTheme(saved);
  }

  applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("ihalebot_theme", theme);
    const isDark = theme === "dark";
    document.getElementById("theme-icon").textContent = isDark ? "☀️" : "🌙";
    document.getElementById("theme-label").textContent = isDark ? "Gündüz Modu" : "Gece Modu";
    if (this.view === "overview" && this._lastStats) {
      this.renderOverviewCharts(this._lastStats);
    }
  }

  /* ---------------- Olay Bağlama ---------------- */
  bindGlobalEvents() {
    document.getElementById("btn-theme").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      this.applyTheme(cur === "dark" ? "light" : "dark");
    });

    document.querySelectorAll(".nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => this.switchView(btn.dataset.view));
    });

    document.getElementById("drawer-close").addEventListener("click", () => this.closeDrawer());
    document.getElementById("drawer-backdrop").addEventListener("click", () => this.closeDrawer());

    const modal = document.getElementById("auth-modal");
    document.getElementById("btn-auth-open").addEventListener("click", () => {
      if (this.company) {
        this.switchView("profile");
      } else {
        modal.classList.add("open");
      }
    });
    document.getElementById("auth-close").addEventListener("click", () => modal.classList.remove("open"));
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.classList.remove("open");
    });

    const tabLogin = document.getElementById("tab-btn-login");
    const tabReg = document.getElementById("tab-btn-register");
    const fLogin = document.getElementById("form-login");
    const fReg = document.getElementById("form-register");
    tabLogin.addEventListener("click", () => {
      tabLogin.classList.add("active");
      tabReg.classList.remove("active");
      fLogin.classList.remove("hidden");
      fReg.classList.add("hidden");
    });
    tabReg.addEventListener("click", () => {
      tabReg.classList.add("active");
      tabLogin.classList.remove("active");
      fReg.classList.remove("hidden");
      fLogin.classList.add("hidden");
    });

    fLogin.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await this.api("/auth/giris", {
          method: "POST",
          json: {
            eposta: document.getElementById("login-email").value.trim(),
            sifre: document.getElementById("login-pass").value,
          },
        });
        this.setSession(res.token, res.sirket);
        modal.classList.remove("open");
        this.toast(`Hoş geldiniz, ${res.sirket.ad}`);
        this.switchView("matches");
      } catch (err) {
        this.toast(err.message, true);
      }
    });

    fReg.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const kws = document.getElementById("reg-keywords").value
          .split(",").map((s) => s.trim()).filter(Boolean);
        const res = await this.api("/auth/kayit", {
          method: "POST",
          json: {
            ad: document.getElementById("reg-name").value.trim(),
            eposta: document.getElementById("reg-email").value.trim(),
            sifre: document.getElementById("reg-pass").value,
            anahtar_kelimeler: kws,
          },
        });
        this.setSession(res.token, res.sirket);
        modal.classList.remove("open");
        this.toast("Şirket hesabınız oluşturuldu! Profilinizden belgelerinizi seçebilirsiniz.");
        this.switchView("profile");
      } catch (err) {
        this.toast(err.message, true);
      }
    });

    document.getElementById("btn-refresh-data").addEventListener("click", async () => {
      if (!this.company) {
        this.toast("Canlı veri güncelleme için önce şirket girişi yapın.", true);
        modal.classList.add("open");
        return;
      }
      try {
        await this.api("/gorevler/calistir?sayfa=5", { method: "POST" });
        this.toast("Arka planda yeni ihaleler çekiliyor ve analiz ediliyor…");
      } catch (err) {
        this.toast(err.message, true);
      }
    });
  }

  /* ---------------- Oturum & Başlatma ---------------- */
  setSession(token, company) {
    this.token = token || "";
    this.company = company || null;
    if (this.token) localStorage.setItem("ihalebot_token", this.token);
    else localStorage.removeItem("ihalebot_token");
    this.renderSidebarAccount();
    this.refreshBadges();
  }

  async bootstrap() {
    lucide.createIcons();
    try {
      const [flt, cat] = await Promise.all([
        this.api("/filtreler"),
        this.api("/belge-katalogu"),
      ]);
      this.filters = flt;
      this.docCatalog = cat.belgeler || {};
    } catch (_) {}

    if (this.token) {
      try {
        this.company = await this.api("/auth/ben");
      } catch (_) {
        this.setSession("", null);
      }
    }
    this.renderSidebarAccount();
    this.refreshBadges();
    this.switchView("overview");
  }

  renderSidebarAccount() {
    const box = document.getElementById("sidebar-account");
    const topBtn = document.getElementById("btn-auth-open");
    if (this.company) {
      topBtn.textContent = this.company.ad.slice(0, 22);
      box.innerHTML = `
        <div class="name">${this.esc(this.company.ad)}</div>
        <div class="meta">${this.esc(this.company.eposta)} · ${(this.company.belgeler || []).length} belge</div>
        <div style="display:flex;gap:0.45rem;">
          <button class="btn btn-soft btn-sm" style="flex:1" id="side-go-profile">Profil</button>
          <button class="btn btn-sm" id="side-logout">Çıkış</button>
        </div>
      `;
      document.getElementById("side-go-profile").addEventListener("click", () => this.switchView("profile"));
      document.getElementById("side-logout").addEventListener("click", async () => {
        try { await this.api("/auth/cikis", { method: "POST" }); } catch (_) {}
        this.setSession("", null);
        this.toast("Çıkış yapıldı.");
        this.switchView("overview");
      });
    } else {
      topBtn.textContent = "Giriş / Kayıt";
      box.innerHTML = `
        <div class="name">Misafir Görünümü</div>
        <div class="meta">Şirket profilinize göre otomatik uygunluk skoru için giriş yapın.</div>
        <button class="btn btn-primary btn-sm" style="width:100%" id="side-login-btn">Şirket Girişi / Kayıt</button>
      `;
      document.getElementById("side-login-btn").addEventListener("click", () => {
        document.getElementById("auth-modal").classList.add("open");
      });
    }
  }

  async refreshBadges() {
    const bm = document.getElementById("badge-matches");
    const bk = document.getElementById("badge-kanban");
    if (!this.company) {
      bm.classList.add("hidden");
      bk.classList.add("hidden");
      return;
    }
    try {
      const [m, k] = await Promise.all([
        this.api("/sirket/uygun-ihaleler?min_uygunluk=70&limit=1"),
        this.api("/sirket/takip"),
      ]);
      bm.textContent = m.toplam || 0;
      bm.classList.remove("hidden");
      bk.textContent = (k.kayitlar || []).length;
      bk.classList.remove("hidden");
    } catch (_) {}
  }

  /* ---------------- Görünüm Yönetimi ---------------- */
  switchView(view) {
    this.view = view;
    this.charts.forEach((c) => c.destroy());
    this.charts = [];

    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === view);
    });

    const meta = {
      overview: ["Genel Bakış", "Kamu ihaleleri, piyasa yoğunluğu ve hızlı erişim özeti"],
      matches: ["Şirketime Uygun İhaleler", "Profiliniz, belgeleriniz ve kapasitenize göre otomatik puanlanmış akış"],
      tenders: ["Tüm İhaleler", "Türkçe akıllı arama, çoklu filtreler ve anlık detay çekmecesi"],
      kanban: ["İhale Takip Panosu", "Teklif hazırlık sürecinizi aşamalar halinde yönetin"],
      spec: ["Şartname Analizi", "PDF, DOCX veya TXT şartnamenizi sürükleyip bırakın — anında uygunluk karnesi alın"],
      compare: ["İhale Kıyaslama", "İki veya üç ihale ilanını yeterlik şartları, zorluk, uygunluk ve gerçek EKAP kırım referansıyla yan yana karşılaştırın"],
      anomalies: ["Risk & Anomali İzleme", "IsolationForest + kural tabanlı olağandışı ihale sinyalleri ve geri bildirim"],
      market: ["EKAP Piyasa İstihbaratı (İhaleGlobal)", "Canlı EKAP tenzilat (kırım) oranları, rekabet endeksi, il/sektör hacmi ve Top-10 kurum/yükleniciler (CC BY 4.0)"],
      price: ["Fiyat & Kırım Prototipi", "EKAP sonuç verileriyle beklenen kırım oranı ve sözleşme bedeli tahmini"],
      profile: ["Şirket Profili & Bildirimler", "Sahip olduğunuz belgeleri, kapasitenizi ve otomatik Telegram/e-posta kurallarınızı yönetin"],
    };
    const [t, s] = meta[view] || meta.overview;
    document.getElementById("view-title").textContent = t;
    document.getElementById("view-subtitle").textContent = s;

    const map = {
      overview: () => this.renderOverview(),
      matches: () => this.renderMatches(),
      tenders: () => this.renderTenders(),
      kanban: () => this.renderKanban(),
      spec: () => this.renderSpec(),
      compare: () => this.renderCompare(),
      anomalies: () => this.renderAnomalies(),
      market: () => this.renderMarket(),
      price: () => this.renderPrice(),
      profile: () => this.renderProfile(),
    };
    (map[view] || map.overview)();
  }

  /* ---------------- 1. GENEL BAKIŞ ---------------- */
  async renderOverview() {
    const root = document.getElementById("view-root");
    root.innerHTML = `<div class="card">Yükleniyor…</div>`;
    try {
      const stats = await this.api("/istatistikler");
      this._lastStats = stats;
      const heroTitle = this.company
        ? `Hoş geldiniz, ${this.esc(this.company.ad)}`
        : "Kamu ihalelerinde insan emeğini otomatize eden karar destek platformu";
      const heroDesc = this.company
        ? "Şirket profiliniz aktif. Belgelerinize ve iş deneyimi kapasitenize göre uygun ihaleleri anında inceleyebilir, tek tıkla takip panonuza alabilirsiniz."
        : "Şirket kaydı oluşturarak sahip olduğunuz belgeleri tanımlayın; sistem her yeni ilanı sizin adınıza tarasın, puanlasın ve Telegram/e-posta ile bildirsin.";

      root.innerHTML = `
        <section class="hero-welcome">
          <div>
            <div class="hero-eyebrow">${this.company ? "● Aktif Şirket Portalı" : "● İhale Bot v2.0 · NLP & ML"}</div>
            <h3>${heroTitle}</h3>
            <p>${heroDesc}</p>
          </div>
          <div style="display:flex;gap:0.6rem;flex-shrink:0;flex-wrap:wrap;">
            <button class="btn btn-primary" id="hero-go-matches">${this.company ? "🎯 Uygun İhalelerim" : "Şirket Kaydı Oluştur"}</button>
            <button class="btn" id="hero-go-spec">📄 Şartname Analiz Et</button>
          </div>
        </section>

        <section class="kpi-grid">
          <div class="kpi-card">
            <div class="label">Toplam İhale <span>📑</span></div>
            <div class="value">${this.fmtNum(stats.toplam)}</div>
            <div class="sub">Veri tabanında analiz edilmiş kayıt</div>
          </div>
          <div class="kpi-card">
            <div class="label">Aktif İhaleler <span>⏳</span></div>
            <div class="value">${this.fmtNum(stats.aktif)}</div>
            <div class="sub">Teklif süresi devam eden ilanlar</div>
          </div>
          <div class="kpi-card">
            <div class="label">Kamu İdaresi <span>🏛️</span></div>
            <div class="value">${this.fmtNum(stats.kurum_sayisi)}</div>
            <div class="sub">81 ilden farklı idareler</div>
          </div>
          <div class="kpi-card">
            <div class="label">Anomali Sinyali <span>⚠️</span></div>
            <div class="value">${this.fmtNum(stats.anomali)}</div>
            <div class="sub">Öncelikli inceleme önerilen ilan</div>
          </div>
        </section>

        <section class="grid-2">
          <div class="card">
            <h4 style="margin-bottom:0.85rem;font-size:0.95rem;">Günlük Yayımlanan İhale Trendi</h4>
            <div class="chart-box"><canvas id="chart-daily"></canvas></div>
          </div>
          <div class="card">
            <h4 style="margin-bottom:0.85rem;font-size:0.95rem;">İhale Türlerine Göre Dağılım</h4>
            <div class="chart-box"><canvas id="chart-types"></canvas></div>
          </div>
        </section>

        <section class="card">
          <h4 style="margin-bottom:0.85rem;font-size:0.95rem;">En Yoğun 10 İl</h4>
          <div class="chart-box"><canvas id="chart-cities"></canvas></div>
        </section>
      `;

      document.getElementById("hero-go-matches").addEventListener("click", () => {
        if (this.company) this.switchView("matches");
        else document.getElementById("auth-modal").classList.add("open");
      });
      document.getElementById("hero-go-spec").addEventListener("click", () => this.switchView("spec"));

      this.renderOverviewCharts(stats);
    } catch (err) {
      root.innerHTML = `<div class="card">Veri yüklenemedi: ${this.esc(err.message)}</div>`;
    }
  }

  renderOverviewCharts(stats) {
    this.charts.forEach((c) => c.destroy());
    this.charts = [];
    const cs = getComputedStyle(document.documentElement);
    const textCol = cs.getPropertyValue("--text-secondary").trim();
    const gridCol = cs.getPropertyValue("--border").trim();
    const accent = cs.getPropertyValue("--accent").trim();
    const warm = cs.getPropertyValue("--warm").trim();
    const palette = [accent, warm, "#3b82a6", "#d49b35", "#8e6c9e", "#52b788"];

    const daily = (stats.gunluk || []).slice(-30);
    const ctxDaily = document.getElementById("chart-daily");
    if (ctxDaily) {
      this.charts.push(new Chart(ctxDaily, {
        type: "line",
        data: {
          labels: daily.map((d) => d.gun.slice(5)),
          datasets: [{
            label: "İlan",
            data: daily.map((d) => d.sayi),
            borderColor: accent,
            backgroundColor: accent + "22",
            fill: true,
            tension: 0.35,
            borderWidth: 2.4,
            pointRadius: 2.5,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: false }, ticks: { color: textCol } },
            y: { grid: { color: gridCol }, ticks: { color: textCol } },
          },
        },
      }));
    }

    const types = (stats.tur || []).slice(0, 6);
    const ctxTypes = document.getElementById("chart-types");
    if (ctxTypes) {
      this.charts.push(new Chart(ctxTypes, {
        type: "doughnut",
        data: {
          labels: types.map((t) => t.ad),
          datasets: [{ data: types.map((t) => t.sayi), backgroundColor: palette, borderWidth: 0 }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "64%",
          plugins: {
            legend: { position: "right", labels: { color: textCol, boxWidth: 12, padding: 14 } },
          },
        },
      }));
    }

    const cities = (stats.il || []).slice(0, 10);
    const ctxCities = document.getElementById("chart-cities");
    if (ctxCities) {
      this.charts.push(new Chart(ctxCities, {
        type: "bar",
        data: {
          labels: cities.map((c) => c.ad),
          datasets: [{
            label: "İhale Sayısı",
            data: cities.map((c) => c.sayi),
            backgroundColor: accent,
            borderRadius: 8,
            maxBarThickness: 36,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: false }, ticks: { color: textCol } },
            y: { grid: { color: gridCol }, ticks: { color: textCol } },
          },
        },
      }));
    }
  }

  /* ---------------- 2. ŞİRKETİME UYGUN İHALELER ---------------- */
  renderScoreRing(score, karar) {
    const r = 24;
    const c = 2 * Math.PI * r;
    const off = c * (1 - Math.max(0, Math.min(100, score)) / 100);
    const col = karar === "Uygun" ? "var(--ok)" : karar === "Koşullu Uygun" ? "var(--warn)" : "var(--err)";
    return `
      <div class="score-ring">
        <svg viewBox="0 0 60 60">
          <circle cx="30" cy="30" r="${r}" fill="none" stroke="var(--border)" stroke-width="5"></circle>
          <circle cx="30" cy="30" r="${r}" fill="none" stroke="${col}" stroke-width="5"
                  stroke-dasharray="${c}" stroke-dashoffset="${off}" stroke-linecap="round"></circle>
        </svg>
        <span class="num">%${score}</span>
      </div>
    `;
  }

  async renderMatches() {
    const root = document.getElementById("view-root");
    if (!this.company) {
      root.innerHTML = `
        <div class="empty-state">
          <h4>Şirket Hesabınızla Giriş Yapın</h4>
          <p>Sahip olduğunuz belgeleri (ISO, TSE, CE vb.), faaliyet alanlarınızı ve iş deneyimi kapasitenizi tanımladığınızda tüm aktif ihaleler sizin için otomatik puanlanır.</p>
          <button class="btn btn-primary" id="empty-open-auth">Şirket Girişi / Kayıt Ol</button>
        </div>
      `;
      document.getElementById("empty-open-auth").addEventListener("click", () => {
        document.getElementById("auth-modal").classList.add("open");
      });
      return;
    }

    root.innerHTML = `
      <div class="toolbar">
        <input class="input" id="m-q" placeholder="Ara (başlık, kurum, konu)..." />
        <select class="select" id="m-karar">
          <option value="">Tüm Kararlar</option>
          <option value="Uygun">✅ Doğrudan Uygun</option>
          <option value="Koşullu Uygun">📋 Koşullu Uygun</option>
          <option value="Uygun Değil">⛔ Uygun Değil</option>
        </select>
        <select class="select" id="m-il">
          <option value="">Tüm İller</option>
          ${(this.filters.il || []).map((i) => `<option value="${this.esc(i)}">${this.esc(i)}</option>`).join("")}
        </select>
        <select class="select" id="m-min">
          <option value="50">Uygunluk ≥ %50</option>
          <option value="70" selected>Uygunluk ≥ %70</option>
          <option value="85">Uygunluk ≥ %85</option>
          <option value="0">Tümü (%0+)</option>
        </select>
        <button class="btn btn-primary" id="m-apply">Filtrele</button>
      </div>
      <div id="matches-container" class="tender-list">Yükleniyor…</div>
    `;

    const load = async () => {
      const qs = new URLSearchParams({
        min_uygunluk: document.getElementById("m-min").value,
        sadece_aktif: "true",
        limit: "60",
      });
      const q = document.getElementById("m-q").value.trim();
      const karar = document.getElementById("m-karar").value;
      const il = document.getElementById("m-il").value;
      if (q) qs.set("q", q);
      if (karar) qs.set("karar", karar);
      if (il) qs.set("il", il);

      const box = document.getElementById("matches-container");
      box.innerHTML = `<div class="card">Uygunluk skorları hesaplanıyor…</div>`;
      try {
        const res = await this.api(`/sirket/uygun-ihaleler?${qs.toString()}`);
        if (!res.kayitlar.length) {
          box.innerHTML = `
            <div class="empty-state">
              <h4>Bu kriterlerde eşleşen aktif ihale bulunamadı</h4>
              <p>Uygunluk eşiğini düşürebilir veya Şirket Profili sekmesinden anahtar kelimelerinizi ve belgelerinizi güncelleyebilirsiniz.</p>
            </div>`;
          return;
        }
        box.innerHTML = res.kayitlar.map((r) => {
          const u = r.uygunluk;
          const kCls = u.karar === "Uygun" ? "pill-ok" : u.karar === "Koşullu Uygun" ? "pill-warn" : "pill-err";
          const eksik = (u.eksik_belgeler || []).slice(0, 2).map((b) => `<span class="pill pill-warn">Eksik: ${this.esc(b)}</span>`).join("");
          return `
            <article class="tender-card" data-id="${this.esc(r.id)}">
              ${this.renderScoreRing(u.uygunluk_skoru, u.karar)}
              <div class="tender-body">
                <div class="tender-title">${this.esc(r.baslik)}</div>
                <div class="tender-meta">
                  <span>🏛 ${this.esc(r.kurum || "-")}</span>
                  <span>📍 ${this.esc(r.il || "-")}</span>
                  <span>📅 ${this.esc(r.ihale_tarihi || "-")}</span>
                </div>
                <div class="tender-tags">
                  <span class="pill ${kCls}">${this.esc(u.karar)}</span>
                  <span class="pill pill-neutral">${this.esc(r.ihale_turu || "-")}</span>
                  ${r.risk_seviye ? `<span class="pill pill-neutral">Zorluk: ${Math.round(r.risk_skoru || 0)}/100</span>` : ""}
                  ${eksik}
                </div>
              </div>
              <div class="tender-actions">
                <button class="btn btn-soft btn-sm js-track" data-id="${this.esc(r.id)}">📌 Takibe Al</button>
                <button class="btn btn-sm js-analyze" data-id="${this.esc(r.id)}">⚡ Analiz Et</button>
                <a class="btn btn-sm" href="${this.esc(r.url)}" target="_blank" onclick="event.stopPropagation()">İlana Git ↗</a>
              </div>
            </article>`;
        }).join("");

        box.querySelectorAll(".tender-card").forEach((el) => {
          el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
        });
        box.querySelectorAll(".js-track").forEach((btn) => {
          btn.addEventListener("click", async (e) => {
            e.stopPropagation();
            await this.quickTrack(btn.dataset.id);
          });
        });
        box.querySelectorAll(".js-analyze").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            this.openSpecForTender(btn.dataset.id);
          });
        });
      } catch (err) {
        box.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
      }
    };

    document.getElementById("m-apply").addEventListener("click", load);
    document.getElementById("m-q").addEventListener("keydown", (e) => { if (e.key === "Enter") load(); });
    load();
  }

  /* ---------------- 3. TÜM İHALELER ---------------- */
  async renderTenders() {
    const root = document.getElementById("view-root");
    this.tendersOffset = 0;
    root.innerHTML = `
      <div class="toolbar">
        <input class="input" id="t-q" placeholder="Başlık, kurum, İKN ara (Türkçe duyarsız)..." />
        <select class="select" id="t-il">
          <option value="">Tüm İller</option>
          ${(this.filters.il || []).map((i) => `<option value="${this.esc(i)}">${this.esc(i)}</option>`).join("")}
        </select>
        <select class="select" id="t-tur">
          <option value="">Tüm Türler</option>
          ${(this.filters.ihale_turu || []).map((t) => `<option value="${this.esc(t)}">${this.esc(t)}</option>`).join("")}
        </select>
        <label style="display:flex;align-items:center;gap:0.35rem;font-size:0.83rem;color:var(--text-secondary);">
          <input type="checkbox" id="t-aktif" checked /> Sadece aktif
        </label>
        <button class="btn btn-primary" id="t-apply">Ara</button>
      </div>
      <div id="tenders-meta" style="font-size:0.82rem;color:var(--muted);margin-bottom:0.75rem;"></div>
      <div id="tenders-list" class="tender-list">Yükleniyor…</div>
      <div style="display:flex;justify-content:center;gap:0.65rem;margin-top:1.2rem;">
        <button class="btn btn-sm" id="t-prev">← Önceki</button>
        <button class="btn btn-sm" id="t-next">Sonraki →</button>
      </div>
    `;

    const load = async () => {
      const qs = new URLSearchParams({
        limit: "25",
        offset: String(this.tendersOffset),
        sadece_aktif: document.getElementById("t-aktif").checked ? "true" : "false",
      });
      const q = document.getElementById("t-q").value.trim();
      const il = document.getElementById("t-il").value;
      const tur = document.getElementById("t-tur").value;
      if (q) qs.set("q", q);
      if (il) qs.set("il", il);
      if (tur) qs.set("tur", tur);

      const list = document.getElementById("tenders-list");
      list.innerHTML = `<div class="card">Aranıyor…</div>`;
      try {
        const res = await this.api(`/ihaleler?${qs.toString()}`);
        document.getElementById("tenders-meta").textContent =
          `Toplam ${this.fmtNum(res.toplam)} ihale · Gösterilen: ${this.tendersOffset + 1}–${Math.min(res.toplam, this.tendersOffset + res.kayitlar.length)}`;
        if (!res.kayitlar.length) {
          list.innerHTML = `<div class="empty-state"><h4>Sonuç bulunamadı</h4><p>Farklı bir arama kelimesi veya filtre deneyin.</p></div>`;
          return;
        }
        list.innerHTML = res.kayitlar.map((r) => {
          const rCls = r.risk_seviye === "Yüksek" ? "pill-err" : r.risk_seviye === "Orta" ? "pill-warn" : "pill-ok";
          return `
            <article class="tender-card" data-id="${this.esc(r.id)}">
              <div class="tender-body">
                <div class="tender-title">${this.esc(r.baslik)}</div>
                <div class="tender-meta">
                  <span>🏛 ${this.esc(r.kurum || "-")}</span>
                  <span>📍 ${this.esc(r.il || "-")}</span>
                  <span>📅 İhale: ${this.esc(r.ihale_tarihi || "-")}</span>
                  <span>İKN: ${this.esc(r.ikn || "-")}</span>
                </div>
                <div class="tender-tags">
                  <span class="pill pill-neutral">${this.esc(r.ihale_turu || "-")}</span>
                  ${r.alt_kategori ? `<span class="pill pill-accent">${this.esc(r.alt_kategori)}</span>` : ""}
                  ${r.risk_seviye ? `<span class="pill ${rCls}">Zorluk: ${Math.round(r.risk_skoru || 0)} (${this.esc(r.risk_seviye)})</span>` : ""}
                  ${r.anomali_mi ? `<span class="pill pill-err">⚠️ Anomali</span>` : ""}
                </div>
              </div>
              <div class="tender-actions">
                <button class="btn btn-soft btn-sm js-t-analyze" data-id="${this.esc(r.id)}">⚡ Analiz Et</button>
                <button class="btn btn-sm">Detay →</button>
              </div>
            </article>`;
        }).join("");
        list.querySelectorAll(".tender-card").forEach((el) => {
          el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
        });
        list.querySelectorAll(".js-t-analyze").forEach((btn) => {
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            this.openSpecForTender(btn.dataset.id);
          });
        });
      } catch (err) {
        list.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
      }
    };

    document.getElementById("t-apply").addEventListener("click", () => { this.tendersOffset = 0; load(); });
    document.getElementById("t-q").addEventListener("keydown", (e) => { if (e.key === "Enter") { this.tendersOffset = 0; load(); } });
    document.getElementById("t-prev").addEventListener("click", () => { if (this.tendersOffset >= 25) { this.tendersOffset -= 25; load(); } });
    document.getElementById("t-next").addEventListener("click", () => { this.tendersOffset += 25; load(); });
    load();
  }

  /* ---------------- 4. KANBAN TAKİP PANOSU ---------------- */
  async renderKanban() {
    const root = document.getElementById("view-root");
    if (!this.company) {
      root.innerHTML = `
        <div class="empty-state">
          <h4>İhale Takip Panosu (CRM)</h4>
          <p>Beğendiğiniz ihaleleri İnceleniyor, Hazırlanıyor ve Teklif Verildi aşamalarında takip etmek için şirket girişi yapın.</p>
          <button class="btn btn-primary" onclick="document.getElementById('auth-modal').classList.add('open')">Giriş Yap</button>
        </div>`;
      return;
    }

    root.innerHTML = `<div class="card">Takip panosu yükleniyor…</div>`;
    try {
      const res = await this.api("/sirket/takip");
      const items = res.kayitlar || [];
      const cols = [
        { key: "inceleniyor", title: "🔍 İnceleniyor", filter: (x) => x.durum === "inceleniyor" },
        { key: "hazirlaniyor", title: "📝 Teklif Hazırlanıyor", filter: (x) => x.durum === "hazirlaniyor" },
        { key: "teklif_verildi", title: "📤 Teklif Verildi", filter: (x) => x.durum === "teklif_verildi" },
        { key: "kazanildi", title: "🏁 Sonuçlananlar", filter: (x) => ["kazanildi", "kaybedildi", "katilinmayacak"].includes(x.durum) },
      ];

      root.innerHTML = `
        <div class="card" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.75rem;margin-bottom:1rem;">
          <div style="font-size:0.85rem;color:var(--text-secondary);">
            Toplam <b>${items.length}</b> takip edilen ihale · Son teklif tarihine 3 gün kala otomatik Telegram hatırlatması gönderilir.
          </div>
          <button class="btn btn-soft btn-sm" id="btn-export-ics" ${items.length ? "" : "disabled"}>📅 Takvime Aktar (.ics)</button>
        </div>
        <div class="kanban-grid">
          ${cols.map((col) => {
            const list = items.filter(col.filter);
            return `
              <div class="kanban-col">
                <div class="kanban-header">
                  <h4>${col.title}</h4>
                  <span class="pill pill-neutral">${list.length}</span>
                </div>
                ${list.length ? list.map((it) => `
                  <div class="kanban-item">
                    <h5 style="cursor:pointer" class="js-open-detail" data-id="${this.esc(it.ihale_id)}">${this.esc(it.baslik)}</h5>
                    <div class="meta">
                      ${this.esc(it.kurum || "-")} · ${this.esc(it.il || "-")}<br/>
                      📅 ${this.esc(it.ihale_tarihi || "-")} ${it.uygunluk_skoru != null ? `· 🎯 %${Math.round(it.uygunluk_skoru)}` : ""}
                    </div>
                    <input class="input js-note" data-id="${this.esc(it.ihale_id)}" value="${this.esc(it.notlar || "")}" placeholder="Ekip notu ekle..." style="padding:0.38rem 0.6rem;font-size:0.78rem;margin-bottom:0.5rem;" />
                    <div style="display:flex;gap:0.4rem;align-items:center;">
                      <select class="select js-status" data-id="${this.esc(it.ihale_id)}" style="padding:0.32rem 0.5rem;font-size:0.76rem;flex:1;">
                        ${[
                          ["inceleniyor", "İnceleniyor"],
                          ["hazirlaniyor", "Hazırlanıyor"],
                          ["teklif_verildi", "Teklif Verildi"],
                          ["kazanildi", "Kazanıldı"],
                          ["kaybedildi", "Kaybedildi"],
                          ["katilinmayacak", "Katılınmayacak"],
                        ].map(([k, l]) => `<option value="${k}" ${it.durum === k ? "selected" : ""}>${l}</option>`).join("")}
                      </select>
                      <button class="btn btn-danger btn-sm js-del-track" data-id="${this.esc(it.ihale_id)}" title="Takipten çıkar">✕</button>
                    </div>
                  </div>
                `).join("") : `<div style="font-size:0.8rem;color:var(--muted);text-align:center;padding:1.5rem 0.5rem;">Henüz kayıt yok</div>`}
              </div>`;
          }).join("")}
        </div>
      `;

      const icsBtn = document.getElementById("btn-export-ics");
      if (icsBtn) {
        icsBtn.addEventListener("click", async () => {
          try {
            const resp = await fetch("/sirket/takip/takvim.ics", { headers: { Authorization: `Bearer ${this.token}` } });
            if (!resp.ok) throw new Error("Takvim dosyası üretilemedi");
            const blob = await resp.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = "ihalebot_takip.ics";
            a.click();
            URL.revokeObjectURL(url);
            this.toast("Takvim dosyası (.ics) indirildi!");
          } catch (err) {
            this.toast(err.message, true);
          }
        });
      }

      root.querySelectorAll(".js-open-detail").forEach((el) => {
        el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
      });
      root.querySelectorAll(".js-status").forEach((sel) => {
        sel.addEventListener("change", async () => {
          const id = sel.dataset.id;
          const noteEl = root.querySelector(`.js-note[data-id="${CSS.escape(id)}"]`);
          await this.api("/sirket/takip", {
            method: "POST",
            json: { ihale_id: id, durum: sel.value, notlar: noteEl ? noteEl.value : "" },
          });
          this.toast("Takip durumu güncellendi.");
          this.renderKanban();
        });
      });
      root.querySelectorAll(".js-note").forEach((inp) => {
        inp.addEventListener("change", async () => {
          const id = inp.dataset.id;
          const selEl = root.querySelector(`.js-status[data-id="${CSS.escape(id)}"]`);
          await this.api("/sirket/takip", {
            method: "POST",
            json: { ihale_id: id, durum: selEl.value, notlar: inp.value },
          });
          this.toast("Not kaydedildi.");
        });
      });
      root.querySelectorAll(".js-del-track").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await this.api(`/sirket/takip/${encodeURIComponent(btn.dataset.id)}`, { method: "DELETE" });
          this.toast("Takipten kaldırıldı.");
          this.refreshBadges();
          this.renderKanban();
        });
      });
    } catch (err) {
      root.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
    }
  }

  /* ---------------- 5. ŞARTNAME ANALİZİ (4 KOLAY YÖNTEM) ---------------- */
  openSpecForTender(ihaleId) {
    this.closeDrawer();
    this.pendingSpecTenderId = ihaleId;
    this.switchView("spec");
  }

  copyText(text, label = "Kopyalandı") {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        () => this.toast(`${label}: ${text}`),
        () => this.toast(`Kopyalanamadı, metin: ${text}`, true)
      );
    } else {
      this.toast(`${label}: ${text}`);
    }
  }

  renderSpecResult(res, out) {
    const uygHtml = res.uygunluk ? this.renderEligibilityBlock(res.uygunluk) : "";
    const ih = res.ihale || null;
    const ihBanner = ih ? `
      <div class="card" style="background:var(--bg-subtle);margin-bottom:1rem;">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.8rem;flex-wrap:wrap;">
          <div>
            <div style="font-weight:700;font-size:0.98rem;margin-bottom:0.25rem;">${this.esc(ih.baslik)}</div>
            <div style="font-size:0.8rem;color:var(--muted);">
              🏛 ${this.esc(ih.kurum || "-")} · 📍 ${this.esc(ih.il || "-")} · 📅 ${this.esc(ih.ihale_tarihi || "-")} · İKN: <b>${this.esc(ih.ikn || "-")}</b>
            </div>
          </div>
          <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
            ${ih.ikn ? `<button class="btn btn-soft btn-sm js-res-copy-ikn" data-ikn="${this.esc(ih.ikn)}">📋 İKN Kopyala</button>` : ""}
            <a class="btn btn-sm" href="/ihaleler/${encodeURIComponent(ih.id)}/metin-indir" download>⬇️ .txt İndir</a>
            <a class="btn btn-sm" href="${this.esc(ih.ekap_arama_url)}" target="_blank">🏛️ EKAP'ta PDF Ara ↗</a>
            <a class="btn btn-sm" href="${this.esc(ih.url)}" target="_blank">ilan.gov.tr ↗</a>
          </div>
        </div>
        ${(ih.dosya_linkleri || []).length ? `
          <div style="margin-top:0.6rem;display:flex;gap:0.4rem;flex-wrap:wrap;align-items:center;font-size:0.79rem;">
            <span style="color:var(--muted);">İlan ekleri:</span>
            ${ih.dosya_linkleri.map((f) => `<a class="pill pill-accent" href="${this.esc(f.url)}" target="_blank">📎 ${this.esc(f.ad)} ↗</a>`).join("")}
          </div>` : ""}
      </div>` : "";

    out.innerHTML = `
      ${ihBanner}
      ${uygHtml}
      <div class="grid-2" style="margin-top:1rem;">
        <div class="card">
          <h4 style="margin-bottom:0.7rem;">Çıkarılan Kritik Gereksinimler</h4>
          <div style="margin-bottom:0.8rem;display:flex;gap:0.4rem;flex-wrap:wrap;">
            ${res.tahmini_kategori ? `<span class="pill pill-accent">Kategori: ${this.esc(res.tahmini_kategori)} (%${Math.round((res.kategori_guven || 0) * 100)})</span>` : ""}
            <span class="pill pill-neutral">${this.fmtNum(res.metin_uzunlugu)} karakter</span>
            ${res.ocr_kullanildi ? `<span class="pill pill-ok">OCR kullanıldı</span>` : ""}
            ${res.metin_yontemi ? `<span class="pill pill-neutral">${this.esc(res.metin_yontemi)}</span>` : ""}
          </div>
          <ul style="padding-left:1.15rem;display:flex;flex-direction:column;gap:0.4rem;font-size:0.88rem;">
            ${(res.ozet || ["Belirgin bir şart bulunamadı."]).map((s) => `<li>${this.esc(s)}</li>`).join("")}
          </ul>
        </div>
        <div class="card">
          <h4 style="margin-bottom:0.7rem;">Benzer Geçmiş İhaleler</h4>
          <div style="display:flex;flex-direction:column;gap:0.65rem;">
            ${(res.benzer_ihaleler || []).map((b) => `
              <div style="padding:0.65rem;border:1px solid var(--border);border-radius:12px;cursor:pointer;" class="js-sim" data-id="${this.esc(b.id)}">
                <div style="font-weight:600;font-size:0.86rem;">${this.esc(b.baslik)}</div>
                <div style="font-size:0.77rem;color:var(--muted);">${this.esc(b.kurum || "-")} (${this.esc(b.il || "-")}) · Benzerlik %${Math.round(b.skor * 100)}</div>
              </div>`).join("") || "<p style='color:var(--muted);font-size:0.85rem;'>Benzer kayıt bulunamadı.</p>"}
          </div>
        </div>
      </div>
    `;
    out.querySelectorAll(".js-sim").forEach((el) => {
      el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
    });
    const cpBtn = out.querySelector(".js-res-copy-ikn");
    if (cpBtn) cpBtn.addEventListener("click", () => this.copyText(cpBtn.dataset.ikn, "İKN kopyalandı"));
  }

  renderSpec() {
    const root = document.getElementById("view-root");
    root.innerHTML = `
      <div class="card" style="background:var(--bg-subtle);margin-bottom:1rem;display:flex;justify-content:space-between;align-items:center;gap:0.9rem;flex-wrap:wrap;">
        <div style="font-size:0.84rem;color:var(--text-secondary);max-width:780px;">
          <b>💡 PDF Bulmakta Zorlanıyor musunuz?</b> <code>ilan.gov.tr</code> sayfasında PDF şartname yer almaz; tam teknik/idari şartnameler <b>EKAP</b>'ta İKN ile indirilir.
          Ancak indirme yapmadan hemen aşağıdan <b>Sistemdeki İhaleden Direkt Analiz</b> ile ilan metnini tek tıkla çözümleyebilir veya EKAP'tan indirdiğiniz PDF'i sürükleyebilirsiniz.
        </div>
        <a class="btn btn-soft btn-sm" href="https://ekap.kik.gov.tr/EKAP/Ortak/IhaleArama/index.html" target="_blank">🏛️ EKAP İhale Arama ↗</a>
      </div>

      <div class="toolbar" style="justify-content:space-between;">
        <div style="display:flex;gap:0.45rem;flex-wrap:wrap;" id="spec-mode-tabs">
          <button class="btn btn-primary btn-sm" data-mode="file">📄 Dosya Yükle (PDF/DOCX)</button>
          <button class="btn btn-sm" data-mode="tender">⚡ Sistemdeki İhaleden Seç</button>
          <button class="btn btn-sm" data-mode="text">📝 Metin Yapıştır / Örnek</button>
          <button class="btn btn-sm" data-mode="url">🔗 PDF Linkinden Çek</button>
        </div>
        <button class="btn btn-soft btn-sm" id="btn-demo-spec">✨ Hazır Örnek Şartname ile Dene</button>
      </div>

      <div class="card" id="spec-panel-file" style="margin-bottom:1.2rem;">
        <div class="dropzone" id="spec-drop">
          <div style="font-size:2rem;">📄</div>
          <h4>Şartname veya İlan Dosyasını Sürükleyip Bırakın</h4>
          <p>PDF, DOCX, HTML veya TXT desteklenir · Taranmış PDF'ler için opsiyonel OCR devrededir</p>
          <input type="file" id="spec-file" accept=".pdf,.docx,.txt,.html" class="hidden" />
          <div style="margin-top:0.9rem;">
            <button class="btn btn-primary btn-sm" type="button" id="spec-pick">Dosya Seç</button>
          </div>
        </div>
      </div>

      <div class="card hidden" id="spec-panel-tender" style="margin-bottom:1.2rem;">
        <h4 style="font-size:0.95rem;margin-bottom:0.65rem;">⚡ Sistemdeki İhalelerden Seçip Direkt Analiz Et (PDF İndirmeden)</h4>
        <div style="display:flex;gap:0.55rem;margin-bottom:0.8rem;flex-wrap:wrap;">
          <input class="input" id="spec-tender-q" placeholder="İhale başlığı, kurum veya İKN yazın (ör. yazılım, çelik, 2026/)..." style="flex:1;min-width:240px;" />
          <button class="btn btn-primary btn-sm" id="spec-tender-search">İhale Ara</button>
        </div>
        <div id="spec-tender-hits" style="display:flex;flex-direction:column;gap:0.45rem;"></div>
      </div>

      <div class="card hidden" id="spec-panel-text" style="margin-bottom:1.2rem;">
        <h4 style="font-size:0.95rem;margin-bottom:0.65rem;">📝 Şartname veya İlan Metnini Yapıştırın</h4>
        <textarea class="textarea" id="spec-raw-text" rows="7" placeholder="EKAP veya ilan metnini buraya yapıştırın..."></textarea>
        <div style="display:flex;gap:0.55rem;margin-top:0.7rem;">
          <button class="btn btn-primary btn-sm" id="spec-analyze-text">Metni Analiz Et</button>
        </div>
      </div>

      <div class="card hidden" id="spec-panel-url" style="margin-bottom:1.2rem;">
        <h4 style="font-size:0.95rem;margin-bottom:0.65rem;">🔗 Kamuya Açık PDF / DOCX Bağlantısından Doğrudan Analiz</h4>
        <div style="display:flex;gap:0.55rem;flex-wrap:wrap;">
          <input class="input" id="spec-url-input" placeholder="https://.../sartname.pdf" style="flex:1;min-width:260px;" />
          <button class="btn btn-primary btn-sm" id="spec-analyze-url">Bağlantıdan Analiz Et</button>
        </div>
        <p style="font-size:0.77rem;color:var(--muted);margin-top:0.45rem;">Kurum web sitelerinde paylaşılan doğrudan PDF/DOCX/TXT linklerini indirip (maks. 15 MB) analiz eder.</p>
      </div>

      <div id="spec-result"></div>
    `;

    const out = document.getElementById("spec-result");
    const switchMode = (mode) => {
      document.querySelectorAll("#spec-mode-tabs button").forEach((b) => {
        b.classList.toggle("btn-primary", b.dataset.mode === mode);
      });
      ["file", "tender", "text", "url"].forEach((m) => {
        document.getElementById(`spec-panel-${m}`).classList.toggle("hidden", m !== mode);
      });
    };
    document.querySelectorAll("#spec-mode-tabs button").forEach((b) => {
      b.addEventListener("click", () => switchMode(b.dataset.mode));
    });

    const analyzeFile = async (file) => {
      if (!file) return;
      out.innerHTML = `<div class="card"><b>${this.esc(file.name)}</b> analiz ediliyor…</div>`;
      const fd = new FormData();
      fd.append("dosya", file);
      try {
        const res = await this.api("/sartname/analiz?ocr=true", { method: "POST", body: fd });
        this.renderSpecResult(res, out);
      } catch (err) {
        out.innerHTML = `<div class="card" style="color:var(--err);">Analiz hatası: ${this.esc(err.message)}</div>`;
      }
    };

    const analyzeTenderById = async (ihaleId) => {
      out.innerHTML = `<div class="card">İhale metni doğrudan analiz ediliyor…</div>`;
      try {
        const res = await this.api(`/sartname/analiz-ihale/${encodeURIComponent(ihaleId)}`, { method: "POST" });
        this.renderSpecResult(res, out);
      } catch (err) {
        out.innerHTML = `<div class="card" style="color:var(--err);">Analiz hatası: ${this.esc(err.message)}</div>`;
      }
    };

    const searchTendersForSpec = async () => {
      const q = document.getElementById("spec-tender-q").value.trim();
      const hits = document.getElementById("spec-tender-hits");
      hits.innerHTML = `<div style="font-size:0.82rem;color:var(--muted);">Aranıyor…</div>`;
      try {
        const qs = new URLSearchParams({ limit: "8", sadece_aktif: "true" });
        if (q) qs.set("q", q);
        const res = await this.api(`/ihaleler?${qs.toString()}`);
        if (!res.kayitlar.length) {
          hits.innerHTML = `<div style="font-size:0.82rem;color:var(--muted);">Eşleşen aktif ihale bulunamadı.</div>`;
          return;
        }
        hits.innerHTML = res.kayitlar.map((r) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:0.7rem;padding:0.6rem 0.8rem;border:1px solid var(--border);border-radius:12px;">
            <div style="min-width:0;">
              <div style="font-weight:600;font-size:0.86rem;">${this.esc(r.baslik)}</div>
              <div style="font-size:0.76rem;color:var(--muted);">${this.esc(r.kurum || "-")} · ${this.esc(r.il || "-")} · İKN: ${this.esc(r.ikn || "-")}</div>
            </div>
            <button class="btn btn-primary btn-sm js-pick-tender" data-id="${this.esc(r.id)}">⚡ Analiz Et</button>
          </div>`).join("");
        hits.querySelectorAll(".js-pick-tender").forEach((btn) => {
          btn.addEventListener("click", () => analyzeTenderById(btn.dataset.id));
        });
      } catch (err) {
        hits.innerHTML = `<div style="color:var(--err);font-size:0.82rem;">${this.esc(err.message)}</div>`;
      }
    };

    const drop = document.getElementById("spec-drop");
    const inp = document.getElementById("spec-file");
    document.getElementById("spec-pick").addEventListener("click", (e) => { e.stopPropagation(); inp.click(); });
    drop.addEventListener("click", () => inp.click());
    inp.addEventListener("change", () => analyzeFile(inp.files[0]));
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("dragover"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("dragover");
      analyzeFile(e.dataTransfer.files[0]);
    });

    document.getElementById("spec-tender-search").addEventListener("click", searchTendersForSpec);
    document.getElementById("spec-tender-q").addEventListener("keydown", (e) => { if (e.key === "Enter") searchTendersForSpec(); });

    document.getElementById("spec-analyze-text").addEventListener("click", async () => {
      const metin = document.getElementById("spec-raw-text").value.trim();
      if (metin.length < 20) { this.toast("Lütfen en az 20 karakterlik metin girin.", true); return; }
      out.innerHTML = `<div class="card">Metin analiz ediliyor…</div>`;
      try {
        const res = await this.api("/sartname/analiz-metin", { method: "POST", json: { metin, baslik: "Yapıştırılan Şartname" } });
        this.renderSpecResult(res, out);
      } catch (err) {
        out.innerHTML = `<div class="card" style="color:var(--err);">Analiz hatası: ${this.esc(err.message)}</div>`;
      }
    });

    document.getElementById("spec-analyze-url").addEventListener("click", async () => {
      const url = document.getElementById("spec-url-input").value.trim();
      if (!url.startsWith("http")) { this.toast("Geçerli bir http/https linki girin.", true); return; }
      out.innerHTML = `<div class="card">Bağlantı indiriliyor ve analiz ediliyor…</div>`;
      try {
        const res = await this.api("/sartname/analiz-url", { method: "POST", json: { url, ocr: true } });
        this.renderSpecResult(res, out);
      } catch (err) {
        out.innerHTML = `<div class="card" style="color:var(--err);">Analiz hatası: ${this.esc(err.message)}</div>`;
      }
    });

    document.getElementById("btn-demo-spec").addEventListener("click", async () => {
      try {
        const demo = await this.api("/sartname/ornek");
        switchMode("text");
        document.getElementById("spec-raw-text").value = demo.metin;
        out.innerHTML = `<div class="card">Örnek şartname analiz ediliyor…</div>`;
        const res = await this.api("/sartname/analiz-metin", { method: "POST", json: { metin: demo.metin, baslik: demo.dosya_adi } });
        this.renderSpecResult(res, out);
      } catch (err) {
        this.toast(err.message, true);
      }
    });

    if (this.pendingSpecTenderId) {
      const tid = this.pendingSpecTenderId;
      this.pendingSpecTenderId = null;
      switchMode("tender");
      analyzeTenderById(tid);
      searchTendersForSpec();
    } else {
      searchTendersForSpec();
    }
  }

  /* ---------------- 6. RİSK & ANOMALİ ---------------- */
  async renderAnomalies() {
    const root = document.getElementById("view-root");
    root.innerHTML = `<div class="card">Anomaliler yükleniyor…</div>`;
    try {
      const items = await this.api("/anomaliler?limit=40");
      root.innerHTML = `
        <div class="tender-list">
          ${items.map((a) => `
            <article class="tender-card" data-id="${this.esc(a.id)}">
              <div class="tender-body">
                <div class="tender-title">${this.esc(a.baslik)}</div>
                <div class="tender-meta">
                  <span>🏛 ${this.esc(a.kurum || "-")}</span>
                  <span>📍 ${this.esc(a.il || "-")}</span>
                  <span>Anomali Skoru: <b>${Number(a.anomali_skoru || 0).toFixed(2)}</b></span>
                </div>
                <div class="tender-tags">
                  ${(a.anomali_nedenleri || []).map((n) => `<span class="pill pill-err">${this.esc(n)}</span>`).join("")}
                </div>
              </div>
              <div class="tender-actions">
                <button class="btn btn-sm btn-danger js-fb" data-id="${this.esc(a.id)}" data-et="gercek_anomali">⚠️ Gerçek Risk</button>
                <button class="btn btn-sm js-fb" data-id="${this.esc(a.id)}" data-et="normal">✅ Normal İlan</button>
              </div>
            </article>`).join("")}
        </div>
      `;
      root.querySelectorAll(".tender-card").forEach((el) => {
        el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
      });
      root.querySelectorAll(".js-fb").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          try {
            await this.api(`/anomaliler/${encodeURIComponent(btn.dataset.id)}/geri-bildirim`, {
              method: "POST",
              json: { etiket: btn.dataset.et, aciklama: "Web paneli geri bildirimi" },
            });
            this.toast("Anomali geri bildiriminiz kaydedildi!");
          } catch (err) {
            this.toast(err.message, true);
          }
        });
      });
    } catch (err) {
      root.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
    }
  }

  /* ---------------- 7. FİYAT & KIRIM ---------------- */
  async renderPrice() {
    const root = document.getElementById("view-root");
    root.innerHTML = `<div class="card">EKAP fiyat prototipi yükleniyor…</div>`;
    try {
      const data = await this.api("/fiyat/analiz");
      const oz = data.ozet;
      root.innerHTML = `
        <section class="kpi-grid">
          <div class="kpi-card"><div class="label">EKAP Sonuç Kaydı</div><div class="value">${this.fmtNum(oz.kayit_sayisi)}</div></div>
          <div class="kpi-card"><div class="label">Ortalama Kırım</div><div class="value">%${Number(oz.ortalama_kirim_orani).toFixed(1)}</div></div>
          <div class="kpi-card"><div class="label">Ort. Teklif Sayısı</div><div class="value">${Number(oz.ortalama_teklif_sayisi).toFixed(1)}</div></div>
          <div class="kpi-card"><div class="label">Toplam Kamu Tasarrufu</div><div class="value" style="font-size:1.35rem;">${this.fmtTL(oz.toplam_tasarruf)}</div></div>
        </section>

        <section class="card">
          <h4 style="margin-bottom:0.9rem;">İnteraktif Kırım Oranı &amp; Sözleşme Bedeli Tahmini</h4>
          <form id="price-form" class="grid-3">
            <div class="field">
              <label>İhale Türü</label>
              <select class="select" id="p-tur">
                ${(oz.tur_bazli || []).map((t) => `<option value="${this.esc(t.ihale_turu)}">${this.esc(t.ihale_turu)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>Alt Kategori</label>
              <select class="select" id="p-kat">
                ${(oz.kategori_bazli || []).map((k) => `<option value="${this.esc(k.alt_kategori)}">${this.esc(k.alt_kategori)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label>İl</label>
              <input class="input" id="p-il" value="ANKARA" />
            </div>
            <div class="field">
              <label>Yaklaşık Maliyet (TL)</label>
              <input class="input" type="number" id="p-ym" value="2500000" min="50000" step="100000" />
            </div>
            <div class="field">
              <label>Beklenen Teklif Sayısı</label>
              <input class="input" type="number" id="p-tek" value="6" min="1" max="50" />
            </div>
            <div class="field" style="justify-content:flex-end;">
              <button class="btn btn-primary" type="submit">Tahmin Hesapla</button>
            </div>
          </form>
          <div id="price-out" style="margin-top:1.1rem;"></div>
        </section>
      `;

      document.getElementById("price-form").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const pred = await this.api("/fiyat/tahmin", {
            method: "POST",
            json: {
              ihale_turu: document.getElementById("p-tur").value,
              alt_kategori: document.getElementById("p-kat").value,
              il: document.getElementById("p-il").value.trim() || "ANKARA",
              yaklasik_maliyet: Number(document.getElementById("p-ym").value),
              teklif_sayisi: Number(document.getElementById("p-tek").value),
            },
          });
          const ref = pred.ekap_il_referans;
          document.getElementById("price-out").innerHTML = `
            <div class="kpi-grid" style="margin-bottom:${ref ? "0.75rem" : "0"};">
              <div class="kpi-card"><div class="label">Tahmini Kırım</div><div class="value">%${pred.tahmini_kirim_orani.toFixed(2)}</div></div>
              <div class="kpi-card"><div class="label">Tahmini Sözleşme</div><div class="value" style="font-size:1.3rem;">${this.fmtTL(pred.tahmini_sozlesme_bedeli)}</div></div>
              <div class="kpi-card"><div class="label">Beklenen Tasarruf</div><div class="value" style="font-size:1.3rem;">${this.fmtTL(pred.tahmini_tasarruf)}</div></div>
              <div class="kpi-card"><div class="label">Aşırı Düşük Riski</div><div class="value" style="font-size:1.1rem;">${pred.asiri_dusuk_risk ? "⚠️ Yüksek" : "✅ Normal"}</div></div>
            </div>
            ${ref ? `<div style="padding:0.7rem 0.9rem;border-radius:12px;background:var(--bg-subtle);font-size:0.83rem;color:var(--text-secondary);">
              📊 <b>Canlı EKAP İl Referansı (${this.esc(ref.il)} · ${ref.yil}):</b> Gerçek ortalama kırım <b>%${Number(ref.tenzilat_ort ?? 0).toFixed(1)}</b> ·
              Tek teklif oranı <b>%${Number(ref.tek_teklif_pct ?? 0).toFixed(1)}</b> (${this.fmtNum(ref.ihale_sayisi)} EKAP ihalesi — ${this.esc(ref.kaynak || "")})
            </div>` : ""}`;
        } catch (err) {
          this.toast(err.message, true);
        }
      });
    } catch (err) {
      root.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
    }
  }

  /* ---------------- 5b. İHALE KIYASLAMA ---------------- */
  async renderCompare() {
    const root = document.getElementById("view-root");
    root.innerHTML = `<div class="card">İhaleler yükleniyor…</div>`;
    try {
      const res = await this.api("/ihaleler?sadece_aktif=true&limit=80");
      const rows = res.kayitlar || [];
      if (rows.length < 2) {
        root.innerHTML = `<div class="card">Kıyaslama için en az 2 aktif ihale gereklidir.</div>`;
        return;
      }
      const opts = rows.map((r) => `<option value="${this.esc(r.id)}">${this.esc((r.baslik || "").slice(0, 72))} (${this.esc(r.il || "-")})</option>`).join("");
      root.innerHTML = `
        <section class="card" style="margin-bottom:1rem;">
          <h4 style="margin-bottom:0.85rem;">⚖️ Yan Yana Kıyaslanacak İhaleleri Seçin</h4>
          <div class="grid-3">
            <div class="field"><label>1. İhale</label><select class="select" id="cmp-1">${opts}</select></div>
            <div class="field"><label>2. İhale</label><select class="select" id="cmp-2">${opts}</select></div>
            <div class="field"><label>3. İhale (opsiyonel)</label><select class="select" id="cmp-3"><option value="">— Seçilmedi —</option>${opts}</select></div>
          </div>
          <div style="margin-top:0.85rem;">
            <button class="btn btn-primary" id="cmp-go">⚖️ Kıyasla</button>
          </div>
        </section>
        <div id="cmp-out"></div>
      `;
      document.getElementById("cmp-2").selectedIndex = Math.min(1, rows.length - 1);

      const runCmp = async () => {
        const ids = [document.getElementById("cmp-1").value, document.getElementById("cmp-2").value, document.getElementById("cmp-3").value].filter(Boolean);
        const uniq = [...new Set(ids)];
        if (uniq.length < 2) {
          this.toast("En az 2 farklı ihale seçin.", true);
          return;
        }
        const out = document.getElementById("cmp-out");
        out.innerHTML = `<div class="card">Kıyaslanıyor…</div>`;
        try {
          const data = await this.api(`/ihaleler/karsilastir?ids=${encodeURIComponent(uniq.join(","))}&piyasa=true`);
          const list = data.ihaleler || [];
          const metrics = [
            ["Kurum / İl", (x) => `${this.esc(x.kurum || "-")} (${this.esc(x.il || "-")})`],
            ["Tür / Kategori", (x) => `${this.esc(x.ihale_turu || "-")} · ${this.esc(x.alt_kategori || "-")}`],
            ["İhale Tarihi", (x) => `${this.esc(x.ihale_tarihi || "-")}${x.kalan_gun != null ? ` (${x.kalan_gun} gün)` : ""}`],
            ["Katılım Zorluğu", (x) => `<b>${x.risk_skoru != null ? `${Math.round(x.risk_skoru)}/100` : "-"}</b> (${this.esc(x.risk_seviye || "-")})`],
            ["Şirket Uygunluğu", (x) => x.uygunluk ? `<b>%${x.uygunluk.uygunluk_skoru}</b> (${this.esc(x.uygunluk.karar)})` : `<span style="color:var(--muted);">Giriş yapın</span>`],
            ["İş Deneyimi %", (x) => x.is_deneyim_orani != null ? `<b>%${x.is_deneyim_orani}</b>` : "Belirtilmemiş"],
            ["İstenen Belgeler", (x) => (x.belgeler || []).length ? this.esc(x.belgeler.slice(0, 5).join(", ")) : "Standart"],
            ["Özel Şartlar", (x) => [x.numune ? "Numune" : "", x.sadece_yerli ? "Sadece Yerli" : "", x.kismi_teklif ? "Kısmi Teklif" : "", x.fiyat_disi_unsur ? "Fiyat Dışı Unsur" : "", x.mali_yeterlik ? "Mali Yeterlik" : ""].filter(Boolean).join(" · ") || "-"],
            ["Anomali Sinyali", (x) => x.anomali_mi ? "⚠️ İşaretli" : "✅ Normal"],
            ["EKAP İl Ort. Kırım", (x) => x.piyasa_referans ? `<b>%${Number(x.piyasa_referans.tenzilat_ort ?? 0).toFixed(1)}</b> (Tek teklif %${Number(x.piyasa_referans.tek_teklif_pct ?? 0).toFixed(1)})` : "-"],
          ];
          out.innerHTML = `
            <div class="card" style="overflow-x:auto;">
              <table class="data-table" style="width:100%;">
                <thead>
                  <tr>
                    <th style="min-width:140px;">Kriter</th>
                    ${list.map((x) => `<th style="min-width:220px;"><a href="#" class="js-cmp-open" data-id="${this.esc(x.id)}">${this.esc((x.baslik || "").slice(0, 68))}</a></th>`).join("")}
                  </tr>
                </thead>
                <tbody>
                  ${metrics.map(([label, fn]) => `<tr><td><b>${label}</b></td>${list.map((x) => `<td>${fn(x)}</td>`).join("")}</tr>`).join("")}
                </tbody>
              </table>
            </div>`;
          out.querySelectorAll(".js-cmp-open").forEach((a) => {
            a.addEventListener("click", (e) => { e.preventDefault(); this.openTenderDrawer(a.dataset.id); });
          });
        } catch (err) {
          out.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
        }
      };
      document.getElementById("cmp-go").addEventListener("click", runCmp);
      runCmp();
    } catch (err) {
      root.innerHTML = `<div class="card">Hata: ${this.esc(err.message)}</div>`;
    }
  }

  /* ---------------- 7b. PİYASA İSTİHBARATI (İHALEGLOBAL EKAP) ---------------- */
  async renderMarket(selectedYear = null) {
    const root = document.getElementById("view-root");
    root.innerHTML = `<div class="card">İhaleGlobal Açık Veri API'den canlı EKAP piyasa verileri çekiliyor…</div>`;
    try {
      const qs = selectedYear ? `?yil=${selectedYear}` : "";
      const data = await this.api(`/piyasa/ozet${qs}`);
      const gen = data.son_genel || {};
      const dt = data.son_dogrudan_temin || {};
      const iller = (data.il_rekabet || []).map((r) => r.deger).filter(Boolean).sort((a, b) => a.localeCompare(b, "tr"));
      const defaultIl = (this.company && (this.company.iller || [])[0]) || (iller.includes("ANKARA") ? "ANKARA" : iller[0] || "ANKARA");

      root.innerHTML = `
        <section class="card" style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.75rem;margin-bottom:1rem;">
          <div>
            <span class="pill pill-ok">Canlı EKAP Verisi · ${this.esc(data.surum || "v1")}</span>
            <span style="font-size:0.82rem;color:var(--muted);margin-left:0.5rem;">${this.esc(data.atif || "")}</span>
          </div>
          <div style="display:flex;align-items:center;gap:0.5rem;">
            <label style="font-size:0.82rem;color:var(--muted);">Yıl:</label>
            <select class="select" id="mk-year" style="width:auto;">
              ${(data.yillar || []).slice().reverse().map((y) => `<option value="${y}" ${y === data.aktif_yil ? "selected" : ""}>${y}</option>`).join("")}
            </select>
          </div>
        </section>

        <section class="kpi-grid">
          <div class="kpi-card"><div class="label">${data.aktif_yil} EKAP İhale Kısmı</div><div class="value">${this.fmtNum(gen.ihale_sayisi)}</div></div>
          <div class="kpi-card"><div class="label">Gerçek Ort. Kırım (Tenzilat)</div><div class="value">%${Number(gen.tenzilat_ort ?? 0).toFixed(1)}</div></div>
          <div class="kpi-card"><div class="label">Tek Teklif Oranı</div><div class="value">%${Number(gen.tek_teklif_pct ?? 0).toFixed(1)}</div></div>
          <div class="kpi-card"><div class="label">${data.aktif_yil} Doğrudan Temin</div><div class="value" style="font-size:1.3rem;">${this.fmtNum(dt.islem_sayisi)} işlem</div></div>
        </section>

        <section class="grid-2" style="margin-bottom:1rem;">
          <div class="card">
            <h4 style="margin-bottom:0.75rem;">Yıllık Gerçek Tenzilat (%) &amp; Tek Teklif (%) Trendi</h4>
            <div style="height:260px;"><canvas id="chart-mk-trend"></canvas></div>
          </div>
          <div class="card">
            <h4 style="margin-bottom:0.75rem;">${data.aktif_yil} Sektör Bazlı Ortalama Tenzilat (%)</h4>
            <div style="height:260px;"><canvas id="chart-mk-sector"></canvas></div>
          </div>
        </section>

        <section class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.75rem;margin-bottom:1rem;">
            <h4>📍 İl Bazlı Gerçek EKAP Piyasa İstihbaratı</h4>
            <div style="display:flex;gap:0.5rem;align-items:center;">
              <select class="select" id="mk-il" style="width:auto;min-width:170px;">
                ${iller.map((il) => `<option value="${this.esc(il)}" ${il === defaultIl ? "selected" : ""}>${this.esc(il)}</option>`).join("")}
              </select>
              <button class="btn btn-primary btn-sm" id="mk-il-go">Getir</button>
            </div>
          </div>
          <div id="mk-il-body" style="color:var(--muted);font-size:0.86rem;">İl seçip verileri inceleyin…</div>
        </section>
      `;

      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      const txtColor = isDark ? "#cbd5e1" : "#475569";
      const gridColor = isDark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.08)";

      const yRows = data.yillik_rekabet || [];
      this.charts.push(new Chart(document.getElementById("chart-mk-trend"), {
        type: "line",
        data: {
          labels: yRows.map((r) => r.yil),
          datasets: [
            { label: "Ort. Tenzilat (%)", data: yRows.map((r) => r.tenzilat_ort), borderColor: "#257de0", backgroundColor: "rgba(37,125,224,0.15)", tension: 0.3, fill: true },
            { label: "Tek Teklif (%)", data: yRows.map((r) => r.tek_teklif_pct), borderColor: "#f47230", backgroundColor: "rgba(244,114,48,0.1)", tension: 0.3, fill: false },
          ],
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          plugins: { legend: { labels: { color: txtColor } } },
          scales: { x: { ticks: { color: txtColor }, grid: { color: gridColor } }, y: { ticks: { color: txtColor }, grid: { color: gridColor } } },
        },
      }));

      const sRows = (data.sektor_rekabet || []).slice(0, 10);
      this.charts.push(new Chart(document.getElementById("chart-mk-sector"), {
        type: "bar",
        data: {
          labels: sRows.map((r) => (r.deger || "").slice(0, 26)),
          datasets: [{ label: "Ort. Tenzilat (%)", data: sRows.map((r) => r.tenzilat_ort), backgroundColor: "#00b894", borderRadius: 6 }],
        },
        options: {
          indexAxis: "y", responsive: true, maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: { x: { ticks: { color: txtColor }, grid: { color: gridColor } }, y: { ticks: { color: txtColor, font: { size: 11 } }, grid: { display: false } } },
        },
      }));

      document.getElementById("mk-year").addEventListener("change", (e) => {
        this.charts.forEach((c) => c.destroy());
        this.charts = [];
        this.renderMarket(Number(e.target.value));
      });

      const loadProvince = async (il) => {
        const box = document.getElementById("mk-il-body");
        box.innerHTML = `<div style="color:var(--muted);">Yükleniyor (${this.esc(il)})…</div>`;
        try {
          const p = await this.api(`/piyasa/il/${encodeURIComponent(il)}?yil=${data.aktif_yil}`);
          const gr = p.guncel_rekabet || {};
          box.innerHTML = `
            <div class="kpi-grid" style="margin-bottom:1rem;">
              <div class="kpi-card"><div class="label">${this.esc(p.il)} İhale Sayısı (${p.aktif_yil || "-"})</div><div class="value">${this.fmtNum(gr.ihale_sayisi)}</div></div>
              <div class="kpi-card"><div class="label">İl Ort. Tenzilat</div><div class="value">%${Number(gr.tenzilat_ort ?? 0).toFixed(1)}</div></div>
              <div class="kpi-card"><div class="label">İl Tek Teklif Oranı</div><div class="value">%${Number(gr.tek_teklif_pct ?? 0).toFixed(1)}</div></div>
              <div class="kpi-card"><div class="label">Yerli Firma Payı</div><div class="value">${p.ortalama_yerlilik_pct !== null ? `%${p.ortalama_yerlilik_pct}` : "-"}</div></div>
            </div>
            <div class="grid-2" style="margin-bottom:0;">
              <div>
                <h5 style="margin-bottom:0.5rem;">🏛 En Büyük Alıcı Kamu Kurumları (Top 10)</h5>
                <div style="display:flex;flex-direction:column;gap:0.4rem;">
                  ${(p.top_kurumlar || []).slice(0, 8).map((k) => `
                    <div style="padding:0.5rem 0.7rem;border:1px solid var(--border);border-radius:10px;font-size:0.8rem;">
                      <b>#${k.sira} ${this.esc(k.kurum)}</b><br/>
                      <span style="color:var(--muted);">${this.fmtNum(k.sozlesme_sayisi)} sözleşme · ${this.fmtTL(k.bedel)}</span>
                    </div>`).join("") || "Veri bulunamadı."}
                </div>
              </div>
              <div>
                <h5 style="margin-bottom:0.5rem;">🏗️ En Büyük Yüklenici Firmalar (Top 10)</h5>
                <div style="display:flex;flex-direction:column;gap:0.4rem;">
                  ${(p.top_firmalar || []).slice(0, 8).map((f) => `
                    <div style="padding:0.5rem 0.7rem;border:1px solid var(--border);border-radius:10px;font-size:0.8rem;">
                      <b>#${f.sira} ${this.esc(f.firma)}</b><br/>
                      <span style="color:var(--muted);">${this.esc(f.firma_il || "-")} · ${this.fmtNum(f.sozlesme_sayisi)} sözleşme · ${this.fmtTL(f.bedel)}</span>
                    </div>`).join("") || "Veri bulunamadı."}
                </div>
              </div>
            </div>
          `;
        } catch (err) {
          box.innerHTML = `<div style="color:var(--err);">İl verisi alınamadı: ${this.esc(err.message)}</div>`;
        }
      };

      document.getElementById("mk-il-go").addEventListener("click", () => loadProvince(document.getElementById("mk-il").value));
      loadProvince(defaultIl);
    } catch (err) {
      root.innerHTML = `<div class="card">İhaleGlobal piyasa verileri alınamadı: ${this.esc(err.message)}</div>`;
    }
  }

  /* ---------------- 8. ŞİRKET PROFİLİ & BİLDİRİMLER ---------------- */
  async renderProfile() {
    const root = document.getElementById("view-root");
    if (!this.company) {
      root.innerHTML = `
        <div class="empty-state">
          <h4>Şirket Profili ve Otomatik Bildirimler</h4>
          <p>Belgelerinizi, faaliyet alanlarınızı ve Telegram/E-posta kurallarınızı yönetmek için şirket hesabınızla giriş yapın.</p>
          <button class="btn btn-primary" onclick="document.getElementById('auth-modal').classList.add('open')">Giriş / Kayıt Ol</button>
        </div>`;
      return;
    }

    const c = this.company;
    const selectedDocs = new Set(c.belgeler || []);
    let rules = [];
    try {
      rules = (await this.api("/sirket/kurallar")).kurallar || [];
    } catch (_) {}

    root.innerHTML = `
      <div class="grid-2">
        <section class="card">
          <h4 style="margin-bottom:0.9rem;">🏢 Şirket Uygunluk Profili</h4>
          <form id="profile-form" style="display:flex;flex-direction:column;gap:0.85rem;">
            <div class="grid-2" style="margin-bottom:0;">
              <div class="field"><label>Şirket Ünvanı</label><input class="input" id="pr-ad" value="${this.esc(c.ad)}" /></div>
              <div class="field"><label>Vergi No</label><input class="input" id="pr-vno" value="${this.esc(c.vergi_no || "")}" /></div>
            </div>
            <div class="field">
              <label>Faaliyet Anahtar Kelimeleri (virgülle ayırın)</label>
              <input class="input" id="pr-kw" value="${this.esc((c.anahtar_kelimeler || []).join(", "))}" placeholder="demir, çelik, yazılım, sunucu" />
            </div>
            <div class="field">
              <label>Hedef İller (virgülle, boş = Türkiye geneli)</label>
              <input class="input" id="pr-iller" value="${this.esc((c.iller || []).join(", "))}" placeholder="ANKARA, İSTANBUL, İZMİR" />
            </div>
            <div class="field">
              <label>Sahip Olunan Belgeler / Sertifikalar (tıklayarak seçin)</label>
              <div class="chip-grid" id="cert-chips">
                ${Object.entries(this.docCatalog).map(([k, v]) => `
                  <span class="cert-chip ${selectedDocs.has(k) ? "selected" : ""}" data-code="${this.esc(k)}">${this.esc(v)}</span>
                `).join("")}
              </div>
            </div>
            <div class="grid-2" style="margin-bottom:0;">
              <div class="field"><label>Azami İş Deneyimi Oranı (%)</label><input class="input" type="number" min="0" max="100" id="pr-ido" value="${c.max_is_deneyim_orani ?? 50}" /></div>
              <div class="field"><label>Azami Risk Eşiği (0–100)</label><input class="input" type="number" min="0" max="100" id="pr-risk" value="${c.max_risk ?? 80}" /></div>
            </div>
            <div class="grid-2" style="margin-bottom:0;">
              <div class="field"><label>Telegram Chat ID</label><input class="input" id="pr-tg" value="${this.esc(c.telegram_chat_id || "")}" placeholder="Bot'tan gelen sayısal ID" /></div>
              <div class="field"><label>Bildirim E-postası</label><input class="input" id="pr-mail" value="${this.esc(c.bildirim_eposta || c.eposta)}" /></div>
            </div>
            <div style="display:flex;gap:1rem;flex-wrap:wrap;font-size:0.84rem;color:var(--text-secondary);">
              <label><input type="checkbox" id="pr-yerli" ${c.yerli_istekli ? "checked" : ""}/> Yerli istekli</label>
              <label><input type="checkbox" id="pr-numune" ${c.numune_verebilir ? "checked" : ""}/> Numune verebilir</label>
              <label><input type="checkbox" id="pr-mali" ${c.mali_yeterlik_var ? "checked" : ""}/> Mali yeterlik var</label>
            </div>
            <button class="btn btn-primary" type="submit">💾 Profili Kaydet</button>
          </form>
        </section>

        <section style="display:flex;flex-direction:column;gap:1rem;">
          <div class="card">
            <h4 style="margin-bottom:0.75rem;">🔔 Bildirim Kanalları &amp; Günlük Özet</h4>
            <div style="display:flex;gap:0.55rem;flex-wrap:wrap;">
              <button class="btn btn-primary btn-sm" id="btn-test-tg">📨 Telegram Test</button>
              <button class="btn btn-sm" id="btn-test-mail">✉️ E-posta Test</button>
              <button class="btn btn-soft btn-sm" id="btn-bot-check">🔍 Bot &amp; Chat ID Bul</button>
              <button class="btn btn-soft btn-sm" id="btn-digest-prev">🗞️ Günlük Özet Önizle</button>
              <button class="btn btn-sm" id="btn-digest-send">📤 Özeti Telegram'a Gönder</button>
            </div>
            <div id="bot-check-out" style="margin-top:0.7rem;font-size:0.82rem;color:var(--text-secondary);"></div>
          </div>

          <div class="card">
            <h4 style="margin-bottom:0.75rem;">Otomatik Bildirim Kurallarım (${rules.length})</h4>
            <div style="display:flex;flex-direction:column;gap:0.55rem;margin-bottom:1rem;">
              ${rules.length ? rules.map((r) => `
                <div style="padding:0.7rem 0.85rem;border:1px solid var(--border);border-radius:13px;display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
                  <div>
                    <div style="font-weight:600;font-size:0.88rem;">${this.esc(r.ad)}</div>
                    <div style="font-size:0.76rem;color:var(--muted);">Uygunluk ≥ %${r.min_uygunluk} · Risk ≤ ${r.max_risk} · ${(r.kanallar || []).join(", ")}</div>
                  </div>
                  <button class="btn btn-danger btn-sm js-del-rule" data-id="${r.id}">Sil</button>
                </div>`).join("") : `<p style="font-size:0.84rem;color:var(--muted);">Henüz şirket kuralı eklemediniz.</p>`}
            </div>

            <form id="rule-form" style="display:flex;flex-direction:column;gap:0.65rem;border-top:1px solid var(--border);padding-top:0.9rem;">
              <div class="field"><label>Yeni Kural Adı</label><input class="input" id="rl-ad" placeholder="Örn: Yüksek Uygunluklu İhaleler" required /></div>
              <div class="field"><label>Anahtar Kelimeler</label><input class="input" id="rl-kw" value="${this.esc((c.anahtar_kelimeler || []).join(", "))}" /></div>
              <div class="grid-2" style="margin-bottom:0;">
                <div class="field"><label>Min. Uygunluk (%)</label><input class="input" type="number" id="rl-uyg" value="65" min="0" max="100" /></div>
                <div class="field"><label>Kanal</label>
                  <select class="select" id="rl-ch">
                    <option value="telegram">Telegram</option>
                    <option value="email">E-posta</option>
                    <option value="both">Telegram + E-posta</option>
                  </select>
                </div>
              </div>
              <button class="btn btn-soft" type="submit">➕ Kural Ekle</button>
            </form>
          </div>
        </section>
      </div>
    `;

    root.querySelectorAll(".cert-chip").forEach((chip) => {
      chip.addEventListener("click", () => chip.classList.toggle("selected"));
    });

    document.getElementById("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const docs = [...root.querySelectorAll(".cert-chip.selected")].map((el) => el.dataset.code);
      try {
        this.company = await this.api("/sirket/profil", {
          method: "PUT",
          json: {
            ad: document.getElementById("pr-ad").value.trim(),
            vergi_no: document.getElementById("pr-vno").value.trim() || null,
            anahtar_kelimeler: document.getElementById("pr-kw").value.split(",").map((s) => s.trim()).filter(Boolean),
            iller: document.getElementById("pr-iller").value.split(",").map((s) => s.trim().toLocaleUpperCase("tr-TR")).filter(Boolean),
            belgeler: docs,
            max_is_deneyim_orani: Number(document.getElementById("pr-ido").value),
            max_risk: Number(document.getElementById("pr-risk").value),
            telegram_chat_id: document.getElementById("pr-tg").value.trim() || null,
            bildirim_eposta: document.getElementById("pr-mail").value.trim(),
            yerli_istekli: document.getElementById("pr-yerli").checked,
            numune_verebilir: document.getElementById("pr-numune").checked,
            mali_yeterlik_var: document.getElementById("pr-mali").checked,
          },
        });
        this.renderSidebarAccount();
        this.refreshBadges();
        this.toast("Şirket profili güncellendi!");
      } catch (err) {
        this.toast(err.message, true);
      }
    });

    document.getElementById("rule-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const ch = document.getElementById("rl-ch").value;
      try {
        await this.api("/sirket/kurallar", {
          method: "POST",
          json: {
            ad: document.getElementById("rl-ad").value.trim(),
            anahtar_kelimeler: document.getElementById("rl-kw").value.split(",").map((s) => s.trim()).filter(Boolean),
            min_uygunluk: Number(document.getElementById("rl-uyg").value),
            kanallar: ch === "both" ? ["telegram", "email"] : [ch],
          },
        });
        this.toast("Bildirim kuralı eklendi.");
        this.renderProfile();
      } catch (err) {
        this.toast(err.message, true);
      }
    });

    root.querySelectorAll(".js-del-rule").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await this.api(`/sirket/kurallar/${btn.dataset.id}`, { method: "DELETE" });
        this.toast("Kural silindi.");
        this.renderProfile();
      });
    });

    document.getElementById("btn-test-tg").addEventListener("click", async () => {
      try {
        const r = await this.api("/bildirimler/test?kanal=telegram", { method: "POST" });
        this.toast(`Telegram testi gönderildi: ${r.baslik}`);
      } catch (err) { this.toast(err.message, true); }
    });
    document.getElementById("btn-test-mail").addEventListener("click", async () => {
      try {
        const r = await this.api("/bildirimler/test?kanal=email", { method: "POST" });
        this.toast(`E-posta gönderildi (${r.alici})`);
      } catch (err) { this.toast(err.message, true); }
    });
    document.getElementById("btn-bot-check").addEventListener("click", async () => {
      try {
        const info = await this.api("/bildirimler/bot-durum");
        const list = (info.sohbetler || []).map((s) => `<code>${s.chat_id}</code> (${this.esc(s.ad)})`).join(", ");
        document.getElementById("bot-check-out").innerHTML =
          `✅ Bot: <b>@${this.esc(info.bot_kullanici_adi)}</b> · Sohbetler: ${list || "Henüz /start atılmamış"}`;
      } catch (err) { this.toast(err.message, true); }
    });
    document.getElementById("btn-digest-prev").addEventListener("click", async () => {
      try {
        const dig = await this.api("/sirket/gunluk-ozet?min_uygunluk=60&limit=6");
        document.getElementById("bot-check-out").innerHTML =
          `<pre style="white-space:pre-wrap;background:var(--bg-subtle);padding:0.75rem;border-radius:10px;font-size:0.78rem;">${this.esc(dig.mesaj)}</pre>`;
      } catch (err) { this.toast(err.message, true); }
    });
    document.getElementById("btn-digest-send").addEventListener("click", async () => {
      try {
        const res = await this.api("/sirket/gunluk-ozet/gonder?kanal=telegram&min_uygunluk=60&limit=6", { method: "POST" });
        this.toast(`Günlük özet gönderildi (${res.gonderilen} mesaj).`);
      } catch (err) { this.toast(err.message, true); }
    });
  }

  /* ---------------- Detay Çekmecesi & Takip ---------------- */
  renderEligibilityBlock(u) {
    const cls = u.karar === "Uygun" ? "pill-ok" : u.karar === "Koşullu Uygun" ? "pill-warn" : "pill-err";
    return `
      <div class="card" style="background:var(--bg-subtle);">
        <div style="display:flex;align-items:center;gap:0.9rem;margin-bottom:0.8rem;">
          ${this.renderScoreRing(u.uygunluk_skoru, u.karar)}
          <div>
            <span class="pill ${cls}">${this.esc(u.karar)} · %${u.uygunluk_skoru}</span>
            <div style="font-size:0.82rem;color:var(--muted);margin-top:0.25rem;">Şirket profilinize göre otomatik değerlendirme</div>
          </div>
        </div>
        ${(u.engeller || []).length ? `<div style="margin-bottom:0.55rem;"><strong style="color:var(--err);font-size:0.82rem;">⛔ Kritik Engeller:</strong><ul style="padding-left:1.1rem;font-size:0.83rem;">${u.engeller.map((x) => `<li>${this.esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(u.eksik_belgeler || []).length ? `<div style="margin-bottom:0.55rem;"><strong style="color:var(--warn);font-size:0.82rem;">📋 Eksik Belgeler:</strong><ul style="padding-left:1.1rem;font-size:0.83rem;">${u.eksik_belgeler.map((x) => `<li>${this.esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(u.karsilananlar || []).length ? `<div><strong style="color:var(--ok);font-size:0.82rem;">✅ Karşılanan Şartlar:</strong><ul style="padding-left:1.1rem;font-size:0.83rem;">${u.karsilananlar.map((x) => `<li>${this.esc(x)}</li>`).join("")}</ul></div>` : ""}
      </div>
    `;
  }

  async openTenderDrawer(id) {
    const drawer = document.getElementById("detail-drawer");
    const bd = document.getElementById("drawer-backdrop");
    const body = document.getElementById("drawer-body");
    bd.classList.add("open");
    drawer.classList.add("open");
    body.innerHTML = `<div style="color:var(--muted);">Yükleniyor…</div>`;
    try {
      const d = await this.api(`/ihaleler/${encodeURIComponent(id)}?piyasa=true`);
      document.getElementById("drawer-tag").textContent = d.ihale_turu || "İhale Detayı";
      const pr = d.piyasa_referans;
      body.innerHTML = `
        <div>
          <h3 style="font-size:1.15rem;line-height:1.35;margin-bottom:0.45rem;">${this.esc(d.baslik)}</h3>
          <div style="font-size:0.84rem;color:var(--muted);">
            🏛 ${this.esc(d.kurum || "-")} · 📍 ${this.esc(d.il || "-")} · 📅 ${this.esc(d.ihale_tarihi || "-")} · İKN: ${this.esc(d.ikn || "-")}
          </div>
          <div style="display:flex;gap:0.55rem;margin-top:0.8rem;flex-wrap:wrap;">
            ${this.company ? `<button class="btn btn-primary btn-sm" id="dr-track">📌 Takibe Al</button>` : ""}
            <button class="btn btn-soft btn-sm" id="dr-analyze">⚡ Analiz Et'e Aktar</button>
            <a class="btn btn-sm" href="/ihaleler/${encodeURIComponent(d.id)}/takvim.ics" download>📅 .ics İndir</a>
            <a class="btn btn-sm" href="${this.esc(d.url)}" target="_blank">ilan.gov.tr'de Aç ↗</a>
          </div>
        </div>
        <div class="card" style="background:var(--bg-subtle);">
          <h4 style="font-size:0.88rem;margin-bottom:0.45rem;">📁 Şartname &amp; PDF Kolaylıkları</h4>
          <p style="font-size:0.79rem;color:var(--muted);margin-bottom:0.65rem;">
            <code>ilan.gov.tr</code>'de PDF şartname bulunmaz; tam teknik/idari şartname PDF'i için İKN'yi kopyalayıp EKAP'tan indirebilir veya indirme yapmadan ilan metnini tek tıkla analiz edebilirsiniz.
          </p>
          <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
            ${d.ikn ? `<button class="btn btn-soft btn-sm" id="dr-copy-ikn">📋 İKN Kopyala (${this.esc(d.ikn)})</button>` : ""}
            <a class="btn btn-sm" href="${this.esc(d.ekap_arama_url || "https://ekap.kik.gov.tr/EKAP/Ortak/IhaleArama/index.html")}" target="_blank">🏛️ EKAP'ta PDF Ara ↗</a>
            <a class="btn btn-sm" href="/ihaleler/${encodeURIComponent(d.id)}/metin-indir" download>⬇️ İlan Metni (.txt)</a>
          </div>
          ${(d.dosya_linkleri || []).length ? `
            <div style="margin-top:0.6rem;display:flex;gap:0.4rem;flex-wrap:wrap;align-items:center;font-size:0.78rem;">
              <span style="color:var(--muted);">İlan ekleri:</span>
              ${d.dosya_linkleri.map((f) => `<a class="pill pill-accent" href="${this.esc(f.url)}" target="_blank">📎 ${this.esc(f.ad)} ↗</a>`).join("")}
            </div>` : ""}
        </div>
        ${d.uygunluk ? this.renderEligibilityBlock(d.uygunluk) : ""}
        ${pr ? `
          <div class="card" style="background:var(--bg-subtle);">
            <h4 style="font-size:0.88rem;margin-bottom:0.45rem;">📊 Gerçek EKAP İl Referansı (${this.esc(pr.il)} · ${pr.yil})</h4>
            <div style="display:flex;gap:1.1rem;flex-wrap:wrap;font-size:0.83rem;">
              <span>Ort. Kırım: <b>%${Number(pr.tenzilat_ort ?? 0).toFixed(1)}</b></span>
              <span>Tek Teklif: <b>%${Number(pr.tek_teklif_pct ?? 0).toFixed(1)}</b></span>
              <span>EKAP İhale: <b>${this.fmtNum(pr.ihale_sayisi)}</b></span>
            </div>
            <div style="font-size:0.72rem;color:var(--muted);margin-top:0.3rem;">${this.esc(pr.kaynak || "")}</div>
          </div>` : ""}
        <div class="card">
          <h4 style="font-size:0.9rem;margin-bottom:0.5rem;">İhale Konusu</h4>
          <p style="font-size:0.85rem;color:var(--text-secondary);">${this.esc(d.konu || "-")}</p>
        </div>
        <div class="card">
          <h4 style="font-size:0.9rem;margin-bottom:0.5rem;">Çıkarılan Gereksinimler</h4>
          <ul style="padding-left:1.1rem;font-size:0.85rem;display:flex;flex-direction:column;gap:0.35rem;">
            ${(d.gereksinim_ozeti || ["Belirgin bir yeterlik şartı bulunamadı."]).map((s) => `<li>${this.esc(s)}</li>`).join("")}
          </ul>
        </div>
        ${(d.benzerler || []).length ? `
          <div class="card">
            <h4 style="font-size:0.9rem;margin-bottom:0.55rem;">Benzer İhaleler</h4>
            <div style="display:flex;flex-direction:column;gap:0.45rem;">
              ${d.benzerler.map((b) => `
                <div style="font-size:0.82rem;padding:0.5rem 0.65rem;border:1px solid var(--border);border-radius:10px;cursor:pointer;" class="js-dr-sim" data-id="${this.esc(b.id)}">
                  <b>${this.esc(b.baslik || b.id)}</b><br/>
                  <span style="color:var(--muted);">${this.esc(b.kurum || "-")} (${this.esc(b.il || "-")}) · %${Math.round(b.skor * 100)}</span>
                </div>`).join("")}
            </div>
          </div>` : ""}
      `;
      const trBtn = document.getElementById("dr-track");
      if (trBtn) trBtn.addEventListener("click", () => this.quickTrack(d.id));
      const anBtn = document.getElementById("dr-analyze");
      if (anBtn) anBtn.addEventListener("click", () => this.openSpecForTender(d.id));
      const iknBtn = document.getElementById("dr-copy-ikn");
      if (iknBtn) iknBtn.addEventListener("click", () => this.copyText(d.ikn, "İKN kopyalandı"));
      body.querySelectorAll(".js-dr-sim").forEach((el) => {
        el.addEventListener("click", () => this.openTenderDrawer(el.dataset.id));
      });
    } catch (err) {
      body.innerHTML = `<div style="color:var(--err);">Detay alınamadı: ${this.esc(err.message)}</div>`;
    }
  }

  closeDrawer() {
    document.getElementById("detail-drawer").classList.remove("open");
    document.getElementById("drawer-backdrop").classList.remove("open");
  }

  async quickTrack(ihaleId) {
    if (!this.company) {
      document.getElementById("auth-modal").classList.add("open");
      return;
    }
    try {
      await this.api("/sirket/takip", {
        method: "POST",
        json: { ihale_id: ihaleId, durum: "inceleniyor", notlar: "" },
      });
      this.toast("İhale takip panonuza eklendi!");
      this.refreshBadges();
    } catch (err) {
      this.toast(err.message, true);
    }
  }
}

window.addEventListener("DOMContentLoaded", () => {
  window.app = new IhaleApp();
});
