(function () {
    "use strict";

    const STORAGE_KEY = "leatal_mod05_debug_user_id";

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

    function statusBadge(status) {
        const s = String(status || "—");
        const map = {
            "Tiếp nhận": "bg-secondary", "Mới": "bg-primary", "Chờ người dùng": "bg-info text-dark",
            "Đang xem xét": "bg-warning text-dark",
            "Đang xử lý": "bg-warning text-dark",
            "Chờ phản hồi": "bg-info text-dark",
            "Đã xử lý": "bg-success",
            "Chấp nhận": "bg-success",
            "Đã đóng": "bg-dark",
            "Bác bỏ": "bg-danger",
            "Từ chối": "bg-danger",
            "Chuyển kiểm duyệt": "bg-primary",
        };
        const cls = map[s] || "bg-secondary";
        return `<span class="badge ${cls}">${esc(s)}</span>`;
    }

    function showToast(message, type = "info") {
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

    function getDebugUserId() {
        const saved = localStorage.getItem(STORAGE_KEY);
        return saved && /^\d+$/.test(saved) ? saved : "1";
    }

    async function apiFetch(url, options = {}) {
        const headers = Object.assign({ "Accept": "application/json" }, options.headers || {});
        if (options.body && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }
        if (window.LEATAL_SAFETY && !window.LEATAL_SAFETY.sessionUserId && window.LEATAL_SAFETY.isDebug) {
            headers["X-User-Id"] = getDebugUserId();
        }
        const resp = await fetch(url, Object.assign({}, options, { headers }));
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
            throw new Error(data.error || data.message || `Lỗi máy chủ (HTTP ${resp.status})`);
        }
        return data;
    }

    function initDebugBar(onReload) {
        const input = document.getElementById("debugUserIdInput");
        const btn = document.getElementById("applyDebugUserBtn");
        if (!input || !btn) return;
        input.value = getDebugUserId();
        btn.addEventListener("click", () => {
            const val = input.value.trim();
            if (!/^\d+$/.test(val)) {
                showToast("Mã người dùng debug phải là số nguyên dương.", "warning");
                return;
            }
            localStorage.setItem(STORAGE_KEY, val);
            showToast(`Đang giả lập người dùng <strong>#${esc(val)}</strong> qua header <code>X-User-Id</code>.`, "info");
            if (typeof onReload === "function") onReload();
            refreshNavBadge();
        });
    }

    async function refreshNavBadge() {
        const badge = document.getElementById("navUnreadBadge");
        if (!badge) return;
        try {
            const data = await apiFetch("/safety/api/notifications?limit=1");
            const count = Number(pick(data, ["unread_count"], 0));
            badge.textContent = count > 99 ? "99+" : String(count);
            badge.classList.toggle("d-none", count <= 0);
        } catch (_) {
            badge.classList.add("d-none");
        }
    }

    // ==================== 1. DASHBOARD (/safety/) ====================
    async function initDashboard() {
        const setText = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.textContent = String(val);
        };
        const [rep, blk, ntf, tkt, apl, gde] = await Promise.allSettled([
            apiFetch("/safety/api/reports?limit=5"),
            apiFetch("/safety/api/blocks"),
            apiFetch("/safety/api/notifications?limit=5"),
            apiFetch("/safety/api/tickets?limit=5"),
            apiFetch("/safety/api/appeals?limit=5"),
            apiFetch("/safety/api/help-center/guides?limit=5"),
        ]);

        setText("kpiReports", rep.status === "fulfilled" ? pick(rep.value, ["total"], (rep.value.reports || []).length) : "—");
        setText("kpiBlocks", blk.status === "fulfilled" ? pick(blk.value, ["total"], (blk.value.blocked_users || []).length) : "—");
        setText("kpiUnread", ntf.status === "fulfilled" ? pick(ntf.value, ["unread_count"], 0) : "—");
        setText("kpiTickets", tkt.status === "fulfilled" ? pick(tkt.value, ["total"], (tkt.value.tickets || []).length) : "—");
        setText("kpiAppeals", apl.status === "fulfilled" ? pick(apl.value, ["total"], (apl.value.appeals || []).length) : "—");
        setText("kpiGuides", gde.status === "fulfilled" ? pick(gde.value, ["total"], (gde.value.guides || []).length) : "—");

        const repBody = document.getElementById("dashRecentReports");
        if (repBody) {
            if (rep.status === "fulfilled" && (rep.value.reports || []).length) {
                repBody.innerHTML = rep.value.reports.map(r => `
                    <tr>
                        <td>#${esc(pick(r, ["ma_bao_cao"]))}</td>
                        <td>${esc(pick(r, ["ten_nguoi_bi_bao_cao", "ma_nguoi_bi_bao_cao"]))}</td>
                        <td>${esc(pick(r, ["ten_ly_do", "ma_ly_do"]))}</td>
                        <td>${statusBadge(r.trang_thai)}</td>
                        <td class="text-muted small">${esc(fmtTime(r.ngay_gui))}</td>
                    </tr>
                `).join("");
            } else {
                repBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Chưa có báo cáo vi phạm nào.</td></tr>`;
            }
        }

        const ntfList = document.getElementById("dashRecentNotifs");
        if (ntfList) {
            if (ntf.status === "fulfilled" && (ntf.value.notifications || []).length) {
                ntfList.innerHTML = ntf.value.notifications.map(n => `
                    <li class="list-group-item ${n.da_doc ? "" : "notif-item-unread"}">
                        <div class="d-flex justify-content-between align-items-start gap-2">
                            <div>
                                <div class="fw-semibold">${esc(pick(n, ["tieu_de"], "Thông báo hệ thống"))}</div>
                                <div class="small text-muted">${esc(pick(n, ["noi_dung"]))}</div>
                            </div>
                            <span class="badge bg-light text-dark border">${esc(pick(n, ["ma_nhom", "nhom_thong_bao"], "SYSTEM"))}</span>
                        </div>
                    </li>
                `).join("");
            } else {
                ntfList.innerHTML = `<li class="list-group-item text-center text-muted py-3">Không có thông báo mới.</li>`;
            }
        }
    }

    // ==================== 2. REPORTS (/safety/reports) ====================
    async function initReports() {
        const reasonSel = document.getElementById("reportReasonSelect");
        const tbody = document.getElementById("reportsTableBody");
        const form = document.getElementById("createReportForm");
        const sourceTypeRadios = document.querySelectorAll("input[name='reportSourceType']");
        const sessionWrap = document.getElementById("reportSessionWrap");
        const convWrap = document.getElementById("reportConversationWrap");

        function toggleSourceInput() {
            const val = document.querySelector("input[name='reportSourceType']:checked")?.value || "session";
            sessionWrap.classList.toggle("d-none", val !== "session");
            convWrap.classList.toggle("d-none", val !== "conversation");
        }
        sourceTypeRadios.forEach(r => r.addEventListener("change", toggleSourceInput));
        toggleSourceInput();

        async function loadReasons() {
            try {
                const data = await apiFetch("/safety/api/reports/reasons");
                const items = data.reasons || [];
                reasonSel.innerHTML = items.length
                    ? items.map(r => `<option value="${esc(r.ma_ly_do)}">${esc(r.ten_ly_do)}${r.muc_do ? " (" + esc(r.muc_do) + ")" : ""}</option>`).join("")
                    : `<option value="">Không có lý do khả dụng</option>`;
            } catch (err) {
                reasonSel.innerHTML = `<option value="">Lỗi tải danh mục lý do</option>`;
                showToast(esc(err.message), "danger");
            }
        }

        async function loadReports() {
            tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-3">Đang tải danh sách báo cáo...</td></tr>`;
            try {
                const data = await apiFetch("/safety/api/reports");
                const rows = data.reports || [];
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-4">Bạn chưa gửi báo cáo vi phạm nào.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(r => {
                    const sourceText = r.ma_phien ? `Phiên gọi #${r.ma_phien}` : (r.ma_cuoc_tro_chuyen ? `Chat #${r.ma_cuoc_tro_chuyen}` : "—");
                    return `
                        <tr>
                            <td class="fw-semibold">#${esc(r.ma_bao_cao)}</td>
                            <td>${esc(pick(r, ["ten_nguoi_bi_bao_cao"], "User #" + r.ma_nguoi_bi_bao_cao))}</td>
                            <td>${esc(pick(r, ["ten_ly_do", "ma_ly_do"]))}</td>
                            <td><span class="badge bg-light text-dark border">${esc(sourceText)}</span></td>
                            <td>${statusBadge(r.trang_thai)}</td>
                            <td class="text-end">
                                <button class="btn btn-sm btn-outline-primary btn-view-report" data-id="${esc(r.ma_bao_cao)}">Chi tiết & SHA-256</button>
                            </td>
                        </tr>
                    `;
                }).join("");

                tbody.querySelectorAll(".btn-view-report").forEach(btn => {
                    btn.addEventListener("click", () => openReportDetail(btn.dataset.id));
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openReportDetail(reportId) {
            const modalBody = document.getElementById("reportDetailBody");
            modalBody.innerHTML = `<div class="text-center py-4 text-muted">Đang tải chi tiết báo cáo...</div>`;
            const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("reportDetailModal"));
            modal.show();
            try {
                const data = await apiFetch(`/safety/api/reports/${reportId}`);
                const r = data.report || {};
                const evs = data.evidences || [];
                modalBody.innerHTML = `
                    <div class="row g-3 mb-3">
                        <div class="col-md-6"><strong>Mã báo cáo:</strong> #${esc(r.ma_bao_cao)}</div>
                        <div class="col-md-6"><strong>Trạng thái:</strong> ${statusBadge(r.trang_thai)}</div>
                        <div class="col-md-6"><strong>Người bị báo cáo:</strong> ${esc(pick(r, ["ten_nguoi_bi_bao_cao"], "User #" + r.ma_nguoi_bi_bao_cao))}</div>
                        <div class="col-md-6"><strong>Lý do:</strong> ${esc(pick(r, ["ten_ly_do", "ma_ly_do"]))}</div>
                        <div class="col-md-6"><strong>Thời gian gửi:</strong> ${esc(fmtTime(r.ngay_gui))}</div>
                        <div class="col-md-6"><strong>Ngữ cảnh:</strong> ${r.ma_phien ? "Phiên gọi #" + esc(r.ma_phien) : "Cuộc trò chuyện #" + esc(r.ma_cuoc_tro_chuyen)}</div>
                        <div class="col-12"><strong>Mô tả:</strong><div class="p-2 bg-light rounded mt-1 pre-wrap-text">${esc(r.mo_ta || "(Không có mô tả bổ sung)")}</div></div>
                    </div>
                    <h6 class="fw-bold border-top pt-3">Bằng chứng đính kèm (${evs.length})</h6>
                    ${evs.length ? evs.map(ev => `
                        <div class="border rounded p-2 mb-2 bg-white">
                            <div class="d-flex justify-content-between">
                                <span class="badge bg-info text-dark">${esc(ev.loai_bang_chung)}</span>
                                <span class="small text-muted">${esc(fmtTime(ev.ngay_tao))}</span>
                            </div>
                            ${ev.noi_dung ? `<div class="mt-2 small pre-wrap-text">${esc(ev.noi_dung)}</div>` : ""}
                            ${ev.duong_dan_tep ? `<div class="mt-1 small"><strong>Tệp:</strong> <code>${esc(ev.duong_dan_tep)}</code></div>` : ""}
                            <div class="mt-2 small"><strong>Mã băm SHA-256:</strong><br><span class="hash-code">${esc(ev.ma_bam || "Chưa có")}</span></div>
                        </div>
                    `).join("") : `<div class="text-muted small">Không có bản ghi bằng chứng kèm theo.</div>`}
                `;
            } catch (err) {
                modalBody.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const sourceType = document.querySelector("input[name='reportSourceType']:checked")?.value || "session";
            const payload = {
                target_user_id: Number(document.getElementById("reportTargetUserId").value),
                reason_code: reasonSel.value,
                description: document.getElementById("reportDescription").value.trim(),
            };
            if (sourceType === "session") {
                const sid = document.getElementById("reportSessionId").value.trim();
                if (sid) payload.session_id = Number(sid);
            } else {
                const cid = document.getElementById("reportConversationId").value.trim();
                if (cid) payload.conversation_id = Number(cid);
            }
            const loginSid = document.getElementById("reportLoginSessionId").value.trim();
            if (loginSid) payload.login_session_id = Number(loginSid);

            const evContent = document.getElementById("reportEvidenceContent").value.trim();
            const evPath = document.getElementById("reportEvidencePath").value.trim();
            if (evContent || evPath) {
                payload.evidences = [{
                    loai_bang_chung: document.getElementById("reportEvidenceType").value,
                    noi_dung: evContent || null,
                    duong_dan_tep: evPath || null,
                }];
            }

            try {
                const res = await apiFetch("/safety/api/reports", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                const repId = pick(res.report, ["ma_bao_cao"], "");
                showToast(`Gửi báo cáo vi phạm thành công${repId ? " (<strong>#" + esc(repId) + "</strong>)" : ""}. Cuộc gọi hiện tại không bị gián đoạn và bằng chứng đã được băm SHA-256.`, "success");
                form.reset();
                toggleSourceInput();
                loadReports();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        await Promise.all([loadReasons(), loadReports()]);
        window._mod05Reload = () => Promise.all([loadReasons(), loadReports()]);
    }

    // ==================== 3. BLOCKS (/safety/blocks) ====================
    async function initBlocks() {
        const tbody = document.getElementById("blocksTableBody");
        const form = document.getElementById("blockUserForm");

        async function loadBlocks() {
            tbody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Đang tải danh sách chặn...</td></tr>`;
            try {
                const data = await apiFetch("/safety/api/blocks");
                const rows = data.blocked_users || [];
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-4">Bạn chưa chặn người dùng nào.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(b => {
                    const tid = pick(b, ["ma_nguoi_bi_chan", "ma_nguoi_dung", "target_user_id"]);
                    return `
                        <tr>
                            <td class="fw-semibold">#${esc(tid)}</td>
                            <td>
                                <div class="fw-semibold">${esc(pick(b, ["ten_hien_thi", "ten_nguoi_bi_chan"], "Người dùng #" + tid))}</div>
                                <div class="small text-muted">${esc(pick(b, ["email"], ""))}</div>
                            </td>
                            <td class="text-muted small">${esc(fmtTime(pick(b, ["ngay_chan", "ngay_tao"])))}</td>
                            <td class="text-end">
                                <button class="btn btn-sm btn-outline-danger btn-unblock" data-id="${esc(tid)}">Bỏ chặn</button>
                            </td>
                        </tr>
                    `;
                }).join("");

                tbody.querySelectorAll(".btn-unblock").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        const tid = btn.dataset.id;
                        if (!confirm(`Xác nhận bỏ chặn người dùng #${tid}?`)) return;
                        try {
                            await apiFetch(`/safety/api/blocks/${tid}`, { method: "DELETE" });
                            showToast(`Đã bỏ chặn người dùng <strong>#${esc(tid)}</strong>.`, "success");
                            loadBlocks();
                        } catch (err) {
                            showToast(esc(err.message), "danger");
                        }
                    });
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="4" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = { target_user_id: Number(document.getElementById("blockTargetUserId").value) };
            const sid = document.getElementById("blockSessionId").value.trim();
            if (sid) payload.session_id = Number(sid);
            try {
                const res = await apiFetch("/safety/api/blocks", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                let extra = "";
                if (res.terminated_session_id) {
                    extra += ` Đã ngắt ngay phiên gọi <strong>#${esc(res.terminated_session_id)}</strong>.`;
                }
                if (res.auto_next) {
                    extra += ` Hệ thống kích hoạt <strong>Auto-Next</strong> tìm đối tác mới.`;
                }
                showToast(`${esc(res.message || "Đã chặn người dùng thành công.")}${extra}`, "success");
                form.reset();
                loadBlocks();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        await loadBlocks();
        window._mod05Reload = loadBlocks;
    }

    // ==================== 4. NOTIFICATIONS (/safety/notifications) ====================
    async function initNotifications() {
        const listBox = document.getElementById("notificationsList");
        const unreadOnly = document.getElementById("filterUnreadOnly");
        const readAllBtn = document.getElementById("markAllReadBtn");
        const settingsBox = document.getElementById("notificationSettingsBox");

        async function loadNotifications() {
            listBox.innerHTML = `<div class="text-center text-muted py-4">Đang tải thông báo...</div>`;
            try {
                const qs = unreadOnly.checked ? "?unread_only=1" : "";
                const data = await apiFetch(`/safety/api/notifications${qs}`);
                const items = data.notifications || [];
                document.getElementById("notifUnreadCounter").textContent = String(pick(data, ["unread_count"], 0));
                if (!items.length) {
                    listBox.innerHTML = `<div class="text-center text-muted py-4">Không có thông báo nào phù hợp.</div>`;
                    return;
                }
                listBox.innerHTML = items.map(n => {
                    const nid = pick(n, ["ma_thong_bao", "id"]);
                    const isRead = Boolean(n.da_doc);
                    return `
                        <div class="list-group-item ${isRead ? "" : "notif-item-unread"}">
                            <div class="d-flex justify-content-between align-items-start gap-2">
                                <div>
                                    <div class="d-flex align-items-center gap-2 mb-1">
                                        <span class="badge bg-dark">${esc(pick(n, ["ma_nhom", "nhom_thong_bao"], "SYSTEM"))}</span>
                                        <span class="fw-semibold">${esc(pick(n, ["tieu_de"], "Thông báo"))}</span>
                                        ${isRead ? "" : `<span class="badge bg-primary">Mới</span>`}
                                    </div>
                                    <div class="small text-body pre-wrap-text">${esc(pick(n, ["noi_dung"]))}</div>
                                    <div class="small text-muted mt-1">${esc(fmtTime(pick(n, ["ngay_tao", "thoi_gian_tao"])))}</div>
                                </div>
                                <div class="d-flex gap-1 flex-shrink-0">
                                    ${isRead ? "" : `<button class="btn btn-sm btn-outline-success btn-read-one" data-id="${esc(nid)}">Đã đọc</button>`}
                                    <button class="btn btn-sm btn-outline-danger btn-del-one" data-id="${esc(nid)}">Xóa</button>
                                </div>
                            </div>
                        </div>
                    `;
                }).join("");

                listBox.querySelectorAll(".btn-read-one").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            await apiFetch(`/safety/api/notifications/${btn.dataset.id}/read`, { method: "PATCH" });
                            loadNotifications();
                            refreshNavBadge();
                        } catch (err) {
                            showToast(esc(err.message), "danger");
                        }
                    });
                });

                listBox.querySelectorAll(".btn-del-one").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            await apiFetch(`/safety/api/notifications/${btn.dataset.id}`, { method: "DELETE" });
                            loadNotifications();
                            refreshNavBadge();
                        } catch (err) {
                            showToast(esc(err.message), "danger");
                        }
                    });
                });
            } catch (err) {
                listBox.innerHTML = `<div class="alert alert-danger m-3">${esc(err.message)}</div>`;
            }
        }

        async function loadSettings() {
            settingsBox.innerHTML = `<div class="text-muted small">Đang tải cấu hình...</div>`;
            try {
                const data = await apiFetch("/safety/api/notification-settings");
                const items = data.settings || [];
                if (!items.length) {
                    settingsBox.innerHTML = `<div class="text-muted small">Chưa có danh mục nhóm thông báo.</div>`;
                    return;
                }
                settingsBox.innerHTML = items.map(s => {
                    const code = pick(s, ["ma_nhom", "nhom_thong_bao", "group_code"]);
                    const label = pick(s, ["ten_nhom", "mo_ta"], code);
                    const enabled = Boolean(s.bat ?? s.dang_bat ?? s.enabled ?? true);
                    const mandatory = Boolean(s.bat_buoc || s.is_mandatory || String(code).toUpperCase() === "SECURITY");
                    return `
                        <div class="d-flex justify-content-between align-items-center border-bottom py-2">
                            <div>
                                <div class="fw-semibold">${esc(label)} <code class="small">${esc(code)}</code></div>
                                ${mandatory ? `<div class="small text-danger">Nhóm an toàn tài khoản bắt buộc — luôn bật</div>` : ""}
                            </div>
                            <div class="form-check form-switch m-0">
                                <input class="form-check-input notif-setting-switch" type="checkbox"
                                       data-code="${esc(code)}" ${enabled ? "checked" : ""} ${mandatory ? "disabled" : ""}>
                            </div>
                        </div>
                    `;
                }).join("");

                settingsBox.querySelectorAll(".notif-setting-switch").forEach(sw => {
                    sw.addEventListener("change", async () => {
                        const code = sw.dataset.code;
                        try {
                            await apiFetch(`/safety/api/notification-settings/${encodeURIComponent(code)}`, {
                                method: "PUT",
                                body: JSON.stringify({ enabled: sw.checked, bat: sw.checked }),
                            });
                            showToast(`Đã cập nhật nhóm thông báo <strong>${esc(code)}</strong>.`, "success");
                        } catch (err) {
                            sw.checked = !sw.checked;
                            showToast(esc(err.message), "danger");
                        }
                    });
                });
            } catch (err) {
                settingsBox.innerHTML = `<div class="alert alert-danger small mb-0">${esc(err.message)}</div>`;
            }
        }

        unreadOnly.addEventListener("change", loadNotifications);
        readAllBtn.addEventListener("click", async () => {
            try {
                await apiFetch("/safety/api/notifications/read-all", { method: "PATCH" });
                showToast("Đã đánh dấu tất cả thông báo là đã đọc.", "success");
                loadNotifications();
                refreshNavBadge();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        await Promise.all([loadNotifications(), loadSettings()]);
        window._mod05Reload = () => Promise.all([loadNotifications(), loadSettings()]);
    }

    // ==================== 5. SUPPORT & APPEALS (/safety/support) ====================
    async function initSupport() {
        const ticketsBody = document.getElementById("ticketsTableBody");
        const ticketStatusFilter = document.getElementById("ticketStatusFilter");
        const createTicketForm = document.getElementById("createTicketForm");
        const replyForm = document.getElementById("ticketReplyForm");

        const sanctionsSelect = document.getElementById("appealSanctionSelect");
        const appealsBody = document.getElementById("appealsTableBody");
        const createAppealForm = document.getElementById("createAppealForm");

        let activeTicketId = null;

        async function loadTickets() {
            ticketsBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Đang tải danh sách phiếu hỗ trợ...</td></tr>`;
            try {
                const st = ticketStatusFilter.value;
                const qs = st ? `?status=${encodeURIComponent(st)}` : "";
                const data = await apiFetch(`/safety/api/tickets${qs}`);
                const rows = data.tickets || [];
                if (!rows.length) {
                    ticketsBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-4">Chưa có phiếu hỗ trợ nào.</td></tr>`;
                    return;
                }
                ticketsBody.innerHTML = rows.map(t => `
                    <tr>
                        <td class="fw-semibold">#${esc(t.ma_phieu)}</td>
                        <td>
                            <div class="fw-semibold">${esc(t.tieu_de)}</div>
                            <div class="small text-muted">${esc(pick(t, ["phan_loai"], "Hỗ trợ"))}</div>
                        </td>
                        <td>${statusBadge(t.trang_thai)}</td>
                        <td class="small text-muted">${esc(fmtTime(pick(t, ["ngay_tao", "ngay_cap_nhat"])))}</td>
                        <td class="text-end">
                            <button class="btn btn-sm btn-outline-primary btn-open-ticket" data-id="${esc(t.ma_phieu)}">Hội thoại</button>
                        </td>
                    </tr>
                `).join("");

                ticketsBody.querySelectorAll(".btn-open-ticket").forEach(btn => {
                    btn.addEventListener("click", () => openTicketDetail(btn.dataset.id));
                });
            } catch (err) {
                ticketsBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openTicketDetail(ticketId) {
            activeTicketId = ticketId;
            const infoBox = document.getElementById("ticketModalMeta");
            const threadBox = document.getElementById("ticketMessagesThread");
            infoBox.innerHTML = `<div class="text-muted small">Đang tải phiếu #${esc(ticketId)}...</div>`;
            threadBox.innerHTML = "";
            const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("ticketDetailModal"));
            modal.show();
            try {
                const data = await apiFetch(`/safety/api/tickets/${ticketId}`);
                const t = data.ticket || {};
                const msgs = data.messages || [];
                infoBox.innerHTML = `
                    <div class="d-flex justify-content-between align-items-center flex-wrap gap-2">
                        <div>
                            <h6 class="mb-0 fw-bold">#${esc(t.ma_phieu)} — ${esc(t.tieu_de)}</h6>
                            <div class="small text-muted">Phân loại: ${esc(t.phan_loai)} • Tạo lúc ${esc(fmtTime(t.ngay_tao))}</div>
                        </div>
                        ${statusBadge(t.trang_thai)}
                    </div>
                `;
                threadBox.innerHTML = msgs.length ? msgs.map(m => {
                    const isStaff = Boolean(m.ma_quan_tri_vien || m.la_nhan_vien || String(m.loai_nguoi_gui || "").toLowerCase().includes("admin") || String(m.loai_nguoi_gui || "").toLowerCase().includes("staff"));
                    const atts = m.attachments || m.tep_dinh_kem || [];
                    return `
                        <div class="chat-bubble ${isStaff ? "chat-bubble-staff" : "chat-bubble-user"}">
                            <div class="d-flex justify-content-between small mb-1">
                                <strong>${isStaff ? "Nhân viên hỗ trợ" : "Bạn"}</strong>
                                <span class="text-muted">${esc(fmtTime(pick(m, ["ngay_gui", "ngay_tao"])))}</span>
                            </div>
                            <div class="pre-wrap-text small">${esc(m.noi_dung)}</div>
                            ${Array.isArray(atts) && atts.length ? `<div class="mt-2 small text-muted">Tệp: ${atts.map(a => `<code>${esc(pick(a, ["ten_tep", "duong_dan_tep"], a))}</code>`).join(", ")}</div>` : ""}
                        </div>
                    `;
                }).join("") : `<div class="text-muted small text-center py-3">Chưa có tin nhắn trong hội thoại.</div>`;

                const isClosed = String(t.trang_thai || "") === "Đã đóng";
                replyForm.classList.toggle("d-none", isClosed);
            } catch (err) {
                infoBox.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        createTicketForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                phan_loai: document.getElementById("ticketCategory").value,
                tieu_de: document.getElementById("ticketTitle").value.trim(),
                noi_dung: document.getElementById("ticketContent").value.trim(),
            };
            const attPath = document.getElementById("ticketAttachmentPath").value.trim();
            if (attPath) {
                payload.attachments = [{ duong_dan_tep: attPath, ten_tep: attPath.split(/[\\/]/).pop() }];
            }
            try {
                await apiFetch("/safety/api/tickets", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showToast("Đã gửi phiếu hỗ trợ thành công.", "success");
                createTicketForm.reset();
                loadTickets();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        replyForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeTicketId) return;
            const content = document.getElementById("ticketReplyContent").value.trim();
            if (!content) return;
            try {
                await apiFetch(`/safety/api/tickets/${activeTicketId}/replies`, {
                    method: "POST",
                    body: JSON.stringify({ noi_dung: content }),
                });
                document.getElementById("ticketReplyContent").value = "";
                openTicketDetail(activeTicketId);
                loadTickets();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        async function loadSanctionsAndAppeals() {
            try {
                const sData = await apiFetch("/safety/api/sanctions");
                const sanctions = sData.sanctions || [];
                sanctionsSelect.innerHTML = sanctions.length
                    ? sanctions.map(s => `<option value="${esc(s.ma_nhat_ky)}">#${esc(s.ma_nhat_ky)} — ${esc(s.bien_phap)} (${esc(fmtTime(s.ngay_xu_ly))})</option>`).join("")
                    : `<option value="">Không có quyết định chế tài nào có thể khiếu nại</option>`;
            } catch (err) {
                sanctionsSelect.innerHTML = `<option value="">Lỗi tải danh sách chế tài</option>`;
            }

            appealsBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-3">Đang tải danh sách khiếu nại...</td></tr>`;
            try {
                const aData = await apiFetch("/safety/api/appeals");
                const rows = aData.appeals || [];
                if (!rows.length) {
                    appealsBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-4">Bạn chưa gửi khiếu nại chế tài nào.</td></tr>`;
                    return;
                }
                appealsBody.innerHTML = rows.map(a => `
                    <tr>
                        <td class="fw-semibold">#${esc(pick(a, ["ma_khieu_nai", "id"]))}</td>
                        <td>Nhật ký #${esc(pick(a, ["ma_nhat_ky_bi_khieu_nai", "ma_nhat_ky"]))}</td>
                        <td>${esc(pick(a, ["tieu_de", "noi_dung"], "").slice(0, 60))}</td>
                        <td>${statusBadge(a.trang_thai)}</td>
                        <td class="text-end">
                            <button class="btn btn-sm btn-outline-primary btn-view-appeal" data-id="${esc(pick(a, ["ma_khieu_nai", "id"]))}">Xem</button>
                        </td>
                    </tr>
                `).join("");

                appealsBody.querySelectorAll(".btn-view-appeal").forEach(btn => {
                    btn.addEventListener("click", () => openAppealDetail(btn.dataset.id));
                });
            } catch (err) {
                appealsBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openAppealDetail(appealId) {
            const body = document.getElementById("appealDetailBody");
            body.innerHTML = `<div class="text-center py-4 text-muted">Đang tải chi tiết khiếu nại...</div>`;
            const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("appealDetailModal"));
            modal.show();
            try {
                const data = await apiFetch(`/safety/api/appeals/${appealId}`);
                const a = data.appeal || {};
                const atts = data.attachments || [];
                body.innerHTML = `
                    <div class="row g-2 mb-3">
                        <div class="col-md-6"><strong>Mã khiếu nại:</strong> #${esc(pick(a, ["ma_khieu_nai"]))}</div>
                        <div class="col-md-6"><strong>Trạng thái:</strong> ${statusBadge(a.trang_thai)}</div>
                        <div class="col-md-6"><strong>Nhật ký chế tài:</strong> #${esc(pick(a, ["ma_nhat_ky_bi_khieu_nai", "ma_nhat_ky"]))}</div>
                        <div class="col-md-6"><strong>Ngày gửi:</strong> ${esc(fmtTime(pick(a, ["ngay_gui", "ngay_tao"])))}</div>
                        <div class="col-12"><strong>Nội dung khiếu nại:</strong><div class="p-2 bg-light rounded mt-1 pre-wrap-text">${esc(a.noi_dung)}</div></div>
                        ${a.ket_luan_xu_ly || a.ly_do_phan_quyet ? `<div class="col-12"><strong>Kết luận kiểm duyệt:</strong><div class="p-2 bg-success-subtle rounded mt-1 pre-wrap-text">${esc(a.ket_luan_xu_ly || a.ly_do_phan_quyet)}</div></div>` : ""}
                    </div>
                    <div class="small"><strong>Tệp đính kèm (${atts.length}):</strong> ${atts.length ? atts.map(x => `<code>${esc(pick(x, ["ten_tep", "duong_dan_tep"]))}</code>`).join(", ") : "Không có"}</div>
                `;
            } catch (err) {
                body.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        createAppealForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const sanctionId = sanctionsSelect.value;
            if (!sanctionId) {
                showToast("Vui lòng chọn một quyết định chế tài hợp lệ để khiếu nại.", "warning");
                return;
            }
            const payload = {
                sanction_log_id: Number(sanctionId),
                title: document.getElementById("appealTitle").value.trim(),
                content: document.getElementById("appealContent").value.trim(),
            };
            const attPath = document.getElementById("appealAttachmentPath").value.trim();
            if (attPath) {
                payload.attachments = [{ duong_dan_tep: attPath, ten_tep: attPath.split(/[\\/]/).pop() }];
            }
            try {
                await apiFetch("/safety/api/appeals", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showToast("Đã gửi khiếu nại chế tài thành công. Hồ sơ sẽ được kiểm duyệt viên độc lập xem xét.", "success");
                createAppealForm.reset();
                loadSanctionsAndAppeals();
                loadTickets();
            } catch (err) {
                showToast(esc(err.message), "danger");
            }
        });

        ticketStatusFilter.addEventListener("change", loadTickets);
        await Promise.all([loadTickets(), loadSanctionsAndAppeals()]);
        window._mod05Reload = () => Promise.all([loadTickets(), loadSanctionsAndAppeals()]);
    }

    // ==================== 6. HELP CENTER (/safety/help-center) ====================
    async function initHelpCenter() {
        const catPills = document.getElementById("helpCategoryPills");
        const guidesGrid = document.getElementById("guidesListGrid");
        const searchInput = document.getElementById("helpSearchInput");
        const searchBtn = document.getElementById("helpSearchBtn");
        const policyFilter = document.getElementById("policyTypeFilter");
        const policyList = document.getElementById("policiesListBox");

        let selectedCategory = "";

        async function loadCategories() {
            try {
                const data = await apiFetch("/safety/api/help-center/categories");
                const cats = data.categories || [];
                const buttons = [`<button class="btn btn-sm btn-primary cat-pill" data-cat="">Tất cả</button>`].concat(
                    cats.map(c => `<button class="btn btn-sm btn-outline-secondary cat-pill" data-cat="${esc(pick(c, ["ma_danh_muc", "id"]))}">${esc(pick(c, ["ten_danh_muc", "ten"]))}</button>`)
                );
                catPills.innerHTML = buttons.join(" ");
                catPills.querySelectorAll(".cat-pill").forEach(btn => {
                    btn.addEventListener("click", () => {
                        selectedCategory = btn.dataset.cat;
                        catPills.querySelectorAll(".cat-pill").forEach(b => {
                            b.classList.toggle("btn-primary", b === btn);
                            b.classList.toggle("btn-outline-secondary", b !== btn);
                        });
                        loadGuides();
                    });
                });
            } catch (err) {
                catPills.innerHTML = `<span class="text-danger small">${esc(err.message)}</span>`;
            }
        }

        async function loadGuides() {
            guidesGrid.innerHTML = `<div class="col-12 text-center text-muted py-4">Đang tải bài hướng dẫn...</div>`;
            try {
                const params = new URLSearchParams();
                if (selectedCategory) params.set("category", selectedCategory);
                if (searchInput.value.trim()) params.set("q", searchInput.value.trim());
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/safety/api/help-center/guides${qs}`);
                const items = data.guides || [];
                if (!items.length) {
                    guidesGrid.innerHTML = `<div class="col-12 text-center text-muted py-4">Không tìm thấy bài hướng dẫn nào phù hợp.</div>`;
                    return;
                }
                guidesGrid.innerHTML = items.map(g => `
                    <div class="col-md-6">
                        <div class="card h-100 guide-card" data-id="${esc(pick(g, ["ma_bai_viet", "ma_huong_dan", "id"]))}">
                            <div class="card-body">
                                <span class="badge bg-info-subtle text-info-emphasis mb-2">${esc(pick(g, ["ten_danh_muc", "ma_danh_muc"], "Hướng dẫn"))}</span>
                                <h6 class="card-title fw-bold mb-2">${esc(pick(g, ["tieu_de"]))}</h6>
                                <p class="card-text small text-muted mb-0">${esc(pick(g, ["tom_tat", "noi_dung"], "").slice(0, 140))}...</p>
                            </div>
                        </div>
                    </div>
                `).join("");

                guidesGrid.querySelectorAll(".guide-card").forEach(card => {
                    card.addEventListener("click", () => openGuideModal(card.dataset.id));
                });
            } catch (err) {
                guidesGrid.innerHTML = `<div class="col-12"><div class="alert alert-danger">${esc(err.message)}</div></div>`;
            }
        }

        async function openGuideModal(guideId) {
            const titleEl = document.getElementById("readerModalTitle");
            const bodyEl = document.getElementById("readerModalBody");
            titleEl.textContent = "Đang tải...";
            bodyEl.innerHTML = `<div class="text-center py-4 text-muted">Đang tải nội dung bài viết...</div>`;
            bootstrap.Modal.getOrCreateInstance(document.getElementById("readerModal")).show();
            try {
                const data = await apiFetch(`/safety/api/help-center/guides/${guideId}`);
                const g = data.guide || {};
                titleEl.textContent = pick(g, ["tieu_de"], "Hướng dẫn sử dụng");
                bodyEl.innerHTML = `
                    <div class="small text-muted mb-3">Danh mục: ${esc(pick(g, ["ten_danh_muc", "ma_danh_muc"], "—"))} • Cập nhật: ${esc(fmtTime(pick(g, ["ngay_cap_nhat", "ngay_tao"])))}</div>
                    <div class="pre-wrap-text">${esc(pick(g, ["noi_dung"]))}</div>
                `;
            } catch (err) {
                bodyEl.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        async function loadPolicies() {
            policyList.innerHTML = `<div class="text-muted small py-2">Đang tải văn bản chính sách...</div>`;
            try {
                const pType = policyFilter.value;
                const qs = pType ? `?loai_van_ban=${encodeURIComponent(pType)}` : "";
                const data = await apiFetch(`/safety/api/help-center/policies${qs}`);
                const items = data.policies || [];
                if (!items.length) {
                    policyList.innerHTML = `<div class="text-muted small py-2">Chưa có văn bản chính sách đang hiệu lực.</div>`;
                    return;
                }
                policyList.innerHTML = items.map(p => `
                    <button type="button" class="list-group-item list-group-item-action btn-open-policy" data-id="${esc(pick(p, ["ma_van_ban", "id"]))}">
                        <div class="d-flex justify-content-between align-items-center">
                            <span class="fw-semibold">${esc(pick(p, ["tieu_de", "loai_van_ban"]))}</span>
                            <span class="badge bg-secondary">v${esc(pick(p, ["phien_ban"], "1.0"))}</span>
                        </div>
                        <div class="small text-muted">${esc(pick(p, ["loai_van_ban"]))} • Hiệu lực: ${esc(fmtTime(pick(p, ["ngay_hieu_luc", "ngay_tao"])))}</div>
                    </button>
                `).join("");

                policyList.querySelectorAll(".btn-open-policy").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        const titleEl = document.getElementById("readerModalTitle");
                        const bodyEl = document.getElementById("readerModalBody");
                        titleEl.textContent = "Đang tải...";
                        bodyEl.innerHTML = `<div class="text-center py-4 text-muted">Đang tải văn bản...</div>`;
                        bootstrap.Modal.getOrCreateInstance(document.getElementById("readerModal")).show();
                        try {
                            const detail = await apiFetch(`/safety/api/help-center/policies/${btn.dataset.id}`);
                            const p = detail.policy || {};
                            titleEl.textContent = `${pick(p, ["tieu_de", "loai_van_ban"])} (v${pick(p, ["phien_ban"], "1.0")})`;
                            bodyEl.innerHTML = `
                                <div class="small text-muted mb-3">Loại: ${esc(p.loai_van_ban)} • Hiệu lực: ${esc(fmtTime(pick(p, ["ngay_hieu_luc", "ngay_tao"])))}</div>
                                <div class="pre-wrap-text">${esc(pick(p, ["noi_dung"]))}</div>
                            `;
                        } catch (err) {
                            bodyEl.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
                        }
                    });
                });
            } catch (err) {
                policyList.innerHTML = `<div class="alert alert-danger small mb-0">${esc(err.message)}</div>`;
            }
        }

        searchBtn.addEventListener("click", loadGuides);
        searchInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                e.preventDefault();
                loadGuides();
            }
        });
        policyFilter.addEventListener("change", loadPolicies);

        await Promise.all([loadCategories(), loadGuides(), loadPolicies()]);
        window._mod05Reload = () => Promise.all([loadCategories(), loadGuides(), loadPolicies()]);
    }

    document.addEventListener("DOMContentLoaded", () => {
        const page = window.LEATAL_SAFETY ? window.LEATAL_SAFETY.activePage : "";
        initDebugBar(() => {
            if (typeof window._mod05Reload === "function") {
                window._mod05Reload();
            } else if (page === "dashboard") {
                initDashboard();
            }
        });
        refreshNavBadge();

        if (page === "dashboard") initDashboard();
        else if (page === "reports") initReports();
        else if (page === "blocks") initBlocks();
        else if (page === "notifications") initNotifications();
        else if (page === "support") initSupport();
        else if (page === "help_center") initHelpCenter();
    });
})();
