/* global authFetch, formatApiErrorDetail, formatVietnamDateTime, refreshProjectWorkflow, projectWorkflowProjectId, WORKFLOW_STATUS_LABELS, currentUser */

function _entryQcElement(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = String(text);
    return el;
}

/** Lời báo lỗi của API: detail dạng {code, message} thì hiện message. */
function _entryQcErrorText(data, fallback) {
    const body = data || {};
    const detail = body.detail;
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && typeof detail.message === 'string') {
        return detail.message;
    }
    return formatApiErrorDetail(detail || body.message || fallback);
}

// Dùng cả ở index.html (người kiểm tra), nơi không có project_workflow.js / project_management.js.
const ENTRY_QC_STAGE_LABELS = { pending: 'Chờ', in_progress: 'Đang làm', done: 'Xong', rejected: 'Trả lại' };

/** Giờ API: chuỗi không kèm múi giờ là giờ UTC; hiện theo giờ Việt Nam "YYYY-MM-DD HH:mm". */
function _entryQcTime(value) {
    if (!value) return '—';
    const text = String(value);
    const utc = /(Z|[+-]\d{2}:?\d{2})$/.test(text) ? text : `${text}Z`;
    if (typeof formatVietnamDateTime === 'function') return formatVietnamDateTime(utc);
    const date = new Date(utc);
    if (isNaN(date.getTime())) return text;
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
        timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hour12: false,
    }).formatToParts(date).map(part => [part.type, part.value]));
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
}

/** Duyệt kèm lý do (BR-07) chỉ Admin; người kiểm tra chỉ thấy lời nhắc. */
function _entryQcIsAdmin() {
    return typeof currentUser !== 'undefined' && Boolean(currentUser) && currentUser.role === 'admin';
}

async function _loadEntryQcData(projectId, caseId, body, errorBox) {
    body.replaceChildren();
    errorBox.textContent = '';
    errorBox.classList.add('d-none');
    
    const res = await authFetch(`/api/projects/${projectId}/workflow/cases/${caseId}/entry-qc`);
    if (!res) return null;
    const payload = await res.json().catch(() => ({}));
    if (!res.ok || payload.status !== 'ok') {
        errorBox.textContent = _entryQcErrorText(payload, 'Lỗi khi tải dữ liệu Check nhập liệu.');
        errorBox.classList.remove('d-none');
        return null;
    }
    return payload.data;
}

async function openEntryQc(caseId, caseName) {
    const projectId = Number(projectWorkflowProjectId);
    
    const overlay = _entryQcElement('div', 'modal fade show');
    overlay.style.display = 'block';
    overlay.style.backgroundColor = 'rgba(0,0,0,0.5)';
    
    const dialog = _entryQcElement('div', 'modal-dialog modal-dialog-scrollable modal-lg');
    const content = _entryQcElement('div', 'modal-content');
    
    const header = _entryQcElement('div', 'modal-header bg-info text-white');
    const title = _entryQcElement('h5', 'modal-title', `Check nhập liệu: ${caseName}`);
    const closeBtn = _entryQcElement('button', 'btn-close btn-close-white');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', 'Đóng');
    
    header.append(title, closeBtn);
    
    const bodyContainer = _entryQcElement('div', 'modal-body');
    const errorBox = _entryQcElement('div', 'alert alert-danger d-none');
    const contentBox = _entryQcElement('div', '');
    bodyContainer.append(errorBox, contentBox);
    
    const footer = _entryQcElement('div', 'modal-footer');
    
    const closeOverlay = () => overlay.remove();
    closeBtn.addEventListener('click', closeOverlay);
    
    async function render() {
        const data = await _loadEntryQcData(projectId, caseId, contentBox, errorBox);
        if (!data) return;
        
        // 1. Trạng thái
        const statusDiv = _entryQcElement('div', 'mb-3');
        statusDiv.appendChild(_entryQcElement('strong', '', 'Trạng thái Check nhập liệu: '));
        const statusLabels = typeof WORKFLOW_STATUS_LABELS !== 'undefined' ? WORKFLOW_STATUS_LABELS : ENTRY_QC_STAGE_LABELS;
        const statusLabel = statusLabels[data.entry_qc_status] || data.entry_qc_status;
        statusDiv.appendChild(document.createTextNode(statusLabel));
        contentBox.appendChild(statusDiv);
        
        // 2. Số liệu hiện tại (live)
        const liveDiv = _entryQcElement('div', 'card mb-3');
        const liveHeader = _entryQcElement('div', 'card-header fw-bold', 'Số liệu hiện tại');
        const liveBody = _entryQcElement('div', 'card-body');
        
        if (!data.live) {
            liveBody.appendChild(_entryQcElement('div', 'text-muted fst-italic', 'Chưa có biên bản nào được kiểm.'));
        } else {
            const l = data.live;
            liveBody.appendChild(_entryQcElement('div', '', `Phiếu đã kiểm ${l.reports_assessed}/${l.reports_total}; Phiếu lỗi ${l.error_reports}`));
            liveBody.appendChild(_entryQcElement('div', '', `Trường lỗi ${l.error_fields}/${l.total_fields}`));
            
            const rateStr = `Tỷ lệ lỗi ${l.rate_percent}% (ngưỡng ${l.threshold_percent}%)`;
            const predictStr = l.would_pass ? 'Dự kiến: Đạt' : 'Dự kiến: Không đạt';
            const rateDiv = _entryQcElement('div', 'fw-bold mt-2', `${rateStr} -> ${predictStr}`);
            if (l.would_pass) {
                rateDiv.classList.add('text-success');
            } else {
                rateDiv.classList.add('text-danger');
            }
            liveBody.appendChild(rateDiv);
        }
        liveDiv.append(liveHeader, liveBody);
        contentBox.appendChild(liveDiv);
        
        // 3. Kết quả đã chốt (rounds)
        if (data.rounds && data.rounds.length > 0) {
            const roundsDiv = _entryQcElement('div', 'card mb-3');
            const roundsHeader = _entryQcElement('div', 'card-header fw-bold', 'Kết quả đã chốt');
            const roundsList = _entryQcElement('ul', 'list-group list-group-flush');
            
            data.rounds.forEach(r => {
                const li = _entryQcElement('li', 'list-group-item');
                const pText = r.passed ? 'Đạt' : 'Không đạt';
                const mainStr = `Kết quả: ${r.rate_percent}% / ngưỡng ${r.threshold_percent}% - ${pText}`;
                
                const mDiv = _entryQcElement('div', 'fw-bold', mainStr);
                if (r.passed) mDiv.classList.add('text-success');
                else mDiv.classList.add('text-danger');
                li.appendChild(mDiv);
                
                const dt = _entryQcTime(r.created_at);
                const createdBy = r.created_by_name || '—';
                li.appendChild(_entryQcElement('div', 'small text-muted', `Chốt bởi ${createdBy} lúc ${dt}`));
                
                if (r.resolution) {
                    const rdt = _entryQcTime(r.resolved_at);
                    const resDiv = _entryQcElement('div', 'small mt-1');
                    resDiv.appendChild(_entryQcElement('strong', '', 'Admin duyệt: '));
                    const resolvedBy = r.resolved_by_name || '—';
                    resDiv.appendChild(document.createTextNode(`${resolvedBy} lúc ${rdt}. Lý do: ${r.resolution_reason}`));
                    li.appendChild(resDiv);
                }
                
                roundsList.appendChild(li);
            });
            roundsDiv.append(roundsHeader, roundsList);
            contentBox.appendChild(roundsDiv);
        }
        
        // 4. Ô gate
        if (data.gate) {
            if (data.gate.blocked) {
                contentBox.appendChild(_entryQcElement('div', 'alert alert-warning', data.gate.message));
            } else {
                contentBox.appendChild(_entryQcElement('div', 'alert alert-success', 'Hộp được phép chuyển bước sau.'));
            }
        }
        
        const round1 = (data.rounds || []).find(r => r.round === 1);

        // 5. Buttons (footer)
        footer.replaceChildren();
        
        const closeBtn2 = _entryQcElement('button', 'btn btn-secondary', 'Đóng');
        closeBtn2.addEventListener('click', closeOverlay);
        footer.appendChild(closeBtn2);
        
        
        if (data.entry_qc_status === 'done' && !round1) {
            const chotBtn = _entryQcElement('button', 'btn btn-primary ms-2', 'Chốt kết quả');
            chotBtn.addEventListener('click', async () => {
                if (!window.confirm(`Chốt kết quả Check nhập liệu cho hộp ${caseName}? Sau khi chốt không sửa được.`)) return;
                chotBtn.disabled = true;
                const r = await authFetch(`/api/projects/${projectId}/workflow/cases/${caseId}/entry-qc/round1`, { method: 'POST' });
                if (!r) {
                    chotBtn.disabled = false;
                    return;
                }
                const rData = await r.json().catch(() => ({}));
                if (!r.ok || rData.status !== 'ok') {
                    errorBox.textContent = _entryQcErrorText(rData, 'Lỗi khi chốt kết quả.');
                    errorBox.classList.remove('d-none');
                    chotBtn.disabled = false;
                } else {
                    await render();
                    if (typeof refreshProjectWorkflow === 'function') refreshProjectWorkflow();
                    if (typeof showSuccessToast === 'function') showSuccessToast(`Đã chốt kết quả Check nhập liệu hộp ${caseName}.`);
                }
            });
            footer.appendChild(chotBtn);
        }
        
        const waitingAdmin = round1 && round1.passed === false && !round1.resolution;
        if (waitingAdmin && !_entryQcIsAdmin()) {
            footer.appendChild(_entryQcElement('span', 'text-muted small me-auto', 'Hộp vượt ngưỡng lỗi: chờ Admin duyệt kèm lý do.'));
        }

        if (round1 && round1.passed === false && !round1.resolution && _entryQcIsAdmin()) {
            const resolveBtn = _entryQcElement('button', 'btn btn-warning ms-2', 'Duyệt kèm lý do');
            resolveBtn.addEventListener('click', async () => {
                let reason = window.prompt('Nhập lý do duyệt:');
                if (reason === null) return;
                reason = reason.trim();
                if (!reason) return;
                if (reason.length > 500) {
                    window.alert('Lý do quá dài (tối đa 500 ký tự).');
                    return;
                }
                resolveBtn.disabled = true;
                const r = await authFetch(`/api/projects/${projectId}/workflow/cases/${caseId}/entry-qc/resolve`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ reason })
                });
                if (!r) {
                    resolveBtn.disabled = false;
                    return;
                }
                const rData = await r.json().catch(() => ({}));
                if (!r.ok || rData.status !== 'ok') {
                    errorBox.textContent = _entryQcErrorText(rData, 'Lỗi khi duyệt.');
                    errorBox.classList.remove('d-none');
                    resolveBtn.disabled = false;
                } else {
                    await render();
                    if (typeof refreshProjectWorkflow === 'function') refreshProjectWorkflow();
                    if (typeof showSuccessToast === 'function') showSuccessToast(`Đã duyệt kèm lý do Check nhập liệu hộp ${caseName}.`);
                }
            });
            footer.appendChild(resolveBtn);
        }
    }
    
    content.append(header, bodyContainer, footer);
    dialog.appendChild(content);
    overlay.appendChild(dialog);
    document.body.appendChild(overlay);
    
    await render();
}
