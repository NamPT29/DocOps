/* global authFetch, formatApiErrorDetail, formatVietnamDateTime, refreshProjectWorkflow, projectWorkflowProjectId */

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

// XH5: Check nhập liệu theo bộ hồ sơ. Kết quả: passed | failed (chờ người nhập xác nhận, XH6) | acknowledged.
const ENTRY_QC_RESULT_LABELS = {
    passed: 'Đạt',
    passed_unconfirmed: 'Đạt, chờ người nhập xác nhận cả bộ',
    failed: 'Không đạt, chờ người nhập xác nhận đã xem',
    acknowledged: 'Không đạt, người nhập đã xác nhận',
};

function _entryQcApi(projectId) {
    return `/api/projects/${projectId}/workflow/dossiers/entry-qc`;
}

async function _loadEntryQcData(projectId, caseId, folderKey, body, errorBox) {
    body.replaceChildren();
    errorBox.textContent = '';
    errorBox.classList.add('d-none');

    const query = `case_id=${encodeURIComponent(caseId)}&folder_key=${encodeURIComponent(folderKey)}`;
    const res = await authFetch(`${_entryQcApi(projectId)}?${query}`);
    if (!res) return null;
    const payload = await res.json().catch(() => ({}));
    if (!res.ok || payload.status !== 'ok') {
        errorBox.textContent = _entryQcErrorText(payload, 'Lỗi khi tải dữ liệu Check nhập liệu.');
        errorBox.classList.remove('d-none');
        return null;
    }
    return payload.data;
}

/** Hộp thoại Check nhập của một bộ hồ sơ (dùng ở admin.html và tab Việc của tôi trên index.html). */
async function openEntryQc(caseId, folderKey, label) {
    const projectId = Number(projectWorkflowProjectId);
    const name = label || folderKey;

    const overlay = _entryQcElement('div', 'modal fade show');
    overlay.style.display = 'block';
    overlay.style.backgroundColor = 'rgba(0,0,0,0.5)';

    const dialog = _entryQcElement('div', 'modal-dialog modal-dialog-scrollable modal-lg');
    const content = _entryQcElement('div', 'modal-content');

    const header = _entryQcElement('div', 'modal-header bg-info text-white');
    const title = _entryQcElement('h5', 'modal-title', `Check nhập liệu: ${name}`);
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
        const data = await _loadEntryQcData(projectId, caseId, folderKey, contentBox, errorBox);
        if (!data) return;

        // 1. Tiến độ kiểm của bộ (XC1: file chờ người nhập xác nhận cũng là đã kiểm)
        const statusDiv = _entryQcElement('div', 'mb-3');
        statusDiv.appendChild(_entryQcElement('strong', '', 'Đã kiểm: '));
        statusDiv.appendChild(document.createTextNode(
            `${Number(data.documents_approved || 0)}/${Number(data.documents_total || 0)} PDF văn bản`
            + (data.review_done ? ' (kiểm xong)' : '')));
        contentBox.appendChild(statusDiv);

        // 2. Số liệu hiện tại (live)
        const liveDiv = _entryQcElement('div', 'card mb-3');
        const liveHeader = _entryQcElement('div', 'card-header fw-bold', 'Số liệu hiện tại');
        const liveBody = _entryQcElement('div', 'card-body');
        if (!data.live) {
            liveBody.appendChild(_entryQcElement('div', 'text-muted fst-italic', 'Chưa có phiếu nào được kiểm.'));
        } else {
            const l = data.live;
            liveBody.appendChild(_entryQcElement('div', '', `Phiếu đã kiểm ${l.reports_assessed}/${l.reports_total}; Phiếu lỗi ${l.error_reports}`));
            liveBody.appendChild(_entryQcElement('div', '', `Trường lỗi ${l.error_fields}/${l.total_fields}`));
            const predictStr = l.would_pass ? 'Dự kiến: Đạt' : 'Dự kiến: Không đạt';
            const rateDiv = _entryQcElement('div', 'fw-bold mt-2',
                `Tỷ lệ lỗi ${l.rate_percent}% (ngưỡng ${l.threshold_percent}%) -> ${predictStr}`);
            rateDiv.classList.add(l.would_pass ? 'text-success' : 'text-danger');
            liveBody.appendChild(rateDiv);
        }
        liveDiv.append(liveHeader, liveBody);
        contentBox.appendChild(liveDiv);

        // 3. Kết quả đã chốt (một vòng)
        const r = data.result;
        if (r) {
            const resultDiv = _entryQcElement('div', 'card mb-3');
            const resultHeader = _entryQcElement('div', 'card-header fw-bold', 'Kết quả đã chốt');
            const resultBody = _entryQcElement('div', 'card-body');
            const stateText = ENTRY_QC_RESULT_LABELS[r.state] || (r.passed ? 'Đạt' : 'Không đạt');
            const mainDiv = _entryQcElement('div', 'fw-bold',
                `Kết quả: ${r.rate_percent}% / ngưỡng ${r.threshold_percent}% - ${stateText}`);
            mainDiv.classList.add(r.passed ? 'text-success' : 'text-danger');
            resultBody.appendChild(mainDiv);
            resultBody.appendChild(_entryQcElement('div', 'small text-muted',
                `Chốt bởi ${r.created_by_name || '—'} lúc ${_entryQcTime(r.created_at)}`));
            if (r.acknowledged_at) {
                resultBody.appendChild(_entryQcElement('div', 'small text-muted',
                    `Người nhập xác nhận: ${r.acknowledged_by_name || '—'} lúc ${_entryQcTime(r.acknowledged_at)}`));
            }
            resultDiv.append(resultHeader, resultBody);
            contentBox.appendChild(resultDiv);
        } else if (data.blocked_reason) {
            contentBox.appendChild(_entryQcElement('div', 'alert alert-warning', data.blocked_reason));
        }

        // 4. Nút
        footer.replaceChildren();
        const closeBtn2 = _entryQcElement('button', 'btn btn-secondary', 'Đóng');
        closeBtn2.addEventListener('click', closeOverlay);
        footer.appendChild(closeBtn2);

        if (data.can_finalize) {
            const chotBtn = _entryQcElement('button', 'btn btn-primary ms-2', 'Chốt kết quả');
            chotBtn.addEventListener('click', async () => {
                if (!window.confirm(`Chốt kết quả Check nhập liệu cho ${name}? Sau khi chốt không sửa được.`)) return;
                chotBtn.disabled = true;
                const res = await authFetch(`${_entryQcApi(projectId)}/finalize`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ case_id: Number(caseId), folder_key: folderKey }),
                });
                if (!res) {
                    chotBtn.disabled = false;
                    return;
                }
                const rData = await res.json().catch(() => ({}));
                if (!res.ok || rData.status !== 'ok') {
                    errorBox.textContent = _entryQcErrorText(rData, 'Lỗi khi chốt kết quả.');
                    errorBox.classList.remove('d-none');
                    chotBtn.disabled = false;
                } else {
                    await render();
                    if (typeof refreshProjectWorkflow === 'function') refreshProjectWorkflow();
                    if (typeof showSuccessToast === 'function') showSuccessToast(`Đã chốt kết quả Check nhập liệu ${name}.`);
                }
            });
            footer.appendChild(chotBtn);
        }

        // XH6b (D11): bộ đã chốt bị khóa sửa; Admin mở lại (bắt buộc lý do), bộ phải chốt lại.
        if (data.can_reopen) {
            const reopenBtn = _entryQcElement('button', 'btn btn-outline-danger ms-2', 'Mở lại bộ');
            reopenBtn.addEventListener('click', async () => {
                const answer = window.prompt(
                    `Lý do mở lại ${name} (bắt buộc). Kết quả đã chốt sẽ mất hiệu lực, bộ phải chốt lại:`, '');
                if (answer === null) return;
                const reason = answer.trim();
                if (!reason) {
                    window.alert('Cần nhập lý do mở lại bộ.');
                    return;
                }
                reopenBtn.disabled = true;
                const res = await authFetch(`${_entryQcApi(projectId)}/reopen`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ case_id: Number(caseId), folder_key: folderKey, reason }),
                });
                if (!res) {
                    reopenBtn.disabled = false;
                    return;
                }
                const rData = await res.json().catch(() => ({}));
                if (!res.ok || rData.status !== 'ok') {
                    errorBox.textContent = _entryQcErrorText(rData, 'Lỗi khi mở lại bộ.');
                    errorBox.classList.remove('d-none');
                    reopenBtn.disabled = false;
                } else {
                    await render();
                    if (typeof refreshProjectWorkflow === 'function') refreshProjectWorkflow();
                    if (typeof showSuccessToast === 'function') showSuccessToast(`Đã mở lại ${name}; bộ cần chốt lại.`);
                }
            });
            footer.appendChild(reopenBtn);
        }
    }

    content.append(header, bodyContainer, footer);
    dialog.appendChild(content);
    overlay.appendChild(dialog);
    document.body.appendChild(overlay);

    await render();
}
