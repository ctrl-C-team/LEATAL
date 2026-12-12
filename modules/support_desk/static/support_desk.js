(function () {
    "use strict";

    const STORAGE_KEY = "leatal_mod08_debug_admin_id";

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
            "Mới": "bg-primary",
            "Tiếp nhận": "bg-primary",
            "Đang xử lý": "bg-warning text-dark",
            "Chờ người dùng": "bg-info text-dark",
            "Chờ phản hồi": "bg-info text-dark",
            "Đã chuyển kiểm duyệt": "bg-danger",
            "Chuyển kiểm duyệt": "bg-danger",
            "Đã đóng": "bg-dark",
            "Hiện": "bg-success",
            "Ẩn": "bg-secondary",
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
        if (window.LEATAL_SD && !window.LEATAL_SD.sessionAdminId && window.LEATAL_SD.isDebug) {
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
                showAlert("Mã nhân viên hỗ trợ debug phải là số nguyên dương.", "warning");
                return;
            }
            localStorage.setItem(STORAGE_KEY, val);
            showAlert(`Đang giả lập nhân viên hỗ trợ <strong>#${esc(val)}</strong> qua header <code>X-Admin-Id</code>.`, "info");
            if (typeof onReload === "function") onReload();
            refreshNewReplyBadge();
        });
    }

    async function refreshNewReplyBadge() {
        const badge = document.getElementById("navNewRepliesBadge");
        if (!badge) return;
        try {
            const data = await apiFetch("/support-desk/api/tickets/new-replies?limit=1");
            const cnt = Number(pick(data, ["total_new_replies"], 0));
            badge.textContent = cnt > 99 ? "99+" : String(cnt);
            badge.classList.toggle("d-none", cnt <= 0);
        } catch (_) {
            badge.classList.add("d-none");
        }
    }

    function renderKeyValueTable(obj) {
        if (!obj || typeof obj !== "object") return `<div class="text-muted small">Chưa có dữ liệu.</div>`;
        const rows = Object.entries(obj);
        if (!rows.length) return `<div class="text-muted small">Chưa có dữ liệu.</div>`;
        return `
            <table class="table table-sm mb-0 small">
                <tbody>
                    ${rows.map(([k, v]) => `
                        <tr>
                            <td class="text-muted">${esc(k)}</td>
                            <td class="text-end fw-semibold">${esc(typeof v === "object" && v !== null ? JSON.stringify(v) : v)}</td>
                        </tr>
                    `).join("")}
                </tbody>
            </table>
        `;
    }

    // ==================== 1. DASHBOARD & HISTORY (/support-desk/) ====================
    async function initDashboard() {
        const statsForm = document.getElementById("sdStatsFilterForm");
        const histForm = document.getElementById("sdHistoryFilterForm");
        const newRepliesList = document.getElementById("sdNewRepliesList");
        const statsDetailBox = document.getElementById("sdStatsBreakdown");
        const historyBody = document.getElementById("sdHistoryBody");

        async function loadNewReplies() {
            newRepliesList.innerHTML = `<li class="list-group-item text-center text-muted py-3">Đang tải cảnh báo...</li>`;
            try {
                const data = await apiFetch("/support-desk/api/tickets/new-replies?limit=10");
                const items = data.items || [];
                document.getElementById("kpiNewReplies").textContent = String(pick(data, ["total_new_replies"], items.length));
                if (!items.length) {
                    newRepliesList.innerHTML = `<li class="list-group-item text-center text-muted py-3">Không có phiếu nào chờ phản hồi mới từ người dùng.</li>`;
                    return;
                }
                newRepliesList.innerHTML = items.map(t => `
                    <li class="list-group-item d-flex justify-content-between align-items-center gap-2">
                        <div>
                            <div class="fw-semibold">#${esc(t.ma_phieu)} — ${esc(t.tieu_de)}</div>
                            <div class="small text-muted">User #${esc(pick(t, ["ma_nguoi_dung", "ma_nguoi_gui"]))} • ${esc(t.phan_loai)} • ${esc(fmtTime(pick(t, ["thoi_gian_phan_hoi_moi", "ngay_cap_nhat"])))}</div>
                        </div>
                        <a href="/support-desk/tickets" class="btn btn-sm btn-outline-primary flex-shrink-0">Xử lý</a>
                    </li>
                `).join("");
            } catch (err) {
                newRepliesList.innerHTML = `<li class="list-group-item text-danger small">${esc(err.message)}</li>`;
            }
        }

        async function loadStatistics() {
            const params = new URLSearchParams();
            const df = document.getElementById("sdDateFrom").value;
            const dt = document.getElementById("sdDateTo").value;
            if (df) params.set("date_from", df);
            if (dt) params.set("date_to", dt);
            const qs = params.toString() ? `?${params.toString()}` : "";
            try {
                const data = await apiFetch(`/support-desk/api/statistics${qs}`);
                const s = data.summary || {};
                document.getElementById("kpiTotalTickets").textContent = String(pick(s, ["total_tickets", "tong_phieu", "total"], 0));
                document.getElementById("kpiOpenTickets").textContent = String(pick(s, ["open_tickets", "dang_mo", "in_progress"], 0));
                document.getElementById("kpiClosedTickets").textContent = String(pick(s, ["closed_tickets", "da_dong", "closed"], 0));
                document.getElementById("kpiEscalated").textContent = String(pick(s, ["escalated_tickets", "da_chuyen_kiem_duyet", "escalated"], 0));

                const byCat = Array.isArray(data.by_category) ? data.by_category : [];
                const byAgent = Array.isArray(data.by_agent) ? data.by_agent : [];
                statsDetailBox.innerHTML = `
                    <div class="row g-3">
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Chỉ số tổng hợp</h6>
                            ${renderKeyValueTable(s)}
                        </div>
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Theo phân loại</h6>
                            ${byCat.length ? `<ul class="list-group list-group-flush small">${byCat.map(c => `
                                <li class="list-group-item d-flex justify-content-between px-0">
                                    <span>${esc(pick(c, ["phan_loai", "category"]))}</span>
                                    <strong>${esc(pick(c, ["so_luong", "total", "count"], 0))}</strong>
                                </li>
                            `).join("")}</ul>` : `<div class="text-muted small">Chưa có dữ liệu.</div>`}
                        </div>
                        <div class="col-md-4">
                            <h6 class="small fw-bold text-uppercase text-muted">Theo nhân viên phụ trách</h6>
                            ${byAgent.length ? `<ul class="list-group list-group-flush small">${byAgent.map(a => `
                                <li class="list-group-item d-flex justify-content-between px-0">
                                    <span>${esc(pick(a, ["ten_quan_tri_vien", "ho_ten"], "Admin #" + pick(a, ["ma_quan_tri_vien_phu_trach", "ma_quan_tri_vien"], "—")))}</span>
                                    <strong>${esc(pick(a, ["tong_phieu", "so_luong", "total"], 0))}</strong>
                                </li>
                            `).join("")}</ul>` : `<div class="text-muted small">Chưa có dữ liệu.</div>`}
                        </div>
                    </div>
                `;
            } catch (err) {
                statsDetailBox.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        async function loadHistory() {
            historyBody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-3">Đang tải lịch sử...</td></tr>`;
            try {
                const params = new URLSearchParams();
                const q = document.getElementById("histKeyword").value.trim();
                const st = document.getElementById("histStatus").value;
                const cat = document.getElementById("histCategory").value;
                const uid = document.getElementById("histUserId").value.trim();
                if (q) params.set("q", q);
                if (st) params.set("status", st);
                if (cat) params.set("category", cat);
                if (uid) params.set("user_id", uid);
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/support-desk/api/statistics/history${qs}`);
                const items = data.items || [];
                document.getElementById("histTotalBadge").textContent = String(pick(data, ["total_count"], items.length));
                if (!items.length) {
                    historyBody.innerHTML = `<tr><td colspan="6" class="text-center text-muted py-3">Không có bản ghi lịch sử phù hợp.</td></tr>`;
                    return;
                }
                historyBody.innerHTML = items.map(t => `
                    <tr>
                        <td class="fw-semibold">#${esc(t.ma_phieu)}</td>
                        <td>#${esc(pick(t, ["ma_nguoi_dung", "ma_nguoi_gui"]))} ${esc(pick(t, ["ten_nguoi_gui", "ten_hien_thi"], ""))}</td>
                        <td>
                            <div class="fw-semibold">${esc(t.tieu_de)}</div>
                            <div class="small text-muted">${esc(t.phan_loai)}</div>
                        </td>
                        <td>${statusBadge(t.trang_thai)}</td>
                        <td class="small">${t.ma_quan_tri_vien_phu_trach ? "Admin #" + esc(t.ma_quan_tri_vien_phu_trach) : "—"}</td>
                        <td class="small text-muted">${esc(fmtTime(pick(t, ["ngay_cap_nhat", "ngay_tao"])))}</td>
                    </tr>
                `).join("");
            } catch (err) {
                historyBody.innerHTML = `<tr><td colspan="6" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        statsForm.addEventListener("submit", (e) => {
            e.preventDefault();
            loadStatistics();
        });
        histForm.addEventListener("submit", (e) => {
            e.preventDefault();
            loadHistory();
        });

        await Promise.all([loadNewReplies(), loadStatistics(), loadHistory()]);
        window._mod08Reload = () => Promise.all([loadNewReplies(), loadStatistics(), loadHistory()]);
    }

    // ==================== 2. TICKET QUEUE (/support-desk/tickets) ====================
    async function initTickets() {
        const tbody = document.getElementById("sdTicketsBody");
        const filterStatus = document.getElementById("filterTicketStatus");
        const filterCategory = document.getElementById("filterTicketCategory");
        const filterKeyword = document.getElementById("filterTicketKeyword");
        const filterUnassigned = document.getElementById("filterTicketUnassigned");
        const filterNewReply = document.getElementById("filterTicketNewReply");
        const btnFilter = document.getElementById("btnFilterTickets");

        const replyForm = document.getElementById("sdReplyForm");
        const statusForm = document.getElementById("sdStatusForm");
        const escalateForm = document.getElementById("sdEscalateForm");

        let activeTicketId = null;

        async function loadQueue() {
            tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Đang tải hàng chờ phiếu hỗ trợ...</td></tr>`;
            try {
                const params = new URLSearchParams();
                if (filterStatus.value) params.set("status", filterStatus.value);
                if (filterCategory.value) params.set("category", filterCategory.value);
                if (filterKeyword.value.trim()) params.set("q", filterKeyword.value.trim());
                if (filterUnassigned.checked) params.set("unassigned_only", "1");
                if (filterNewReply.checked) params.set("has_new_reply", "1");
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/support-desk/api/tickets${qs}`);
                const rows = data.tickets || [];
                document.getElementById("sdTicketQueueTotal").textContent = String(pick(data, ["total"], rows.length));
                if (!rows.length) {
                    tbody.innerHTML = `<tr><td colspan="7" class="text-center text-muted py-4">Không có phiếu hỗ trợ nào phù hợp bộ lọc.</td></tr>`;
                    return;
                }
                tbody.innerHTML = rows.map(t => {
                    const hasNew = Boolean(t.co_phan_hoi_moi || t.has_new_reply);
                    const canClaim = !t.ma_quan_tri_vien_phu_trach && t.trang_thai !== "Đã đóng";
                    return `
                        <tr class="${hasNew ? "row-new-reply" : ""}">
                            <td class="fw-semibold">#${esc(t.ma_phieu)} ${hasNew ? `<span class="badge bg-danger ms-1">Phản hồi mới</span>` : ""}</td>
                            <td>#${esc(pick(t, ["ma_nguoi_dung", "ma_nguoi_gui"]))} ${esc(pick(t, ["ten_nguoi_gui", "ten_hien_thi"], ""))}</td>
                            <td>
                                <div class="fw-semibold">${esc(t.tieu_de)}</div>
                                <div class="small text-muted">${esc(t.phan_loai)}</div>
                            </td>
                            <td>${statusBadge(t.trang_thai)}</td>
                            <td class="small">${t.ma_quan_tri_vien_phu_trach ? "Admin #" + esc(t.ma_quan_tri_vien_phu_trach) : `<span class="text-muted">Chưa nhận</span>`}</td>
                            <td class="small text-muted">${esc(fmtTime(pick(t, ["ngay_cap_nhat", "ngay_tao"])))}</td>
                            <td class="text-end">
                                <div class="btn-group btn-group-sm">
                                    ${canClaim ? `<button class="btn btn-outline-warning btn-claim-ticket" data-id="${esc(t.ma_phieu)}">Nhận phiếu</button>` : ""}
                                    <button class="btn btn-primary btn-open-ticket" data-id="${esc(t.ma_phieu)}">Xử lý</button>
                                </div>
                            </td>
                        </tr>
                    `;
                }).join("");

                tbody.querySelectorAll(".btn-claim-ticket").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            await apiFetch(`/support-desk/api/tickets/${btn.dataset.id}/claim`, { method: "POST" });
                            showAlert(`Đã nhận phụ trách phiếu hỗ trợ <strong>#${esc(btn.dataset.id)}</strong>.`, "success");
                            loadQueue();
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });

                tbody.querySelectorAll(".btn-open-ticket").forEach(btn => {
                    btn.addEventListener("click", () => openTicketModal(btn.dataset.id));
                });
            } catch (err) {
                tbody.innerHTML = `<tr><td colspan="7" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function openTicketModal(ticketId) {
            activeTicketId = ticketId;
            const metaBox = document.getElementById("sdTicketMeta");
            const threadBox = document.getElementById("sdTicketThread");
            const sanctionsBox = document.getElementById("sdTicketSanctions");
            const sanctionSelect = document.getElementById("escalateSanctionSelect");

            metaBox.innerHTML = `<div class="text-muted small">Đang tải phiếu #${esc(ticketId)}...</div>`;
            threadBox.innerHTML = "";
            sanctionsBox.innerHTML = "";
            bootstrap.Modal.getOrCreateInstance(document.getElementById("sdTicketModal")).show();

            try {
                const data = await apiFetch(`/support-desk/api/tickets/${ticketId}`);
                const t = data.ticket || {};
                const msgs = data.messages || [];
                const sanctions = data.recent_sanctions || [];

                metaBox.innerHTML = `
                    <div class="d-flex justify-content-between align-items-start flex-wrap gap-2">
                        <div>
                            <h6 class="fw-bold mb-1">#${esc(t.ma_phieu)} — ${esc(t.tieu_de)}</h6>
                            <div class="small text-muted">
                                Người gửi: #${esc(pick(t, ["ma_nguoi_dung", "ma_nguoi_gui"]))} ${esc(pick(t, ["ten_nguoi_gui", "ten_hien_thi"], ""))} •
                                Phân loại: <strong>${esc(t.phan_loai)}</strong> •
                                Phụ trách: ${t.ma_quan_tri_vien_phu_trach ? "Admin #" + esc(t.ma_quan_tri_vien_phu_trach) : "Chưa có"}
                            </div>
                        </div>
                        <div>${statusBadge(t.trang_thai)}</div>
                    </div>
                `;

                threadBox.innerHTML = msgs.length ? msgs.map(m => {
                    const isStaff = Boolean(m.ma_quan_tri_vien || m.la_nhan_vien || String(m.loai_nguoi_gui || "").toLowerCase().includes("admin") || String(m.loai_nguoi_gui || "").toLowerCase().includes("staff") || String(m.loai_nguoi_gui || "").toLowerCase().includes("nhân viên"));
                    const atts = m.attachments || m.tep_dinh_kem || [];
                    return `
                        <div class="chat-bubble ${isStaff ? "chat-bubble-staff" : "chat-bubble-user"}">
                            <div class="d-flex justify-content-between small mb-1">
                                <strong>${isStaff ? "Nhân viên hỗ trợ" : "Người dùng"}</strong>
                                <span class="text-muted">${esc(fmtTime(pick(m, ["ngay_gui", "ngay_tao"])))}</span>
                            </div>
                            <div class="small pre-wrap-text">${esc(m.noi_dung)}</div>
                            ${Array.isArray(atts) && atts.length ? `<div class="mt-1 small text-muted">Đính kèm: ${atts.map(a => `<code>${esc(pick(a, ["ten_tep", "duong_dan_tep"], a))}</code>`).join(", ")}</div>` : ""}
                        </div>
                    `;
                }).join("") : `<div class="text-muted small text-center py-3">Chưa có tin nhắn trao đổi.</div>`;

                sanctionsBox.innerHTML = sanctions.length
                    ? sanctions.map(s => `<div class="small border-bottom py-1">#${esc(s.ma_nhat_ky)} <strong>${esc(s.bien_phap)}</strong> — ${esc(s.ly_do)} <span class="text-muted">(${esc(fmtTime(s.ngay_xu_ly))})</span></div>`).join("")
                    : `<div class="small text-muted">Người dùng chưa có chế tài kiểm duyệt gần đây.</div>`;

                sanctionSelect.innerHTML = [`<option value="">-- Chọn từ chế tài gần đây hoặc nhập tay bên dưới --</option>`]
                    .concat(sanctions.map(s => `<option value="${esc(s.ma_nhat_ky)}">#${esc(s.ma_nhat_ky)} — ${esc(s.bien_phap)} (${esc(fmtTime(s.ngay_xu_ly))})</option>`))
                    .join("");

                const isLocked = t.trang_thai === "Đã đóng" || String(t.trang_thai || "").toLowerCase().includes("chuyển");
                document.getElementById("sdActionsPanel").classList.toggle("d-none", isLocked);
            } catch (err) {
                metaBox.innerHTML = `<div class="alert alert-danger mb-0">${esc(err.message)}</div>`;
            }
        }

        replyForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeTicketId) return;
            const payload = {
                noi_dung: document.getElementById("sdReplyContent").value.trim(),
                next_status: document.getElementById("sdReplyNextStatus").value,
            };
            const attPath = document.getElementById("sdReplyAttachment").value.trim();
            if (attPath) {
                payload.attachments = [{ duong_dan_tep: attPath, ten_tep: attPath.split(/[\\/]/).pop() }];
            }
            try {
                const res = await apiFetch(`/support-desk/api/tickets/${activeTicketId}/reply`, {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || "Đã gửi phản hồi phiếu hỗ trợ."), "success");
                replyForm.reset();
                openTicketModal(activeTicketId);
                loadQueue();
                refreshNewReplyBadge();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        statusForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeTicketId) return;
            const payload = {
                trang_thai: document.getElementById("sdUpdateStatusSelect").value,
                ghi_chu: document.getElementById("sdUpdateStatusNote").value.trim(),
            };
            try {
                const res = await apiFetch(`/support-desk/api/tickets/${activeTicketId}/status`, {
                    method: "PATCH",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || "Đã cập nhật trạng thái phiếu."), "success");
                statusForm.reset();
                openTicketModal(activeTicketId);
                loadQueue();
                refreshNewReplyBadge();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        escalateForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            if (!activeTicketId) return;
            const chosenId = document.getElementById("escalateSanctionManual").value.trim() || document.getElementById("escalateSanctionSelect").value;
            if (!chosenId) {
                showAlert("Vui lòng chọn hoặc nhập mã nhật ký chế tài bị khiếu nại.", "warning");
                return;
            }
            const payload = {
                sanction_log_id: Number(chosenId),
                appeal_content: document.getElementById("escalateReasonInput").value.trim(),
            };
            try {
                const res = await apiFetch(`/support-desk/api/tickets/${activeTicketId}/escalate`, {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showAlert(esc(res.message || "Đã chuyển phiếu sang phân hệ Kiểm duyệt (MOD-06) thành đơn khiếu nại."), "success");
                escalateForm.reset();
                bootstrap.Modal.getOrCreateInstance(document.getElementById("sdTicketModal")).hide();
                loadQueue();
                refreshNewReplyBadge();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        btnFilter.addEventListener("click", loadQueue);
        [filterStatus, filterCategory, filterUnassigned, filterNewReply].forEach(el => el.addEventListener("change", loadQueue));
        await loadQueue();
        window._mod08Reload = loadQueue;
    }

    // ==================== 3. HELP CENTER ADMIN (/support-desk/help-center) ====================
    async function initHelpCenterAdmin() {
        const catBody = document.getElementById("hcCategoriesBody");
        const artBody = document.getElementById("hcArticlesBody");
        const catForm = document.getElementById("hcCategoryForm");
        const artForm = document.getElementById("hcArticleForm");
        const artCatSelect = document.getElementById("artCategorySelect");
        const filterArtCat = document.getElementById("filterArtCategory");
        const filterArtStatus = document.getElementById("filterArtStatus");
        const filterArtKeyword = document.getElementById("filterArtKeyword");
        const btnFilterArt = document.getElementById("btnFilterArticles");
        const btnResetCat = document.getElementById("btnResetCatForm");
        const btnResetArt = document.getElementById("btnResetArtForm");

        let editingCatCode = null;
        let editingArtId = null;

        function resetCatForm() {
            editingCatCode = null;
            catForm.reset();
            document.getElementById("catCodeInput").disabled = false;
            document.getElementById("catFormTitle").textContent = "Thêm danh mục hướng dẫn";
            document.getElementById("catSubmitBtn").textContent = "Tạo danh mục";
        }

        function resetArtForm() {
            editingArtId = null;
            artForm.reset();
            document.getElementById("artFormTitle").textContent = "Thêm bài viết hướng dẫn / FAQ";
            document.getElementById("artSubmitBtn").textContent = "Tạo bài viết";
        }

        async function loadCategories() {
            catBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Đang tải danh mục...</td></tr>`;
            try {
                const data = await apiFetch("/support-desk/api/help-center/categories");
                const cats = data.categories || [];

                const optHtml = cats.map(c => `<option value="${esc(c.ma_danh_muc)}">${esc(c.ten_danh_muc)} (${esc(c.ma_danh_muc)})</option>`).join("");
                artCatSelect.innerHTML = optHtml || `<option value="">Chưa có danh mục</option>`;
                filterArtCat.innerHTML = `<option value="">Tất cả danh mục</option>${optHtml}`;

                if (!cats.length) {
                    catBody.innerHTML = `<tr><td colspan="4" class="text-center text-muted py-3">Chưa có danh mục hướng dẫn nào.</td></tr>`;
                    return;
                }
                catBody.innerHTML = cats.map(c => `
                    <tr>
                        <td><code>${esc(c.ma_danh_muc)}</code></td>
                        <td class="fw-semibold">${esc(c.ten_danh_muc)}</td>
                        <td class="small">${esc(c.thu_tu ?? 0)} <span class="text-muted">(${esc(pick(c, ["so_bai_viet", "article_count"], 0))} bài)</span></td>
                        <td class="text-end">
                            <div class="btn-group btn-group-sm">
                                <button class="btn btn-outline-primary btn-edit-cat"
                                    data-code="${esc(c.ma_danh_muc)}"
                                    data-name="${esc(c.ten_danh_muc)}"
                                    data-order="${esc(c.thu_tu ?? 0)}">Sửa</button>
                                <button class="btn btn-outline-danger btn-del-cat" data-code="${esc(c.ma_danh_muc)}">Xóa</button>
                            </div>
                        </td>
                    </tr>
                `).join("");

                catBody.querySelectorAll(".btn-edit-cat").forEach(btn => {
                    btn.addEventListener("click", () => {
                        editingCatCode = btn.dataset.code;
                        document.getElementById("catCodeInput").value = btn.dataset.code;
                        document.getElementById("catCodeInput").disabled = true;
                        document.getElementById("catNameInput").value = btn.dataset.name;
                        document.getElementById("catOrderInput").value = btn.dataset.order;
                        document.getElementById("catFormTitle").textContent = `Sửa danh mục (${editingCatCode})`;
                        document.getElementById("catSubmitBtn").textContent = "Lưu thay đổi";
                    });
                });

                catBody.querySelectorAll(".btn-del-cat").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        const code = btn.dataset.code;
                        if (!confirm(`Xác nhận xóa danh mục "${code}"? (Chỉ xóa được khi không còn bài viết.)`)) return;
                        try {
                            await apiFetch(`/support-desk/api/help-center/categories/${encodeURIComponent(code)}`, { method: "DELETE" });
                            showAlert(`Đã xóa danh mục <strong>${esc(code)}</strong>.`, "success");
                            if (editingCatCode === code) resetCatForm();
                            loadCategories();
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });
            } catch (err) {
                catBody.innerHTML = `<tr><td colspan="4" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        async function loadArticles() {
            artBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-4">Đang tải danh sách bài viết...</td></tr>`;
            try {
                const params = new URLSearchParams();
                if (filterArtCat.value) params.set("category_code", filterArtCat.value);
                if (filterArtStatus.value) params.set("status", filterArtStatus.value);
                if (filterArtKeyword.value.trim()) params.set("q", filterArtKeyword.value.trim());
                const qs = params.toString() ? `?${params.toString()}` : "";
                const data = await apiFetch(`/support-desk/api/help-center/articles${qs}`);
                const rows = data.articles || [];
                if (!rows.length) {
                    artBody.innerHTML = `<tr><td colspan="5" class="text-center text-muted py-4">Chưa có bài viết hướng dẫn nào phù hợp.</td></tr>`;
                    return;
                }
                artBody.innerHTML = rows.map(a => {
                    const aid = pick(a, ["ma_bai_viet", "ma_huong_dan", "id"]);
                    const nextSt = a.trang_thai === "Hiện" ? "Ẩn" : "Hiện";
                    return `
                        <tr>
                            <td class="fw-semibold">#${esc(aid)}</td>
                            <td>
                                <div class="fw-semibold">${esc(pick(a, ["cau_hoi", "tieu_de"]))}</div>
                                <div class="small text-muted">Danh mục: <code>${esc(a.ma_danh_muc)}</code> • Thứ tự: ${esc(a.thu_tu_hien_thi ?? 0)}</div>
                            </td>
                            <td>${statusBadge(a.trang_thai)}</td>
                            <td class="small text-muted">${esc(fmtTime(pick(a, ["ngay_cap_nhat", "ngay_tao"])))}</td>
                            <td class="text-end">
                                <div class="btn-group btn-group-sm">
                                    <button class="btn btn-outline-secondary btn-toggle-art" data-id="${esc(aid)}" data-next="${esc(nextSt)}">${nextSt}</button>
                                    <button class="btn btn-outline-primary btn-edit-art" data-id="${esc(aid)}">Sửa</button>
                                    <button class="btn btn-outline-danger btn-del-art" data-id="${esc(aid)}">Xóa</button>
                                </div>
                            </td>
                        </tr>
                    `;
                }).join("");

                artBody.querySelectorAll(".btn-toggle-art").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            await apiFetch(`/support-desk/api/help-center/articles/${btn.dataset.id}`, {
                                method: "PATCH",
                                body: JSON.stringify({ trang_thai: btn.dataset.next }),
                            });
                            showAlert(`Đã chuyển bài viết #${esc(btn.dataset.id)} sang trạng thái <strong>${esc(btn.dataset.next)}</strong>.`, "success");
                            loadArticles();
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });

                artBody.querySelectorAll(".btn-edit-art").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        try {
                            const detail = await apiFetch(`/support-desk/api/help-center/articles/${btn.dataset.id}`);
                            const a = detail.article || {};
                            editingArtId = btn.dataset.id;
                            artCatSelect.value = a.ma_danh_muc || "";
                            document.getElementById("artQuestionInput").value = pick(a, ["cau_hoi", "tieu_de"]);
                            document.getElementById("artAnswerInput").value = pick(a, ["noi_dung_tra_loi", "noi_dung"]);
                            document.getElementById("artOrderInput").value = a.thu_tu_hien_thi ?? 0;
                            document.getElementById("artStatusSelect").value = a.trang_thai || "Hiện";
                            document.getElementById("artFormTitle").textContent = `Cập nhật bài viết #${editingArtId}`;
                            document.getElementById("artSubmitBtn").textContent = "Lưu bài viết";
                            window.scrollTo({ top: 0, behavior: "smooth" });
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });

                artBody.querySelectorAll(".btn-del-art").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        if (!confirm(`Xác nhận xóa bài viết #${btn.dataset.id}?`)) return;
                        try {
                            await apiFetch(`/support-desk/api/help-center/articles/${btn.dataset.id}`, { method: "DELETE" });
                            showAlert(`Đã xóa bài viết #${esc(btn.dataset.id)}.`, "success");
                            if (editingArtId === btn.dataset.id) resetArtForm();
                            loadArticles();
                            loadCategories();
                        } catch (err) {
                            showAlert(esc(err.message), "danger");
                        }
                    });
                });
            } catch (err) {
                artBody.innerHTML = `<tr><td colspan="5" class="text-center text-danger py-3">${esc(err.message)}</td></tr>`;
            }
        }

        catForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                ma_danh_muc: document.getElementById("catCodeInput").value.trim(),
                ten_danh_muc: document.getElementById("catNameInput").value.trim(),
                thu_tu: Number(document.getElementById("catOrderInput").value || 0),
            };
            try {
                if (editingCatCode) {
                    await apiFetch(`/support-desk/api/help-center/categories/${encodeURIComponent(editingCatCode)}`, {
                        method: "PUT",
                        body: JSON.stringify({ ten_danh_muc: payload.ten_danh_muc, thu_tu: payload.thu_tu }),
                    });
                    showAlert(`Đã cập nhật danh mục <strong>${esc(editingCatCode)}</strong>.`, "success");
                } else {
                    await apiFetch("/support-desk/api/help-center/categories", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    showAlert(`Đã tạo danh mục <strong>${esc(payload.ma_danh_muc)}</strong>.`, "success");
                }
                resetCatForm();
                loadCategories();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        artForm.addEventListener("submit", async (e) => {
            e.preventDefault();
            const payload = {
                ma_danh_muc: artCatSelect.value,
                cau_hoi: document.getElementById("artQuestionInput").value.trim(),
                noi_dung_tra_loi: document.getElementById("artAnswerInput").value.trim(),
                thu_tu_hien_thi: Number(document.getElementById("artOrderInput").value || 0),
                trang_thai: document.getElementById("artStatusSelect").value,
            };
            try {
                if (editingArtId) {
                    await apiFetch(`/support-desk/api/help-center/articles/${editingArtId}`, {
                        method: "PUT",
                        body: JSON.stringify(payload),
                    });
                    showAlert(`Đã cập nhật bài viết <strong>#${esc(editingArtId)}</strong>.`, "success");
                } else {
                    await apiFetch("/support-desk/api/help-center/articles", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    showAlert("Đã tạo bài viết hướng dẫn mới.", "success");
                }
                resetArtForm();
                loadArticles();
                loadCategories();
            } catch (err) {
                showAlert(esc(err.message), "danger");
            }
        });

        btnResetCat.addEventListener("click", resetCatForm);
        btnResetArt.addEventListener("click", resetArtForm);
        btnFilterArt.addEventListener("click", loadArticles);
        [filterArtCat, filterArtStatus].forEach(el => el.addEventListener("change", loadArticles));

        await loadCategories();
        await loadArticles();
        window._mod08Reload = async () => {
            await loadCategories();
            await loadArticles();
        };
    }

    document.addEventListener("DOMContentLoaded", () => {
        const page = window.LEATAL_SD ? window.LEATAL_SD.activePage : "";
        initDebugBar(() => {
            if (typeof window._mod08Reload === "function") window._mod08Reload();
        });
        refreshNewReplyBadge();
        if (page === "dashboard") initDashboard();
        else if (page === "tickets") initTickets();
        else if (page === "help_center") initHelpCenterAdmin();
    });
})();
