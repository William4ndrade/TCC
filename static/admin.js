

const state = {
    activeTab: "overview",
    overview: null,
    logsTimer: null,
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const el = (tag, attrs = {}, children = []) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
        if (k === "className") node.className = v;
        else if (k === "dataset") Object.assign(node.dataset, v);
        else if (k.startsWith("on") && typeof v === "function")
            node.addEventListener(k.slice(2).toLowerCase(), v);
        else if (v !== undefined && v !== null) node.setAttribute(k, v);
    }
    for (const child of [].concat(children)) {
        if (child == null) continue;
        node.appendChild(
            typeof child === "string" ? document.createTextNode(child) : child
        );
    }
    return node;
};

const fmtDate = (iso) => {
    if (!iso) return "—";
    try {
        const d = new Date(iso);
        return d.toLocaleString("pt-BR", {
            year: "numeric",
            month: "2-digit",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
        });
    } catch {
        return iso;
    }
};

const fmtDuration = (ms) => {
    if (ms == null) return "—";
    if (ms < 1000) return `${ms}ms`;
    return `${(ms / 1000).toFixed(2)}s`;
};

const api = async (path, opts = {}) => {
    const res = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...opts,
    });
    if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
            const body = await res.json();
            msg = body.error || msg;
        } catch {}
        throw new Error(msg);
    }
    return res.json();
};

const switchTab = (tab) => {
    state.activeTab = tab;
    $$(".admin-tab").forEach((btn) =>
        btn.classList.toggle("active", btn.dataset.tab === tab)
    );
    $$(".admin-panel").forEach((panel) =>
        panel.classList.toggle("active", panel.id === `panel-${tab}`)
    );

    if (tab === "fichas") loadFichas();
    else if (tab === "orientacoes") loadOrientacoes();
    else if (tab === "logs") loadLogs();
    else if (tab === "overview") loadOverview();
};

const drawer = {
    open(title, metaHtml, bodyNode) {
        $("#drawerTitle").textContent = title;
        $("#drawerMeta").innerHTML = metaHtml || "";
        const body = $("#drawerBody");
        body.innerHTML = "";
        body.appendChild(bodyNode);
        $("#drawer").classList.add("active");
        $("#drawerOverlay").classList.add("active");
    },
    close() {
        $("#drawer").classList.remove("active");
        $("#drawerOverlay").classList.remove("active");
    },
};

const renderOverview = (data) => {
    state.overview = data;

    const subtitle = `${data.counts.fichas} fichas · ${data.counts.orientacoes} orientações · provider ${data.provider.current} / ${data.provider.model}`;
    $("#adminSubtitle").textContent = subtitle;

    const cards = $("#overviewCards");
    cards.innerHTML = "";

    const cardData = [
        {
            label: "Fichas",
            value: data.counts.fichas,
            sub: `${data.counts.fichas_chunks} chunks`,
            accent: true,
        },
        {
            label: "Orientações",
            value: data.counts.orientacoes,
            sub: `${data.counts.orientacoes_chunks} chunks`,
            accent: true,
        },
        {
            label: "Eventos 60min",
            value: data.activity.last_60min?.total ?? 0,
            sub: `avg ${fmtDuration(
                Math.round(data.activity.last_60min?.avg_duration_ms ?? 0)
            )}`,
        },
        {
            label: "Erros 24h",
            value: data.activity.last_24h?.errors ?? 0,
            sub: `em ${data.activity.last_24h?.total ?? 0} eventos`,
            error: (data.activity.last_24h?.errors ?? 0) > 0,
        },
        {
            label: "Latência máx 24h",
            value: fmtDuration(data.activity.last_24h?.max_duration_ms ?? 0),
            sub: "maior evento",
        },
    ];

    for (const c of cardData) {
        const card = el("div", {
            className:
                "admin-card" +
                (c.accent ? " accent" : "") +
                (c.error ? " error-card" : ""),
        });
        card.appendChild(el("div", { className: "card-label" }, c.label));
        card.appendChild(el("div", { className: "card-value" }, String(c.value)));
        if (c.sub) card.appendChild(el("div", { className: "card-sub" }, c.sub));
        cards.appendChild(card);
    }

    const providersList = $("#providersList");
    providersList.innerHTML = "";
    for (const p of data.provider.items) {
        const item = el("div", {
            className:
                "provider-item" + (p.id === data.provider.current ? " current" : ""),
        });
        item.appendChild(el("span", { className: "p-icon" }, p.icon || "•"));
        const col = el("div", {}, [
            el("div", { className: "p-name" }, p.name),
            el("div", { className: "p-model" }, p.default_model || "—"),
        ]);
        item.appendChild(col);
        const dot = el("span", {
            className:
                "p-dot" +
                (p.configured ? " ok" : "") +
                (p.is_local ? " local" : ""),
        });
        dot.title = p.configured
            ? "Configurado"
            : "Sem credenciais";
        item.appendChild(dot);
        providersList.appendChild(item);
    }

    renderBarChart("#fichasSectionsChart", data.chunks_by_section.fichas, {
        labelKey: "section",
        valueKey: "total",
    });
    renderBarChart("#orientSectionsChart", data.chunks_by_section.orientacoes, {
        labelKey: "section",
        valueKey: "total",
    });

    renderBarChart("#eventsHistogramChart", data.activity.histogram_24h || [], {
        labelKey: "event_type",
        valueKey: "total",
        errorKey: "errors",
    });

    renderLogs($("#overviewRecentEvents"), data.activity.recent || []);
};

const renderBarChart = (sel, rows, { labelKey, valueKey, errorKey }) => {
    const container = $(sel);
    if (!container) return;
    container.innerHTML = "";
    if (!rows || rows.length === 0) {
        container.appendChild(el("div", { className: "muted" }, "Sem dados."));
        return;
    }
    const max = Math.max(...rows.map((r) => Number(r[valueKey]) || 0));
    for (const r of rows) {
        const val = Number(r[valueKey]) || 0;
        const pct = max > 0 ? (val / max) * 100 : 0;
        const errs = errorKey ? Number(r[errorKey]) || 0 : 0;
        const row = el("div", { className: "bar-row" });
        row.appendChild(el("div", { className: "bar-label" }, String(r[labelKey] || "—")));
        const track = el("div", { className: "bar-track" });
        const fill = el("div", {
            className: "bar-fill" + (errs > 0 ? " error" : ""),
        });
        fill.style.width = `${pct}%`;
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(
            el(
                "div",
                { className: "bar-value" },
                errs > 0 ? `${val} (${errs} err)` : String(val)
            )
        );
        container.appendChild(row);
    }
};

const loadOverview = async () => {
    try {
        const data = await api("/api/admin/overview");
        renderOverview(data);
    } catch (e) {
        $("#adminSubtitle").textContent = `Erro: ${e.message}`;
    }
};

const loadFichas = async () => {
    try {
        const data = await api("/api/fichas");
        const tbody = $("#fichasTable tbody");
        tbody.innerHTML = "";
        const list = data.fichas || [];
        $("#fichasCount").textContent = `${list.length} fichas`;
        if (list.length === 0) {
            tbody.appendChild(
                el("tr", {}, el("td", { colspan: "5", className: "muted" }, "Nenhuma ficha."))
            );
            return;
        }
        for (const f of list) {
            const tr = el("tr", {
                onclick: () => openFichaDrawer(f.subject),
            });
            tr.appendChild(el("td", {}, f.subject));
            tr.appendChild(el("td", { className: "cell-mono" }, f.filename));
            tr.appendChild(el("td", { className: "cell-right" }, String(f.chunks)));
            tr.appendChild(el("td", { className: "cell-mono" }, fmtDate(f.date)));
            tr.appendChild(
                el(
                    "td",
                    { className: "cell-right" },
                    el("span", { className: "row-chip" }, "inspecionar →")
                )
            );
            tbody.appendChild(tr);
        }
    } catch (e) {
        console.error(e);
    }
};

const openFichaDrawer = async (subject) => {
    try {
        const data = await api(
            `/api/admin/fichas/${encodeURIComponent(subject)}/chunks`
        );
        const meta = `
            <span><strong>Subject:</strong> ${escapeHtml(data.ficha.subject)}</span>
            <span><strong>Arquivo:</strong> ${escapeHtml(data.ficha.filename)}</span>
            <span><strong>Chunks:</strong> ${data.ficha.chunks_count}</span>
            <span><strong>Atualizado:</strong> ${fmtDate(data.ficha.updated_at)}</span>
        `;
        drawer.open(
            `📋 ${data.ficha.subject}`,
            meta,
            renderChunksList(data.chunks)
        );
    } catch (e) {
        alert(`Erro: ${e.message}`);
    }
};

const loadOrientacoes = async () => {
    try {
        const tipo = $("#orientFilterTipo").value;
        const curso = $("#orientFilterCurso").value.trim();
        const qs = new URLSearchParams();
        if (tipo) qs.set("tipo", tipo);
        if (curso) qs.set("curso", curso);
        const data = await api(`/api/orientacoes?${qs.toString()}`);

        const tbody = $("#orientacoesTable tbody");
        tbody.innerHTML = "";
        const list = data.orientacoes || [];
        $("#orientCount").textContent = `${list.length} orientações`;
        if (list.length === 0) {
            tbody.appendChild(
                el("tr", {}, el("td", { colspan: "7", className: "muted" }, "Nenhuma."))
            );
            return;
        }
        for (const o of list) {
            const tr = el("tr", {
                onclick: () => openOrientacaoDrawer(o.id, o.title),
            });
            tr.appendChild(el("td", {}, o.title));
            tr.appendChild(
                el(
                    "td",
                    {},
                    el("span", { className: `row-chip tipo-${o.tipo}` }, o.tipo)
                )
            );
            tr.appendChild(el("td", { className: "cell-mono" }, o.curso || "—"));
            tr.appendChild(el("td", { className: "cell-mono" }, o.filename));
            tr.appendChild(el("td", { className: "cell-right" }, String(o.chunks)));
            tr.appendChild(el("td", { className: "cell-mono" }, fmtDate(o.date)));
            tr.appendChild(
                el(
                    "td",
                    { className: "cell-right" },
                    el("span", { className: "row-chip" }, "inspecionar →")
                )
            );
            tbody.appendChild(tr);
        }
    } catch (e) {
        console.error(e);
    }
};

const openOrientacaoDrawer = async (publicId, title) => {
    try {
        const data = await api(
            `/api/admin/orientacoes/${encodeURIComponent(publicId)}/chunks`
        );
        const meta = `
            <span><strong>ID:</strong> ${escapeHtml(data.orientacao.public_id)}</span>
            <span><strong>Tipo:</strong> ${escapeHtml(data.orientacao.tipo)}</span>
            <span><strong>Curso:</strong> ${escapeHtml(data.orientacao.curso || "—")}</span>
            <span><strong>Arquivo:</strong> ${escapeHtml(data.orientacao.filename)}</span>
            <span><strong>Chunks:</strong> ${data.orientacao.chunks_count}</span>
        `;
        drawer.open(`📜 ${title}`, meta, renderChunksList(data.chunks));
    } catch (e) {
        alert(`Erro: ${e.message}`);
    }
};

const renderChunksList = (chunks) => {
    const wrap = document.createDocumentFragment();
    if (!chunks || chunks.length === 0) {
        wrap.appendChild(
            el("div", { className: "muted" }, "Nenhum chunk encontrado.")
        );
        return wrap;
    }
    for (const c of chunks) {
        const item = el("div", { className: "chunk-item" });
        const head = el("div", { className: "chunk-head" });
        if (c.section_canonical) {
            head.appendChild(
                el("span", { className: "chunk-section" }, c.section_canonical)
            );
        }
        if (c.section_label) {
            head.appendChild(
                el(
                    "span",
                    { className: "chunk-index" },
                    c.section_label
                )
            );
        }
        head.appendChild(
            el(
                "span",
                { className: "chunk-index" },
                `#${c.chunk_index}`
            )
        );
        head.appendChild(
            el(
                "span",
                { className: "chunk-len" },
                `${c.content_length ?? (c.content || "").length} chars`
            )
        );
        item.appendChild(head);

        const body = el(
            "div",
            { className: "chunk-body" },
            c.content || ""
        );
        item.appendChild(body);

        const expand = el(
            "button",
            { className: "chunk-expand" },
            "Expandir ↓"
        );
        expand.addEventListener("click", (ev) => {
            ev.stopPropagation();
            body.classList.toggle("expanded");
            expand.textContent = body.classList.contains("expanded")
                ? "Recolher ↑"
                : "Expandir ↓";
        });
        item.appendChild(expand);

        wrap.appendChild(item);
    }
    return wrap;
};

const updateSearchFilters = () => {
    const source = $("#searchSource").value;
    $("#searchSubject").classList.toggle("hidden", source !== "fichas");
    $("#searchSection").classList.toggle("hidden", source !== "fichas");
    $("#searchCurso").classList.toggle("hidden", source !== "orientacoes");
};

const runSearch = async () => {
    const query = $("#searchQuery").value.trim();
    if (!query) return;
    const source = $("#searchSource").value;
    const n = Number($("#searchN").value) || 5;

    const payload = { query, source, n_results: n };
    if (source === "fichas") {
        const subj = $("#searchSubject").value.trim();
        const sect = $("#searchSection").value.trim();
        if (subj) payload.subject = subj;
        if (sect) payload.section = sect;
    } else if (source === "orientacoes") {
        const curso = $("#searchCurso").value.trim();
        if (curso) payload.curso = curso;
    }

    const results = $("#searchResults");
    results.innerHTML = `<div class="muted">Buscando…</div>`;
    try {
        const data = await api("/api/admin/search", {
            method: "POST",
            body: JSON.stringify(payload),
        });
        renderSearchResults(data);
    } catch (e) {
        results.innerHTML = `<div class="muted" style="color: var(--error)">Erro: ${e.message}</div>`;
    }
};

const renderSearchResults = (data) => {
    const container = $("#searchResults");
    container.innerHTML = "";
    const header = el(
        "div",
        { className: "muted" },
        `${data.results.length} resultado(s) · ${fmtDuration(data.duration_ms)}`
    );
    container.appendChild(header);
    if (!data.results.length) {
        container.appendChild(el("div", { className: "muted" }, "Sem hits."));
        return;
    }
    for (const h of data.results) {
        const hit = el("div", { className: "search-hit" });
        const head = el("div", { className: "search-hit-head" });

        const distance = typeof h.distance === "number" ? h.distance : null;
        if (distance !== null) {
            const klass =
                distance < 0.35 ? "near" : distance > 0.7 ? "far" : "";
            head.appendChild(
                el(
                    "span",
                    { className: `search-hit-dist ${klass}` },
                    distance.toFixed(4)
                )
            );
        }

        const title =
            h.subject || h.title || h.source || "resultado";
        head.appendChild(el("span", { className: "search-hit-title" }, title));

        const metaBits = [];
        if (h.section_canonical) metaBits.push(h.section_canonical);
        if (h.section_label && h.section_label !== h.section_canonical)
            metaBits.push(h.section_label);
        if (h.tipo) metaBits.push(h.tipo);
        if (h.curso) metaBits.push(h.curso);
        if (h.chunk_index != null) metaBits.push(`#${h.chunk_index}`);
        if (metaBits.length)
            head.appendChild(
                el("span", { className: "search-hit-meta" }, metaBits.join(" · "))
            );

        hit.appendChild(head);
        hit.appendChild(
            el(
                "div",
                { className: "search-hit-body" },
                h.content_preview || h.content || ""
            )
        );
        container.appendChild(hit);
    }
};

const loadLogs = async () => {
    try {
        const limit = $("#logsLimit").value || 100;
        const eventType = $("#logsEventType").value;
        const status = $("#logsStatus").value;
        const since = $("#logsSince").value;

        const qs = new URLSearchParams({ limit });
        if (eventType) qs.set("event_type", eventType);
        if (status) qs.set("status", status);
        if (since) qs.set("since_minutes", since);

        const data = await api(`/api/admin/activity?${qs.toString()}`);
        renderLogs($("#logsList"), data.events);
    } catch (e) {
        $("#logsList").innerHTML = `<div class="log-empty" style="color: var(--error)">Erro: ${e.message}</div>`;
    }
};

const renderLogs = (container, events) => {
    container.innerHTML = "";
    if (!events || events.length === 0) {
        container.appendChild(
            el("div", { className: "log-empty" }, "Nenhum evento.")
        );
        return;
    }
    for (const ev of events) {
        const item = el("div", { className: "log-item" });
        item.appendChild(el("div", { className: "log-ts" }, fmtDate(ev.ts)));
        item.appendChild(el("div", { className: "log-type" }, ev.event_type));
        item.appendChild(
            el("div", { className: `log-status ${ev.status || "ok"}` }, ev.status || "ok")
        );
        item.appendChild(
            el("div", { className: "log-duration" }, fmtDuration(ev.duration_ms))
        );
        const payloadStr = ev.payload
            ? JSON.stringify(ev.payload)
            : "";
        item.appendChild(
            el("div", { className: "log-payload" }, payloadStr)
        );
        item.addEventListener("click", () => openLogDrawer(ev));
        container.appendChild(item);
    }
};

const openLogDrawer = (ev) => {
    const meta = `
        <span><strong>ID:</strong> ${ev.id}</span>
        <span><strong>Timestamp:</strong> ${fmtDate(ev.ts)}</span>
        <span><strong>Tipo:</strong> ${escapeHtml(ev.event_type)}</span>
        <span><strong>Status:</strong> ${escapeHtml(ev.status || "—")}</span>
        <span><strong>Duração:</strong> ${fmtDuration(ev.duration_ms)}</span>
        <span><strong>Actor:</strong> ${escapeHtml(ev.actor || "—")}</span>
    `;
    const pre = el(
        "pre",
        {
            style:
                "font-family: var(--font-mono); font-size: 12px; color: var(--text-secondary); white-space: pre-wrap; word-break: break-word; background: var(--surface); padding: 14px; border-radius: var(--radius-md); border: 1px solid var(--border);",
        },
        JSON.stringify(ev.payload || {}, null, 2)
    );
    drawer.open(`📜 ${ev.event_type}`, meta, pre);
};

const toggleAutoRefresh = () => {
    const enabled = $("#logsAutoRefresh").checked;
    if (state.logsTimer) {
        clearInterval(state.logsTimer);
        state.logsTimer = null;
    }
    if (enabled) {
        state.logsTimer = setInterval(() => {
            if (state.activeTab === "logs") loadLogs();
        }, 5000);
    }
};

const escapeHtml = (str) => {
    if (str == null) return "";
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
};

document.addEventListener("DOMContentLoaded", () => {

    $$(".admin-tab").forEach((btn) =>
        btn.addEventListener("click", () => switchTab(btn.dataset.tab))
    );

    $("#drawerClose").addEventListener("click", () => drawer.close());
    $("#drawerOverlay").addEventListener("click", () => drawer.close());
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") drawer.close();
    });

    $("#refreshBtn").addEventListener("click", () => {
        if (state.activeTab === "overview") loadOverview();
        else if (state.activeTab === "fichas") loadFichas();
        else if (state.activeTab === "orientacoes") loadOrientacoes();
        else if (state.activeTab === "logs") loadLogs();
    });

    $("#orientFilterTipo").addEventListener("change", loadOrientacoes);
    $("#orientFilterCurso").addEventListener("input", () => {
        clearTimeout(state._orientTimer);
        state._orientTimer = setTimeout(loadOrientacoes, 300);
    });

    $("#searchSource").addEventListener("change", updateSearchFilters);
    $("#searchRunBtn").addEventListener("click", runSearch);
    $("#searchQuery").addEventListener("keydown", (e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) runSearch();
    });
    updateSearchFilters();

    $("#logsRefreshBtn").addEventListener("click", loadLogs);
    $("#logsEventType").addEventListener("change", loadLogs);
    $("#logsStatus").addEventListener("change", loadLogs);
    $("#logsSince").addEventListener("change", loadLogs);
    $("#logsLimit").addEventListener("change", loadLogs);
    $("#logsAutoRefresh").addEventListener("change", toggleAutoRefresh);

    loadOverview();
});
