/* global selectFileFromQueue, uploadedFilesQueue:writable, iframeCurrentIndex:writable, activeQueueFolderKey:writable, activeDocumentFolderPath:writable */

window.activeProjectId = null;
window.activeProjectWorkspace = null;

function employeeProjectStorageKey() {
    const userKey = currentUser && (currentUser.id || currentUser.username);
    return `activeEmployeeProject_${userKey || 'anonymous'}`;
}

function setEmployeeProjectSummary(message, tone = 'muted') {
    const summary = document.getElementById('employeeProjectSummary');
    if (!summary) return;
    summary.className = `small text-${tone} mt-md-4`;
    summary.textContent = message;
}

function clearEmployeeProjectQueue(message = 'Bạn chưa giữ bộ hồ sơ nào trong dự án này. Bấm "Xin hồ sơ mới" để nhận việc.') {
    uploadedFilesQueue = [];
    iframeCurrentIndex = -1;
    activeQueueFolderKey = null;
    activeDocumentFolderPath = null;
    setActiveDocumentRelativePath(null);
    saveQueueState();
    renderFileQueue();
    showEmptyPdfQueueState(message);
    const dossierPanel = document.getElementById('employeeDossierPanel');
    if (dossierPanel) dossierPanel.classList.add('d-none');
}

function applyEmployeeProjectQueue(workspace) {
    const files = Array.isArray(workspace.files) ? workspace.files : [];
    uploadedFilesQueue = files.map(file => ({
        name: file.name,
        url: file.url,
        uuid: file.uuid,
        relative_path: file.relative_path || null,
        folder_group: file.folder_group || null,
        case_id: file.case_id,
        case_name: file.case_name,
        report_unit_id: file.report_unit_id,
        report_name: file.report_name,
        project_id: workspace.project.id,
        project_name: workspace.project.name,
        template_id: workspace.project.template_id,
        template_name: workspace.project.template_name,
        temporary_view: false,
        completed: file.entered === true,
        // Bấm tệp đã nhập thì mở lại đúng bản nhập đó (như nút Xem/Sửa).
        submission_id: Number(file.submission_id) || null,
    }));
    // Preserve browser-local OCR progress/proposals when a project refresh
    // replaces the queue objects with the latest server assignment.
    if (window.EmployeeOcr && typeof window.EmployeeOcr.hydrateQueue === 'function') {
        window.EmployeeOcr.hydrateQueue();
    }
    iframeCurrentIndex = -1;
    activeQueueFolderKey = null;
    saveQueueState();
    renderFileQueue();
    if (uploadedFilesQueue.length) {
        // Tải lại / "Làm mới" (người dùng 08/12/2026): mở tệp chưa nhập đầu tiên để nhập tiếp. Mọi tệp đã nhập thì
        // mở tệp đầu; form của tệp đã nhập bị khóa (pdf_handler.js), bấm tên tệp mới mở bản đã lưu.
        const firstOpen = uploadedFilesQueue.findIndex(file => file.completed !== true);
        selectFileFromQueue(firstOpen >= 0 ? firstOpen : 0, { allowSubmissionNavigation: false });
    } else {
        showEmptyPdfQueueState('Bạn chưa giữ bộ hồ sơ nào trong dự án này. Bấm "Xin hồ sơ mới" để nhận việc.');
    }
}

async function loadEmployeeProjectWorkspace(projectId) {
    const safeProjectId = Number(projectId);
    if (!Number.isInteger(safeProjectId) || safeProjectId <= 0) return false;

    setEmployeeProjectSummary('Đang tải cấu hình và tài liệu dự án...', 'primary');
    const response = await apiCall(
        `/api/projects/${safeProjectId}/workspace`,
        { cache: 'no-store' },
        'Không thể tải dự án',
    );
    if (!response || !response.data) return false;

    if (typeof cancelEdit === 'function') cancelEdit();
    window.activeProjectId = safeProjectId;
    window.activeProjectWorkspace = response.data;
    window.activeTemplateId = response.data.project.template_id;
    localStorage.setItem(employeeProjectStorageKey(), String(safeProjectId));

    const hiddenTemplateSelect = document.getElementById('templateSelect');
    if (hiddenTemplateSelect) hiddenTemplateSelect.value = String(window.activeTemplateId);
    const templateContainer = document.getElementById('templateSelectContainer');
    if (templateContainer) templateContainer.style.setProperty('display', 'none', 'important');
    await fetchSchema();
    applyEmployeeProjectQueue(response.data);
    setEmployeeProjectSummary(
        `${response.data.project.template_name} · ${response.data.files.length} PDF được giao`,
        'success',
    );
    await loadEmployeeDossiers(safeProjectId);
    return true;
}

function formatDossierDue(value) {
    if (!value) return '';
    if (typeof formatVietnamDateTime === 'function') return formatVietnamDateTime(value);
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    const parts = {};
    new Intl.DateTimeFormat('en-GB', {
        timeZone: 'Asia/Ho_Chi_Minh', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
        hourCycle: 'h23',
    }).formatToParts(date).forEach(part => { parts[part.type] = part.value; });
    return `${parts.day}/${parts.month} ${parts.hour}:${parts.minute}`;
}

// XH4: bộ hồ sơ đang giữ trong dự án và nút Xin hồ sơ mới (nộp duyệt xong các bộ đang giữ mới xin được).
// XH6c (D13): "Bộ hồ sơ đang giữ" = chưa nộp xong hoặc chờ xác nhận cả bộ (XC1); bộ đã nộp xong vào "Lịch sử"
// (thu gọn, mỗi dòng ghi trạng thái). Máy chủ quyết định phần (item.section).
function renderEmployeeDossierItem(item) {
    const li = document.createElement('li');
    const name = document.createElement('strong');
    name.textContent = item.label || item.folder_key || '';
    const detail = document.createElement('span');
    const progress = `đã nộp ${Number(item.submitted_count || 0)}/${Number(item.document_count || 0)} PDF`;
    if (item.cover_only) {
        detail.className = 'text-danger ms-2';
        detail.textContent = 'Bộ chỉ có file bìa, chưa có PDF văn bản: chờ Admin xử lý';
    } else if (item.done) {
        detail.className = 'text-success ms-2';
        detail.textContent = item.entry_qc ? `Đã nộp xong (${progress})` : `Đã nộp xong (${progress}), chờ kiểm`;
    } else {
        detail.className = item.is_overdue ? 'text-danger ms-2' : 'text-muted ms-2';
        detail.textContent = `${progress}${item.due_at ? ` · hạn ${formatDossierDue(item.due_at)}` : ''}${item.is_overdue ? ' · quá hạn' : ''}`;
    }
    li.appendChild(name);
    li.appendChild(detail);
    renderDossierEntryQcResult(li, item);
    return li;
}

// XH10: bộ đã bị thu hồi trong 3 ngày qua (Admin thu hồi, cập nhật PDF làm bộ không còn hoặc thay PDF trong bộ).
function renderRevokedDossierNotice(item) {
    const li = document.createElement('li');
    li.className = 'text-warning-emphasis';
    const name = document.createElement('strong');
    name.textContent = item.label || item.folder_key || '';
    const detail = document.createElement('span');
    detail.className = 'ms-2';
    const when = item.ended_at ? ` lúc ${formatDossierDue(item.ended_at)}` : '';
    detail.textContent = `Đã bị thu hồi${when}: ${item.reason_label || 'Admin thu hồi'}. Bạn có thể xin bộ hồ sơ khác.`;
    li.appendChild(name);
    li.appendChild(detail);
    return li;
}

function renderEmployeeDossiers(data) {
    const panel = document.getElementById('employeeDossierPanel');
    const list = document.getElementById('employeeDossierList');
    const status = document.getElementById('employeeDossierStatus');
    const button = document.getElementById('requestDossierButton');
    const historyBox = document.getElementById('employeeDossierHistory');
    const historyList = document.getElementById('employeeDossierHistoryList');
    const historyCount = document.getElementById('employeeDossierHistoryCount');
    if (!panel || !list) return;
    panel.classList.remove('d-none');
    list.replaceChildren();
    if (historyList) historyList.replaceChildren();
    const held = Array.isArray(data.held) ? data.held : [];
    const active = held.filter(item => item.section !== 'history');
    const history = held.filter(item => item.section === 'history');
    const revoked = Array.isArray(data.revoked) ? data.revoked : [];
    revoked.forEach(item => list.appendChild(renderRevokedDossierNotice(item)));
    active.forEach(item => list.appendChild(renderEmployeeDossierItem(item)));
    if (historyList) history.forEach(item => historyList.appendChild(renderEmployeeDossierItem(item)));
    if (historyCount) historyCount.textContent = String(history.length);
    if (historyBox) historyBox.classList.toggle('d-none', history.length === 0);
    if (status) {
        if (data.blocked_reason) {
            status.textContent = data.blocked_reason;
        } else {
            status.textContent = active.length
                ? `Còn ${Number(data.available_count || 0)} bộ hồ sơ chờ nhập.`
                : `Bạn chưa giữ bộ hồ sơ nào. Còn ${Number(data.available_count || 0)} bộ chờ nhập: bấm "Xin hồ sơ mới".`;
        }
    }
    if (button) {
        button.disabled = !data.can_request;
        button.title = data.blocked_reason || 'Nhận 1 bộ hồ sơ kế tiếp (theo Năm → Hộp → Hồ sơ)';
    }
}

// XH6 (D4), XC1 (D17): kết quả Check nhập của bộ. Chốt xong, người nhập xác nhận cả bộ một lần, cho cả bộ không đạt
// (failed) và bộ đạt còn file chờ xác nhận (passed_unconfirmed): liệt kê file người kiểm đã sửa (bấm mở lại bản nhập,
// ô đã sửa được tô sáng) và nút "Xác nhận cả bộ"; xác nhận xong mọi file của bộ hoàn thành.
const DOSSIER_CONFIRM_STATES = ['failed', 'passed_unconfirmed'];

function renderDossierEntryQcResult(li, item) {
    const result = item.entry_qc;
    if (!result) return;
    const box = document.createElement('div');
    box.className = 'small ms-3';
    const summary = document.createElement('div');
    const rate = `${result.rate_percent}% (ngưỡng ${result.threshold_percent}%)`;
    if (result.state === 'passed') {
        summary.className = 'text-success';
        summary.textContent = `Check nhập: Đạt, tỷ lệ lỗi ${rate}.`;
    } else if (result.state === 'passed_unconfirmed') {
        summary.className = 'text-primary fw-bold';
        summary.textContent = `Check nhập: Đạt, tỷ lệ lỗi ${rate}. Xem lại các file người kiểm đã sửa (nếu có) rồi bấm "Xác nhận cả bộ".`;
    } else if (result.state === 'acknowledged') {
        summary.className = 'text-muted';
        summary.textContent = `Check nhập: Không đạt, tỷ lệ lỗi ${rate}. Bạn đã xác nhận cả bộ.`;
    } else {
        summary.className = 'text-danger fw-bold';
        summary.textContent = `Check nhập: Không đạt, tỷ lệ lỗi ${rate}. Xem lại các file có lỗi (ô người kiểm đã sửa được tô sáng) rồi bấm "Xác nhận cả bộ".`;
    }
    box.appendChild(summary);
    if (result.state !== 'passed') {
        const files = Array.isArray(item.error_files) ? item.error_files : [];
        files.forEach(file => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-sm btn-link text-danger p-0 me-3';
            button.textContent = `${file.name} (${Number(file.changed_field_count || 0)} ô đã sửa)`;
            button.addEventListener('click', () => openDossierErrorFile(file));
            box.appendChild(button);
        });
    }
    if (DOSSIER_CONFIRM_STATES.includes(result.state)) {
        const confirmButton = document.createElement('button');
        confirmButton.type = 'button';
        confirmButton.className = result.state === 'failed'
            ? 'btn btn-sm btn-outline-danger d-block mt-1'
            : 'btn btn-sm btn-outline-primary d-block mt-1';
        confirmButton.textContent = 'Xác nhận cả bộ';
        confirmButton.addEventListener('click', () => acknowledgeDossierEntryQc(item, confirmButton));
        box.appendChild(confirmButton);
    }
    li.appendChild(box);
}

function openDossierErrorFile(file) {
    const index = uploadedFilesQueue.findIndex(entry =>
        (file.submission_id && Number(entry.submission_id) === Number(file.submission_id))
        || (file.relative_path && entry.relative_path === file.relative_path));
    if (index < 0) {
        alert('Không tìm thấy file này trong danh sách tài liệu được giao. Bấm tải lại danh sách rồi thử lại.');
        return;
    }
    if (typeof selectFileFromQueue === 'function') selectFileFromQueue(index);
}

async function acknowledgeDossierEntryQc(item, button) {
    const projectId = Number(window.activeProjectId);
    if (!projectId) return;
    const passed = item.entry_qc && item.entry_qc.state === 'passed_unconfirmed';
    if (!window.confirm(`Xác nhận cả bộ ${item.label}`
        + (passed ? ' (Check nhập đạt)' : ' (Check nhập không đạt)')
        + '? Mọi file chờ xác nhận của bộ sẽ hoàn thành, giữ giá trị người kiểm đã sửa.')) return;
    if (button) button.disabled = true;
    const response = await apiCall(`/api/projects/${projectId}/workflow/dossiers/entry-qc/acknowledge`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ case_id: Number(item.case_id), folder_key: item.folder_key }),
    });
    if (!response) {
        if (button) button.disabled = false;
        return;
    }
    await loadEmployeeDossiers(projectId);
    const confirmed = Number((response.data && response.data.confirmed_files) || 0);
    if (typeof showSuccessToast === 'function') {
        showSuccessToast(`Đã xác nhận cả bộ ${item.label}` + (confirmed ? `: ${confirmed} file hoàn thành.` : '.'));
    }
}

async function loadEmployeeDossiers(projectId) {
    const response = await apiCall(`/api/projects/${Number(projectId)}/dossiers/request-input`, { cache: 'no-store' });
    if (!response || !response.data) return false;
    renderEmployeeDossiers(response.data);
    return true;
}

async function requestInputDossier() {
    const projectId = Number(window.activeProjectId);
    if (!projectId) return;
    const button = document.getElementById('requestDossierButton');
    if (button) button.disabled = true;
    const response = await apiCall(`/api/projects/${projectId}/dossiers/request-input`, { method: 'POST' });
    // Thành công: tải lại tài liệu được giao; bị từ chối: máy chủ đã báo lý do, vẽ lại trạng thái nút.
    const refreshed = response
        ? await loadEmployeeProjectWorkspace(projectId)
        : await loadEmployeeDossiers(projectId);
    if (!refreshed && button) button.disabled = false;
    if (response && typeof showSuccessToast === 'function') {
        showSuccessToast(`Đã nhận ${response.label || 'bộ hồ sơ mới'} (${Number(response.pdf_count || 0)} PDF).`);
    }
}

async function onEmployeeProjectSelected() {
    const select = document.getElementById('employeeProjectSelect');
    if (!select || !select.value) {
        window.activeProjectId = null;
        window.activeProjectWorkspace = null;
        clearEmployeeProjectQueue('Vui lòng chọn dự án để bắt đầu nhập.');
        return;
    }
    await loadEmployeeProjectWorkspace(select.value);
}

// U4: ô "Dự án đang nhập" chỉ liệt kê dự án còn nhập được: bỏ dự án đã khóa bàn giao
// (máy chủ đã chặn sửa, trước đây ô này vẫn mặc định mở dự án đã bàn giao).
function employeeInputProjects(projects, userId) {
    return (Array.isArray(projects) ? projects : []).filter(project =>
        Array.isArray(project.input_user_ids)
        && project.input_user_ids.map(Number).includes(Number(userId))
        && ['new', 'in_progress', 'completed'].includes(project.status)
        && !project.handover_locked_at
    );
}

// Mặc định: dự án mở lần trước nếu vẫn còn trong danh sách; nếu không thì dự án đầu tiên còn PDF chưa nhập.
function pickEmployeeProject(projects, storedProjectId) {
    const stored = projects.find(project => String(project.id) === String(storedProjectId));
    if (stored) return stored;
    const hasWork = project => Number(project.metrics?.entered_reports || 0) < Number(project.metrics?.required_reports || 0);
    return projects.find(hasWork) || projects[0];
}

async function initializeEmployeeProjectWorkspace() {
    const card = document.getElementById('employeeProjectCard');
    const select = document.getElementById('employeeProjectSelect');
    if (!select || !currentUser) return false;
    if (!currentUserCanInput()) {
        // Người chỉ kiểm tra mở màn kiểm (check_id): ẩn ô "Dự án đang nhập", trước đây kẹt "Đang tải…" (demo 09/12/2026).
        if (card) card.classList.add('d-none');
        return false;
    }

    const response = await apiCall('/api/projects/mine', { cache: 'no-store' }, 'Không thể tải danh sách dự án');
    if (!response) return false;
    const currentUserId = Number(currentUser.id);
    const memberProjects = (Array.isArray(response.data) ? response.data : []).filter(project =>
        Array.isArray(project.input_user_ids) && project.input_user_ids.map(Number).includes(currentUserId));
    const projects = employeeInputProjects(memberProjects, currentUserId);

    select.replaceChildren();
    if (!projects.length) {
        if (!memberProjects.some(project => project.handover_locked_at)) {
            if (card) card.classList.add('d-none');
            return false;
        }
        // Chỉ còn dự án đã bàn giao: nói rõ thay vì để trống màn hình.
        const message = 'Không còn dự án cần nhập: các dự án của bạn đã bàn giao.';
        if (card) card.classList.remove('d-none');
        const option = document.createElement('option');
        option.value = '';
        option.textContent = message;
        select.appendChild(option);
        select.value = '';
        window.activeProjectId = null;
        window.activeProjectWorkspace = null;
        setEmployeeProjectSummary(message, 'muted');
        clearEmployeeProjectQueue(message);
        return true;
    }

    if (card) card.classList.remove('d-none');
    projects.forEach(project => {
        const option = document.createElement('option');
        option.value = String(project.id);
        option.textContent = `${project.name} — ${project.template_name}`;
        select.appendChild(option);
    });
    const selectedProject = pickEmployeeProject(projects, localStorage.getItem(employeeProjectStorageKey()));
    select.value = String(selectedProject.id);
    return loadEmployeeProjectWorkspace(selectedProject.id);
}

async function refreshEmployeeProjectQueue() {
    if (window.activeProjectId) {
        await loadEmployeeProjectWorkspace(window.activeProjectId);
        return;
    }
    if (typeof fetchMyQueue === 'function') await fetchMyQueue(true);
}
