/* global uploadedFilesQueue:writable, iframeCurrentIndex:writable, activeQueueFolderKey:writable, activeDocumentFolderPath:writable */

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

function clearEmployeeProjectQueue(message = 'Dự án chưa có tài liệu được giao cho bạn.') {
    uploadedFilesQueue = [];
    iframeCurrentIndex = -1;
    activeQueueFolderKey = null;
    activeDocumentFolderPath = null;
    setActiveDocumentRelativePath(null);
    saveQueueState();
    renderFileQueue();
    showEmptyPdfQueueState(message);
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
        selectFileFromQueue(0, { allowSubmissionNavigation: false });
    } else {
        showEmptyPdfQueueState('Dự án chưa có tài liệu được giao cho bạn.');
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
    return true;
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
    if (!select || !currentUser || !currentUserCanInput()) return false;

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
