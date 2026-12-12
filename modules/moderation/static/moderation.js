(function () {
    "use strict";

    const STORAGE_KEY = "leatal_mod06_debug_admin_id";

    function esc(value) {
        if (value === null || value === undefined) return "";
        return String(value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function pick(obj, keys, fallback = "") {
        if (!obj || typeof obj !== "object") return fallback;
        for (const k of keys) {
            if (obj[k] !== undefined && obj[k] !== null && obj[k] !== "") {
                return obj[k];
            }
        }
        return fallback;
    }

    function fmtTime(raw) {
        if (!raw) return "—";
        const d = new Date(raw);
        if (Number.isNaN(d.getTime())) return String(raw);
        return d.toLocaleString("vi-VN");
    }

    function fmtNum(val) {
        if (val === null || val === undefined || val === "") return "0";
        return String(val);
    }

    function severityBadge(sev) {
        const s = String(sev || "—");
        const map = {
            "Khẩn cấp": "bg-danger",
            "Nặng": "bg-warning text-dark",
            "Nhẹ": "bg-info text-dark",
        };
        return `<span class="badge ${map[s] || "bg-secondary"}">${esc(s)}</span>`;
    }

    function statusBadge(status) {
        const s = String(status || "—");
        const map = {
            "Tiếp nhận": "bg-secondary",
            "Chờ xử lý": "bg-secondary",
            "Đang xem xét": "bg-warning text-dark",
            "Đã xử lý": "bg-success",
            "Đã giải quyết": "bg-success",
            "Bác bỏ": "bg-dark",
            "Giữ nguyên": "bg-secondary",
            "Giảm nhẹ": "bg-info text-dark",
            "Gỡ phạt": "bg-success",
            "Đề xuất khóa vĩnh viễn": "bg-danger",
            "Khóa vĩnh viễn": "bg-dark",
            "Tạm khóa": "bg-warning text-dark",
            "Hạn chế ghép": "bg-primary",
            "Cảnh cáo": "bg-info text-dark",
            "Nhắc nhở": "bg-light text-dark border",
            "Mở khóa": "bg-success",
            "Gỡ hạn chế": "bg-success",
            "Gỡ chế tài": "bg-success",
            "Bác báo cáo": "bg-secondary",
        };
        return `<span class="badge ${map[s] || "bg-secondary"}">${esc(s)}</span>`;
    }

    function showAlert(message, type = "info") {
        const box = document.getElementById("globalAlertBox");
        if (!box) return;
        const cls = {
            success: "alert-success",
            danger: "alert-danger",
            warning: "alert-warning",
            info: "alert-info",
        }[type] || "alert-info";
        box.innerHTML = `
            <div class="alert ${cls} alert-dismissible fade show shadow-sm" role="alert">
                ${message}
                <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Đóng"></button>
            </div>
        `;
        window.scrollTo({ top: 0, behavior: "smooth" });
    }

    function getDebugAdminId() {
        const saved = localStorage.getItem(STORAGE_KEY);
        return saved && /^\d+$/.test(saved) ? saved : "1";
    }

    async function apiFetch(url, options = {}) {
        const headers = Object.assign({ "Accept": "application/json" }, options.headers || {});
        if (options.body && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }
        if (window.LEATAL_MOD && !window.LEATAL_MOD.sessionAdminId && window.LEATAL_MOD.isDebug) {
            headers["X-Admin-Id"] = getDebugAdminId();
        }
        const resp = await fetch(url, Object.assign({}, options, { headers }));
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
            throw new Error(data.error || data.message || `Lỗi máy chủ (HTTP ${resp.status})`);
        }
        return data;
    }

    function initDebugBar(onReload) {
        const input = document.getElementById("debugAdminIdInput");
        const btn = document.getElementById("applyDebugAdminBtn");
        if (!input || !btn) return;
        input.value = getDebugAdminId();
        btn.addEventListener("click", () => {
            const val = input.value.trim();
            if (!/^\d+$/.test(val)) {
                showAlert("Mã quản trị viên debug phải là số nguyên dương.", "warning");
                return;
            }
            localStorage.setItem(STORAGE_KEY, val);
            showAlert(`Đang giả lập quản trị viên <strong>#${esc(val)}</strong> qua header <code>X-Admin-Id</code>.`, "info");
            if (typeof onReload === "function") onReload();
        });
    }

    function normalizeDateTime(val) {
        if (!val) return null;
        return val.length === 16 ? `${val}:00` : val;
    }

    function renderKeyValueList(obj) {
        if (!obj || typeof obj !== "object") return `<div class="text-muted small">Không có dữ liệu.</div>`;
        const entries = Object.entries(obj);
        if (!entries.length) return `<div class="text-muted small">Không có dữ liệu.</div>`;
        return `
            <div class="table-responsive">
                <table class="table table-sm mb-0">
                    <tbody>
                        ${entries.map(([k, v]) => `
                            <tr>
                                <td class="text-muted small">${esc(k)}</td>
                                <td class="fw-semibold text-end">${esc(typeof v === "object" && v !== null ? JSON.stringify(v) : v)}</td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        `;
    }

    // ==================== 1. DASHBOARD & STATS (/moderation/) ====================
    async function initDashboard() {
        const scanBtn = document.getElementById("btnRunAutoScan");
        const statsForm = document.getElementById("statsFilterForm");
        const flaggedBody = document.getElementById("flaggedAccountsBody");
        const restrictionsBody = document.getElementById("activeRestrictionsBody");
        const repeatBody = document.getElementById("repeatOffendersBody");
        const statsBreakdownBox = document.getElementById("statsBreakdownBox");

        async function loadMonitor() {
            flaggedBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Đang tải dữ liệu giám sát...</td></tr>`;
            restrictionsBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Đang tải...</td></tr>`;
            try {
                const [dash, rest] = await Promise.all([
                    apiFetch("/moderation/api/monitor/dashboard"),
                    apiFetch("/moderation/api/monitor/restrictions?limit=20"),
                ]);
                const summary = dash.summary || {};
                document.getElementById("kpiPendingReports").textContent = fmtNum(
                    pick(summary, ["pending_reports", "bao_cao_cho_xu_ly", "tong_cho_xu_ly", "open_reports"], 0)
                );
                document.getElementById("kpiSlaOverdue").textContent = fmtNum(
                    pick(summary, ["sla_overdue_24h", "qua_han_24h", "overdue_24h", "breached_sla"], 0)
                );
                document.getElementById("kpiActiveRestrict").textContent = fmtNum(
                    pick(rest, ["total_count"], (rest.items || []).length)
                );

                const flagged = dash.flagged_accounts || [];
                if (!flagged.length) {
                    flaggedBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Không có tài khoản nguy cơ nào vượt ngưỡng cảnh báo.</td></tr>`;
                } else {
                    flaggedBody.innerHTML = flagged.map(acc => {
                        const uid = pick(acc, ["ma_nguoi_bi_bao_cao", "ma_nguoi_dung", "user_id"]);
                        return `
                            <tr>
                                <td class="fw-semibold">#${esc(uid)} ${esc(pick(acc, ["ten_hien_thi", "email"], ""))}</td>
                                <td>${esc(pick(acc, ["so_nguoi_bao_cao_doc_lap", "unique_reporters"], 0))}</td>
                                <td>${esc(pick(acc, ["so_nguoi_bao_cao_khan_cap", "urgent_reporters"], 0))}</td>
                                <td>${esc(pick(acc, ["tong_bao_cao", "total_reports"], 0))}</td>
                                <td class="text-end">
                                    <button class="btn btn-sm btn-outline-warning btn-eval-user" data-uid="${esc(uid)}">Đánh giá & Hạn chế</button>
                                </td>
                            </tr>
                        `;
                    }).join("");

                    flaggedBody.querySelectorAll(".btn-eval-user").forEach(btn => {
                        btn.addEventListener("click", async () => {
                            try {
                                const res = await apiFetch(`/moderation/api/monitor/users/${btn.dataset.uid}/evaluate`, {
                                    method: "POST",
                                    body: JSON.stringify({}),
                                });
                                const msg = res.applied
                                    ? `Đã tự động áp dụng <strong>Hạn chế ghép</strong> cho tài khoản #${esc(btn.dataset.uid)}.`
                                    : `Tài khoản #${esc(btn.dataset.uid)} chưa vượt ngưỡng hoặc đã bị hạn chế (${esc(res.reason || "OK")}).`;
                                showAlert(msg, res.applied ? "warning" : "info");
                                loadMonitor();
                            } catch (err) {
                                showAlert(esc(err.message), "danger");
                            }
                        });
                    });
                }

                const rItems = rest.items || [];
                if (!rItems.length) {
                    restrictionsBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Hiện không có tài khoản nào đang bị Hạn chế ghép.</td></tr>`;
                } else {
                    restrictionsBody.innerHTML = rItems.map(r => `
                        <tr>
                            <td class="fw-semibold">#${esc(pick(r, ["ma_tai_khoan_bi_xu_ly", "ma_nguoi_dung"]))}</td>
                            <td>${esc(pick(r, ["ten_hien_thi", "email"], "—"))}</td>
                            <td class="small text-muted">${esc(fmtTime(r.ngay_het_han))}</td>
                            <td class="small">${esc(pick(r, ["ly_do"], "—"))}</td>
                        </tr>
                    `).join("");
                }
            } catch (err) {
                flaggedBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function loadStatistics() {
            const params = new URLSearchParams();
            const df = document.getElementById("statsDateFrom").value;
            const dt = document.getElementById("statsDateTo").value;
            if (df) params.set("date_from", df);
            if (dt) params.set("date_to", dt);
            const qs = params.toString() ? `?${params.toString()}` : "";

            try {
                const [stats, repeat] = await Promise.all([
                    apiFetch(`/moderation/api/statistics${qs}`),
                    apiFetch(`/moderation/api/statistics/repeat-offenders${qs}`),
                ]);

                const autoRate = pick(stats.automation, ["auto_rate_pct", "ty_le_tu_dong_pct", "automation_rate"], 0);
                const recRate = pick(stats.recidivism, ["recidivism_rate_pct", "ty_le_tai_pham_pct", "repeat_offender_count"], 0);
                const appTotal = pick(stats.appeals, ["total", "tong_khieu_nai"], 0);
                document.getElementById("kpiAutoRate").textContent = `${autoRate}%`;
                document.getElementById("kpiRecidivism").textContent = fmtNum(recRate);
                document.getElementById("kpiAppealsTotal").textContent = fmtNum(appTotal);

                const sevRows = Array.isArray(stats.reports_by_severity) ? stats.reports_by_severity : [];
                const actRows = Array.isArray(stats.actions_breakdown) ? stats.actions_breakdown : [];
                statsBreakdownBox.innerHTML = `
                    <div class="row g-3">
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Báo cáo tổng quan</h6>
                            ${renderKeyValueList(stats.reports)}
                        </div>
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Tự động hóa & Khiếu nại</h6>
                            ${renderKeyValueList(Object.assign({}, stats.automation || {}, stats.appeals || {}))}
                        </div>
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Phân bổ biện pháp xử lý</h6>
                            ${actRows.length ? `<ul class="list-group list-group-flush small">${actRows.map(a => `
                                <li class="list-group-item d-flex justify-content-between px-0">
                                    <span>${statusBadge(pick(a, ["bien_phap", "measure"]))}</span>
                                    <strong>${esc(pick(a, ["so_luong", "count", "total"], 0))}</strong>
                                </li>
                            `).join("")}</ul>` : `<div class="text-muted small">Chưa có dữ liệu biện pháp.</div>`}
                        </div>
                        ${sevRows.length ? `
                        <div class="col-12 border-top pt-2">
                            <span class="small fw-bold text-muted me-2">Theo mức độ:</span>
                            ${sevRows.map(s => `<span class="me-3 small">${severityBadge(pick(s, ["muc_do", "severity"]))} <strong>${esc(pick(s, ["so_luong", "count", "total"], 0))}</strong></span>`).join("")}
                        </div>` : ""}
                    </div>
                `;

                const repItems = repeat.items || [];
                if (!repItems.length) {
                    repeatBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Chưa ghi nhận tài khoản tái phạm trong khoảng thời gian lọc.</td></tr>`;
                } else {
                    repeatBody.innerHTML = repItems.map(u => `
                        <tr>
                            <td class="fw-semibold">#${esc(pick(u, ["ma_tai_khoan_bi_xu_ly", "ma_nguoi_dung"]))}</td>
                            <td>${esc(pick(u, ["ten_hien_thi", "email"], "—"))}</td>
                            <td><span class="badge bg-danger">${esc(pick(u, ["so_lan_vi_pham", "so_lan_che_tai", "violation_count"], 0))} lần</span></td>
                            <td class="small text-muted">${esc(fmtTime(pick(u, ["lan_xu_ly_gan_nhat", "last_sanction_at"])))}</td>
                        </tr>
                    `).join("");
                }
            } catch (err) {
                statsBreakdownBox.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        scanBtn.addEventListener("click", async () => {
            try {
                const res = await apiFetch("/moderation/api/monitor/scan", {
                    method: "POST",
                    body: JSON.stringify({}),
                });
                showAlert(`Đã quét giám sát xong: tự động áp dụng <strong>Hạn chế ghép</strong> cho <strong>${esc(res.total_applied || 0)}</strong> tài khoản.`, "success");
                loadMonitor();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        statsForm.addEventListener("submit", (e) => {
            e.preventDefault();
            loadStatistics();
        });

        await Promise.all([loadMonitor(), loadStatistics()]);
        window._mod06Reload = () => Promise.all([loadMonitor(), loadStatistics()]);
    }

    // ==================== 2. REPORT QUEUE (/moderation/reports) ====================
    async function initReports() {
        const tbody = document.getElementById("modReportsBody");
        const filterStatus = document.getElementById("filterReportStatus");
        const filterSeverity = document.getElementById("filterReportSeverity");
        const filterUnassigned = document.getElementById("filterUnassignedOnly");
        const reloadBtn = document.getElementById("btnReloadReports");
        const resolveForm = document.getElementById("resolveReportForm");

        let activeReportId = null;

        async function loadQueue() {
            tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Đang tải hàng chờ báo cáo...</td></tr>`;
            try {
                const params = new URLSearchParams();
                if (filterStatus.value) params.set("status", filterStatus.value);
                if (filterSeverity.value) params.set("severity", filterSeverity.value);
                if (filterUnassigned.checked) params.set("unassigned_only", "1");
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/moderation/api/reports${qs}`);
                const rows = data.reports || [];
                document.getElementById("reportQueueTotal").textContent = String(pick(data, ["total"], rows.length));
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Không có báo cáo nào phù hợp bộ lọc.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(r => {
                    const overdue = Boolean(r.qua_han_24h || r.sla_overdue);
                    const canClaim = r.trang_thai === "Tiếp nhận";
                    return `
                        <tr class="${overdue ? "sla-overdue" : ""}">
                            <td class="fw-semibold">#${esc(r.ma_bao_cao)} ${overdue ? `<span class="badge bg-danger ms-1">Quá 24h</span>` : ""}</td>
                            <td>${severityBadge(pick(r, ["muc_do", "muc_do_uu_tien"]))}</td>
                            <td>
                                <div>${esc(pick(r, ["ten_ly_do", "ma_ly_do"]))}</div>
                                <div class="small text-muted">Bị báo cáo: #${esc(r.ma_nguoi_bi_bao_cao)} ${esc(pick(r, ["ten_nguoi_bi_bao_cao"], ""))}</div>
                            </td>
                            <td>${statusBadge(r.trang_thai)}</td>
                            <td class="small">${r.ma_quan_tri_vien_nhan ? `Admin #${esc(r.ma_quan_tri_vien_nhan)}` : `<span class="text-muted">Chưa nhận</span>`}</td>
                            <td class="small text-muted">${esc(fmtTime(r.ngay_gui))}</td>
                            <td class="text-end">
                                <div class="btn-group btn-group-sm">
                                    ${canClaim ? `<button class="btn btn-outline-warning btn-claim-report" data-id="${esc(r.ma_bao_cao)}">Nhận xử lý</button>` : ""}
                                    <button class="btn btn-primary btn-inspect-report" data-id="${esc(r.ma_bao_cao)}">Hồ sơ & Xử lý</button>
                                </div>
                            </td>
                        </tr>
                    `;
                }).join("");

                tbody.querySelectorAll(".btn-claim-report").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            await apiFetch(`/moderation/api/reports/${btn.dataset.id}/claim`, { method: "POST" });
                            showAlert(`Đã nhận xử lý báo cáo <strong>#${esc(btn.dataset.id)}</strong> (chuyển sang Đang xem xét).`, "success");
                            loadQueue();
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });

                tbody.querySelectorAll(".btn-inspect-report").forEach(btn => {
                    btn.addEventListener("click", () => openReportInspector(btn.dataset.id));
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="7" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openReportInspector(reportId) {
            activeReportId = reportId;
            const detailBox = document.getElementById("reportInspectorBody");
            detailBox.innerHTML = `<div class="text-center py-4 text-muted">Đang tải hồ sơ báo cáo #${esc(reportId)}...</div>`;
            bootstrap.Modal.getOrCreateInstance(document.getElementById("reportInspectorModal")).show();
            try {
                const data = await apiFetch(`/moderation/api/reports/${reportId}`);
                const r = data.report || {};
                const evs = data.evidences || [];
                const hist = data.sanction_history || [];
                const rel = data.reporter_reliability || {};

                const relPct = rel.ty_le_chinh_xac_pct !== null && rel.ty_le_chinh_xac_pct !== undefined
                    ? `${rel.ty_le_chinh_xac_pct}%`
                    : "Chưa đủ dữ liệu";

                detailBox.innerHTML = `
                    <div class="row g-3 mb-3">
                        <div class="col-md-6">
                            <strong>Mã báo cáo:</strong> #${esc(r.ma_bao_cao)} &nbsp; ${statusBadge(r.trang_thai)} ${severityBadge(r.muc_do)}
                        </div>
                        <div class="col-md-6 text-md-end small text-muted">Gửi lúc: ${esc(fmtTime(r.ngay_gui))}</div>
                        <div class="col-md-6"><strong>Người báo cáo:</strong> #${esc(r.ma_nguoi_bao_cao)} ${esc(pick(r, ["ten_nguoi_bao_cao"], ""))}</div>
                        <div class="col-md-6"><strong>Người bị báo cáo:</strong> #${esc(r.ma_nguoi_bi_bao_cao)} ${esc(pick(r, ["ten_nguoi_bi_bao_cao"], ""))}</div>
                        <div class="col-12"><strong>Lý do:</strong> ${esc(pick(r, ["ten_ly_do", "ma_ly_do"]))} — <span class="text-muted">${esc(r.mo_ta || "(Không có mô tả)")}</span></div>
                    </div>

                    <div class="reliability-box rounded p-3 mb-3">
                        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2">
                            <div>
                                <div class="fw-bold small text-uppercase text-primary">Độ tin cậy người báo cáo (KD-03-01)</div>
                                <div class="small mt-1">
                                    Tổng đã gửi: <strong>${esc(rel.tong_bao_cao_da_gui ?? 0)}</strong> •
                                    Hợp lệ: <strong class="text-success">${esc(rel.so_bao_cao_hop_le ?? 0)}</strong> •
                                    Bị bác bỏ: <strong class="text-danger">${esc(rel.so_bao_cao_bac_bo ?? 0)}</strong> •
                                    Đang chờ: <strong>${esc(rel.so_bao_cao_dang_cho ?? 0)}</strong>
                                </div>
                            </div>
                            <div class="text-end">
                                <div class="fs-5 fw-bold">${esc(relPct)}</div>
                                <span class="badge bg-info text-dark">${esc(rel.muc_do_tin_cay || "Chưa đủ dữ liệu")}</span>
                            </div>
                        </div>
                    </div>

                    <h6 class="fw-bold">Bằng chứng đính kèm & Mã băm SHA-256 (${evs.length})</h6>
                    ${evs.length ? evs.map(ev => `
                        <div class="border rounded p-2 mb-2 bg-light">
                            <div class="d-flex justify-content-between small">
                                <span class="badge bg-dark">${esc(ev.loai_bang_chung)}</span>
                                <span class="text-muted">${esc(fmtTime(ev.ngay_tao))}</span>
                            </div>
                            ${ev.noi_dung ? `<div class="small mt-1 pre-wrap-text">${esc(ev.noi_dung)}</div>` : ""}
                            ${ev.duong_dan_tep ? `<div class="small mt-1">Tệp: <code>${esc(ev.duong_dan_tep)}</code></div>` : ""}
                            <div class="small mt-1"><strong>SHA-256:</strong> <span class="hash-code">${esc(ev.ma_bam || "—")}</span></div>
                        </div>
                    `).join("") : `<div class="text-muted small mb-3">Không có bằng chứng đính kèm.</div>`}

                    <h6 class="fw-bold mt-3">Lịch sử chế tài của người bị báo cáo (${hist.length})</h6>
                    ${hist.length ? `
                        <ul class="list-group list-group-flush small border rounded mb-2">
                            ${hist.map(h => `
                                <li class="list-group-item d-flex justify-content-between align-items-center">
                                    <div>${statusBadge(h.bien_phap)} <span class="ms-1">${esc(h.ly_do)}</span></div>
                                    <span class="text-muted">${esc(fmtTime(h.ngay_xu_ly))}</span>
                                </li>
                            `).join("")}
                        </ul>
                    ` : `<div class="text-muted small">Người bị báo cáo chưa có tiền sử vi phạm.</div>`}
                `;

                const finished = r.trang_thai === "Đã xử lý" || r.trang_thai === "Bác bỏ";
                resolveForm.classList.toggle("d-none", finished);
            } catch (err) {
                detailBox.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        resolveForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeReportId) return;
            const payload = {
                bien_phap: document.getElementById("resolveMeasureSelect").value,
                ly_do: document.getElementById("resolveReasonInput").value.trim(),
            };
            const exp = normalizeDateTime(document.getElementById("resolveExpiresAt").value);
            if (exp) payload.ngay_het_han = exp;
            try {
                const res = await apiFetch(`/moderation/api/reports/${activeReportId}/resolve`, {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                const revoked = res.revoked_sessions ? ` (Đã thu hồi ${res.revoked_sessions} phiên đăng nhập)` : "";
                showAlert(`Đã xử lý báo cáo <strong>#${esc(activeReportId)}</strong> thành công${revoked}.`, "success");
                resolveForm.reset();
                bootstrap.Modal.getOrCreateInstance(document.getElementById("reportInspectorModal")).hide();
                loadQueue();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        [filterStatus, filterSeverity, filterUnassigned].forEach(el => el.addEventListener("change", loadQueue));
        reloadBtn.addEventListener("click", loadQueue);
        await loadQueue();
        window._mod06Reload = loadQueue;
    }

    // ==================== 3. SANCTIONS (/moderation/sanctions) ====================
    async function initSanctions() {
        const tbody = document.getElementById("sanctionsTableBody");
        const expiredBody = document.getElementById("expiredSanctionsBody");
        const filterUser = document.getElementById("filterSanctionUser");
        const filterMeasure = document.getElementById("filterSanctionMeasure");
        const filterActive = document.getElementById("filterSanctionActive");
        const filterPendingPerm = document.getElementById("filterPendingPerm");
        const btnFilter = document.getElementById("btnFilterSanctions");
        const btnAutoUnlock = document.getElementById("btnAutoUnlockExpired");
        const manualForm = document.getElementById("manualSanctionForm");
        const reviewForm = document.getElementById("reviewProposalForm");
        const liftForm = document.getElementById("liftSanctionForm");

        let selectedProposalId = null;
        let selectedLiftId = null;

        async function loadSanctions() {
            tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Đang tải nhật ký chế tài...</td></tr>`;
            try {
                const params = new URLSearchParams();
                if (filterUser.value.trim()) params.set("user_id", filterUser.value.trim());
                if (filterMeasure.value) params.set("bien_phap", filterMeasure.value);
                if (filterActive.checked) params.set("active_only", "1");
                if (filterPendingPerm.checked) params.set("pending_permanent_ban", "1");
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/moderation/api/sanctions${qs}`);
                const rows = data.sanctions || [];
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Không có bản ghi chế tài nào.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(s => {
                    const isProposal = s.bien_phap === "Đề xuất khóa vĩnh viễn";
                    const canLift = ["Tạm khóa", "Hạn chế ghép", "Khóa vĩnh viễn", "Cảnh cáo"].includes(s.bien_phap);
                    return `
                        <tr>
                            <td class="fw-semibold">#${esc(s.ma_nhat_ky)}</td>
                            <td>#${esc(s.ma_tai_khoan_bi_xu_ly)} ${esc(pick(s, ["ten_tai_khoan", "ten_hien_thi"], ""))}</td>
                            <td>${statusBadge(s.bien_phap)}</td>
                            <td class="small">${esc(s.ly_do)}</td>
                            <td class="small text-muted">${esc(fmtTime(s.ngay_het_han))}</td>
                            <td class="small text-muted">${esc(fmtTime(s.ngay_xu_ly))}</td>
                            <td class="text-end">
                                <div class="btn-group btn-group-sm">
                                    <button class="btn btn-outline-secondary btn-sanction-detail" data-id="${esc(s.ma_nhat_ky)}">Chi tiết</button>
                                    ${isProposal ? `<button class="btn btn-danger btn-review-proposal" data-id="${esc(s.ma_nhat_ky)}">Duyệt khóa VV</button>` : ""}
                                    ${canLift ? `<button class="btn btn-outline-success btn-lift-sanction" data-id="${esc(s.ma_nhat_ky)}">Gỡ / Mở khóa</button>` : ""}
                                </div>
                            </td>
                        </tr>
                    `;
                }).join("");

                tbody.querySelectorAll(".btn-sanction-detail").forEach(btn => {
                    btn.addEventListener("click", () => openSanctionDetail(btn.dataset.id));
                });
                tbody.querySelectorAll(".btn-review-proposal").forEach(btn => {
                    btn.addEventListener("click", () => {
                        selectedProposalId = btn.dataset.id;
                        document.getElementById("reviewProposalLabel").textContent = `#${selectedProposalId}`;
                        bootstrap.Modal.getOrCreateInstance(document.getElementById("reviewProposalModal")).show();
                    });
                });
                tbody.querySelectorAll(".btn-lift-sanction").forEach(btn => {
                    btn.addEventListener("click", () => {
                        selectedLiftId = btn.dataset.id;
                        document.getElementById("liftSanctionLabel").textContent = `#${selectedLiftId}`;
                        bootstrap.Modal.getOrCreateInstance(document.getElementById("liftSanctionModal")).show();
                    });
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="7" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function loadExpiredPending() {
            expiredBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Đang kiểm tra chế tài hết hạn...</td></tr>`;
            try {
                const data = await apiFetch("/moderation/api/sanctions/expired-pending");
                const items = data.items || [];
                document.getElementById("expiredPendingBadge").textContent = String(pick(data, ["total_pending"], items.length));
                if (!items.length) {
                    expiredBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Không có chế tài nào quá hạn đang chờ mở khóa.</td></tr>`;
                    return;
                }
                expiredBody.innerHTML = items.map(x => `
                    <tr>
                        <td class="fw-semibold">#${esc(x.ma_nhat_ky)}</td>
                        <td>#${esc(x.ma_tai_khoan_bi_xu_ly)}</td>
                        <td>${statusBadge(x.bien_phap)}</td>
                        <td class="small text-danger fw-semibold">${esc(fmtTime(x.ngay_het_han))}</td>
                        <td class="small">${esc(x.ly_do)}</td>
                    </tr>
                `).join("");
            } catch (err) {
                expiredBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openSanctionDetail(logId) {
            const body = document.getElementById("sanctionDetailBody");
            body.innerHTML = `<div class="text-center py-4 text-muted">Đang tải chi tiết nhật ký #${esc(logId)}...</div>`;
            bootstrap.Modal.getOrCreateInstance(document.getElementById("sanctionDetailModal")).show();
            try {
                const data = await apiFetch(`/moderation/api/sanctions/${logId}`);
                const s = data.sanction || {};
                const parent = data.parent_log;
                const related = data.related_logs || [];
                body.innerHTML = `
                    <div class="row g-2 mb-3">
                        <div class="col-md-6"><strong>Mã nhật ký:</strong> #${esc(s.ma_nhat_ky)}</div>
                        <div class="col-md-6"><strong>Biện pháp:</strong> ${statusBadge(s.bien_phap)}</div>
                        <div class="col-md-6"><strong>Tài khoản bị xử lý:</strong> #${esc(s.ma_tai_khoan_bi_xu_ly)}</div>
                        <div class="col-md-6"><strong>Người xử lý:</strong> ${s.ma_nguoi_xu_ly ? "Admin #" + esc(s.ma_nguoi_xu_ly) : "Hệ thống tự động"}</div>
                        <div class="col-md-6"><strong>Ngày xử lý:</strong> ${esc(fmtTime(s.ngay_xu_ly))}</div>
                        <div class="col-md-6"><strong>Hết hạn:</strong> ${esc(fmtTime(s.ngay_het_han))}</div>
                        <div class="col-12"><strong>Lý do:</strong><div class="p-2 bg-light rounded mt-1 pre-wrap-text">${esc(s.ly_do)}</div></div>
                    </div>
                    ${parent ? `<div class="alert alert-secondary small"><strong>Bản ghi cha:</strong> #${esc(parent.ma_nhat_ky)} — ${esc(parent.bien_phap)} (${esc(fmtTime(parent.ngay_xu_ly))})</div>` : ""}
                    <h6 class="fw-bold small">Các xử lý liên quan (${related.length})</h6>
                    ${related.length ? `<ul class="list-group list-group-flush small">${related.map(r => `
                        <li class="list-group-item d-flex justify-content-between">
                            <span>#${esc(r.ma_nhat_ky)} ${statusBadge(r.bien_phap)} — ${esc(r.ly_do)}</span>
                            <span class="text-muted">${esc(fmtTime(r.ngay_xu_ly))}</span>
                        </li>
                    `).join("")}</ul>` : `<div class="text-muted small">Không có bản ghi con liên quan.</div>`}
                `;
            } catch (err) {
                body.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        manualForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                target_user_id: Number(document.getElementById("manualUserId").value),
                bien_phap: document.getElementById("manualMeasure").value,
                ly_do: document.getElementById("manualReason").value.trim(),
            };
            const exp = normalizeDateTime(document.getElementById("manualExpiresAt").value);
            if (exp) payload.ngay_het_han = exp;
            try {
                const res = await apiFetch("/moderation/api/sanctions", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || "Đã áp dụng chế tài chủ động thành công."), "success");
                manualForm.reset();
                loadSanctions();
                loadExpiredPending();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        reviewForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!selectedProposalId) return;
            const approve = document.getElementById("reviewApproveSelect").value === "true";
            const payload = {
                approve: approve,
                ly_do: document.getElementById("reviewReasonInput").value.trim(),
            };
            if (!approve) {
                const fb = document.getElementById("reviewFallbackMeasure").value;
                if (fb) payload.fallback_measure = fb;
                const exp = normalizeDateTime(document.getElementById("reviewFallbackExpires").value);
                if (exp) payload.ngay_het_han = exp;
            }
            try {
                const res = await apiFetch(`/moderation/api/sanctions/${selectedProposalId}/review`, {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || "Đã phê duyệt đề xuất khóa vĩnh viễn."), "success");
                reviewForm.reset();
                bootstrap.Modal.getOrCreateInstance(document.getElementById("reviewProposalModal")).hide();
                loadSanctions();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        liftForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!selectedLiftId) return;
            try {
                const res = await apiFetch(`/moderation/api/sanctions/${selectedLiftId}/lift`, {
                    method: "POST",
                    body: JSON.stringify({ ly_do: document.getElementById("liftReasonInput").value.trim() }),
                });
                showAlert(esc(res.message || "Đã gỡ chế tài / mở khóa thành công."), "success");
                liftForm.reset();
                bootstrap.Modal.getOrCreateInstance(document.getElementById("liftSanctionModal")).hide();
                loadSanctions();
                loadExpiredPending();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        btnAutoUnlock.addEventListener("click", async () => {
            try {
                const res = await apiFetch("/moderation/api/sanctions/auto-unlock-expired", {
                    method: "POST",
                    body: JSON.stringify({ limit: 100 }),
                });
                showAlert(`Đã tự động mở khóa / gỡ hạn chế cho <strong>${esc(res.total_released || 0)}</strong> chế tài hết hạn.`, "success");
                loadSanctions();
                loadExpiredPending();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        const reviewSel = document.getElementById("reviewApproveSelect");
        const fallbackWrap = document.getElementById("reviewFallbackWrap");
        reviewSel.addEventListener("change", () => {
            fallbackWrap.classList.toggle("d-none", reviewSel.value === "true");
        });

        btnFilter.addEventListener("click", loadSanctions);
        [filterMeasure, filterActive, filterPendingPerm].forEach(el => el.addEventListener("change", loadSanctions));
        await Promise.all([loadSanctions(), loadExpiredPending()]);
        window._mod06Reload = () => Promise.all([loadSanctions(), loadExpiredPending()]);
    }

    // ==================== 4. APPEALS (/moderation/appeals) ====================
    async function initAppeals() {
        const tbody = document.getElementById("modAppealsBody");
        const filterStatus = document.getElementById("filterAppealStatus");
        const filterDecision = document.getElementById("filterAppealDecision");
        const resolveForm = document.getElementById("resolveAppealForm");
        const decisionSelect = document.getElementById("appealDecisionSelect");
        const reduceWrap = document.getElementById("appealReduceMeasureWrap");

        let activeAppealId = null;

        decisionSelect.addEventListener("change", () => {
            reduceWrap.classList.toggle("d-none", decisionSelect.value !== "Giảm nhẹ");
        });

        async function loadAppeals() {
            tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-4">Đang tải hàng chờ khiếu nại...</td></tr>`;
            try {
                const params = new URLSearchParams();
                if (filterStatus.value) params.set("status", filterStatus.value);
                if (filterDecision.value) params.set("decision", filterDecision.value);
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/moderation/api/appeals${qs}`);
                const rows = data.appeals || [];
                document.getElementById("appealQueueTotal").textContent = String(pick(data, ["total"], rows.length));
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-4">Không có đơn khiếu nại nào phù hợp.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(a => `
                    <tr>
                        <td class="fw-semibold">#${esc(pick(a, ["ma_khieu_nai", "id"]))}</td>
                        <td>#${esc(pick(a, ["ma_nguoi_gui", "ma_nguoi_dung"]))} ${esc(pick(a, ["ten_nguoi_gui", "ten_hien_thi"], ""))}</td>
                        <td>
                            <div>Nhật ký #${esc(pick(a, ["ma_nhat_ky_bi_khieu_nai", "ma_nhat_ky"]))}</div>
                            <div class="small">${statusBadge(pick(a, ["bien_phap_goc", "bien_phap"], "Chế tài"))}</div>
                        </td>
                        <td>${statusBadge(a.trang_thai)} ${a.quyet_dinh ? statusBadge(a.quyet_dinh) : ""}</td>
                        <td class="small text-muted">${esc(fmtTime(pick(a, ["ngay_gui", "ngay_tao"])))}</td>
                        <td class="text-end">
                            <button class="btn btn-sm btn-primary btn-inspect-appeal" data-id="${esc(pick(a, ["ma_khieu_nai", "id"]))}">Xét duyệt</button>
                        </td>
                    </tr>
                `).join("");

                tbody.querySelectorAll(".btn-inspect-appeal").forEach(btn => {
                    btn.addEventListener("click", () => openAppealInspector(btn.dataset.id));
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openAppealInspector(appealId) {
            activeAppealId = appealId;
            const body = document.getElementById("appealInspectorBody");
            body.innerHTML = `<div class="text-center py-4 text-muted">Đang tải hồ sơ khiếu nại #${esc(appealId)}...</div>`;
            bootstrap.Modal.getOrCreateInstance(document.getElementById("appealInspectorModal")).show();
            try {
                const data = await apiFetch(`/moderation/api/appeals/${appealId}`);
                const a = data.appeal || {};
                const atts = data.attachments || [];
                const logs = data.related_logs || [];
                const msgs = data.ticket_messages || [];
                body.innerHTML = `
                    <div class="row g-2 mb-3">
                        <div class="col-md-6"><strong>Mã khiếu nại:</strong> #${esc(pick(a, ["ma_khieu_nai"]))} ${statusBadge(a.trang_thai)}</div>
                        <div class="col-md-6 text-md-end small text-muted">Ngày gửi: ${esc(fmtTime(pick(a, ["ngay_gui", "ngay_tao"])))}</div>
                        <div class="col-md-6"><strong>Chế tài gốc:</strong> #${esc(pick(a, ["ma_nhat_ky_bi_khieu_nai", "ma_nhat_ky"]))} ${statusBadge(pick(a, ["bien_phap_goc", "bien_phap"]))}</div>
                        <div class="col-md-6"><strong>Người xử lý gốc:</strong> ${a.ma_nguoi_xu_ly_goc ? "Admin #" + esc(a.ma_nguoi_xu_ly_goc) : "Hệ thống"} <span class="text-danger small">(Cấm tự xét lại)</span></div>
                        <div class="col-12"><strong>Nội dung khiếu nại:</strong><div class="p-2 bg-light rounded mt-1 pre-wrap-text">${esc(a.noi_dung)}</div></div>
                    </div>
                    <div class="small mb-3"><strong>Tệp đính kèm (${atts.length}):</strong> ${atts.length ? atts.map(x => `<code>${esc(pick(x, ["ten_tep", "duong_dan_tep"]))}</code>`).join(", ") : "Không có"}</div>
                    ${logs.length ? `
                        <h6 class="fw-bold small">Nhật ký kiểm duyệt liên quan (${logs.length})</h6>
                        <ul class="list-group list-group-flush small border rounded mb-3">
                            ${logs.map(l => `<li class="list-group-item d-flex justify-content-between"><span>#${esc(l.ma_nhat_ky)} ${statusBadge(l.bien_phap)} — ${esc(l.ly_do)}</span><span class="text-muted">${esc(fmtTime(l.ngay_xu_ly))}</span></li>`).join("")}
                        </ul>
                    ` : ""}
                    ${msgs.length ? `
                        <h6 class="fw-bold small">Trao đổi phiếu hỗ trợ liên kết (${msgs.length})</h6>
                        <div class="border rounded p-2 bg-light small">${msgs.map(m => `<div class="mb-2 pb-2 border-bottom"><strong>${esc(pick(m, ["loai_nguoi_gui"], "Trao đổi"))}:</strong> ${esc(m.noi_dung)}</div>`).join("")}</div>
                    ` : ""}
                `;
                const done = a.trang_thai === "Đã giải quyết" || Boolean(a.quyet_dinh);
                resolveForm.classList.toggle("d-none", done);
            } catch (err) {
                body.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        resolveForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeAppealId) return;
            const decision = decisionSelect.value;
            const payload = {
                quyet_dinh: decision,
                ly_do_quyet_dinh: document.getElementById("appealDecisionReason").value.trim(),
            };
            if (decision === "Giảm nhẹ") {
                payload.bien_phap_moi = document.getElementById("appealNewMeasure").value;
                const exp = normalizeDateTime(document.getElementById("appealNewExpires").value);
                if (exp) payload.ngay_het_han = exp;
            }
            try {
                const res = await apiFetch(`/moderation/api/appeals/${activeAppealId}/resolve`, {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || `Đã giải quyết khiếu nại #${activeAppealId} (${decision}).`), "success");
                resolveForm.reset();
                reduceWrap.classList.add("d-none");
                bootstrap.Modal.getOrCreateInstance(document.getElementById("appealInspectorModal")).hide();
                loadAppeals();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        [filterStatus, filterDecision].forEach(el => el.addEventListener("change", loadAppeals));
        await loadAppeals();
        window._mod06Reload = loadAppeals;
    }

    document.addEventListener("DOMContentLoaded", () => {
        const page = window.LEATAL_MOD ? window.LEATAL_MOD.activePage : "";
        initDebugBar(() => {
            if (typeof window._mod06Reload === "function") window._mod06Reload();
        });
        if (page === "dashboard") initDashboard();
        else if (page === "reports") initReports();
        else if (page === "sanctions") initSanctions();
        else if (page === "appeals") initAppeals();
    });
})();
