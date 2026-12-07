// =============================================================================
// PROJECT REPORTS & EXPORT (Số hóa All in One)
// Chuyên trách: Modal duyệt cây thư mục báo cáo, kiểm duyệt và tác vụ xuất Excel
// =============================================================================

var activeProjectReportsProjectId = null;
var activeProjectReportsView = 'review';
var activeProjectReportsFolderPath = '';
var activeProjectReportsPage = 1;

function setProjectExportStatus(message, isError = false) {
    const status = document.getElementById('projectExportStatus');
    if (!status) return;
    status.textContent = message || '';
    status.className = `small mt-2 ${isError ? 'text-danger' : 'text-muted'}`;
}

function setProjectReportsTableMessage(message) {
    const body = document.getElementById('projectReportsTableBody');
    if (!body) return;
    body.innerHTML = '';
    const row = document.createElement('tr');
    const cell = document.createElement('td');
    cell.colSpan = 7;
    cell.className = 'text-center text-muted py-4';
    cell.textContent = message;
    row.appendChild(cell);
    body.appendChild(row);
}

function projectReportEditorUrl(submissionId) {
    const params = new URLSearchParams({
        check_id: String(Number(submissionId)),
        return_to: activeProjectReportsView === 'review' ? 'project_review' : 'project_completed',
        return_project: String(activeProjectReportsProjectId),
    });
    if (activeProjectReportsFolderPath) {
        params.set('return_folder', activeProjectReportsFolderPath);
    }
    return `index.html?${params.toString()}`;
}

function updateProjectReportsUrl() {
    if (!window.history || !activeProjectReportsProjectId) return;
    const url = new URL(window.location.href);
    url.search = '';
    url.searchParams.set('project_id', String(activeProjectReportsProjectId));
    url.searchParams.set('project_view', activeProjectReportsView);
    if (activeProjectReportsFolderPath) {
        url.searchParams.set('return_folder', activeProjectReportsFolderPath);
    }
    url.hash = 'projects';
    window.history.replaceState({}, '', url);
}

function renderProjectReportPagination(pagination) {
    const container = document.getElementById('projectReportsPagination');
    if (!container) return;
    container.replaceChildren();
    const page = Number(pagination?.page || 1);
    const totalPages = Number(pagination?.total_pages || 1);
    const total = Number(pagination?.total || 0);
    const summary = document.createElement('span');
    summary.className = 'small text-muted me-2';
    summary.textContent = `${total.toLocaleString('vi-VN')} hồ sơ · Trang ${page}/${totalPages}`;
    container.appendChild(summary);
    for (const [label, nextPage, disabled] of [
        ['‹ Trước', page - 1, page <= 1],
        ['Sau ›', page + 1, page >= totalPages],
    ]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-outline-secondary';
        button.textContent = label;
        button.disabled = disabled;
        button.addEventListener('click', () => selectProjectReportsFolder(
            activeProjectReportsFolderPath,
            nextPage,
        ));
        container.appendChild(button);
    }
}

function renderProjectReportRows(items, pagination) {
    const body = document.getElementById('projectReportsTableBody');
    if (!body) return;
    body.replaceChildren();
    if (!items.length) {
        setProjectReportsTableMessage('Folder không có hồ sơ ở trạng thái này.');
        renderProjectReportPagination(pagination);
        return;
    }
    items.forEach(item => {
        const row = document.createElement('tr');
        if (item.has_errors) row.classList.add('table-danger');
        appendProjectCell(row, String(Number(item.serial_number) || ''), 'text-center fw-semibold');
        appendProjectCell(row, item.template || '');
        appendProjectCell(row, item.created_at || '', 'text-nowrap');

        const pdfCell = appendProjectCell(row, '', 'text-break');
        const pdfPath = item.pdf_relative_path || item.pdf_filename || '';
        if (pdfPath) {
            const link = document.createElement('a');
            link.href = projectReportEditorUrl(item.id);
            if (activeProjectReportsView === 'completed') link.target = '_blank';
            link.title = pdfPath;
            const icon = document.createElement('i');
            icon.className = 'fas fa-file-pdf text-danger me-1';
            link.append(icon, document.createTextNode(pdfPath));
            pdfCell.appendChild(link);
        } else {
            pdfCell.textContent = 'Không liên kết PDF';
            pdfCell.classList.add('text-muted', 'fst-italic');
        }
        appendProjectCell(row, item.creator_name || '');

        const statusCell = appendProjectCell(row, '', 'text-center');
        const badge = document.createElement('span');
        badge.className = item.status === 'completed'
            ? 'badge bg-success'
            : item.status === 'pending_input_confirmation'
                ? 'badge bg-info text-dark'
                : 'badge bg-warning text-dark';
        badge.textContent = item.status === 'completed'
            ? 'Hoàn thành'
            : item.status === 'pending_input_confirmation'
                ? 'Chờ người nhập xác nhận'
                : 'Chờ duyệt';
        statusCell.appendChild(badge);
        if (item.viewer) {
            const viewer = document.createElement('span');
            viewer.className = 'badge bg-info text-dark ms-1';
            viewer.textContent = `Đang xem: ${item.viewer.username || 'Người dùng khác'}`;
            statusCell.appendChild(viewer);
        }

        const actionCell = appendProjectCell(row, '');
        actionCell.className = 'text-nowrap';
        const openButton = document.createElement('a');
        openButton.className = 'btn btn-sm btn-outline-primary me-1';
        openButton.href = projectReportEditorUrl(item.id);
        if (activeProjectReportsView === 'completed') openButton.target = '_blank';
        openButton.innerHTML = '<i class="fas fa-search"></i> Mở';
        actionCell.appendChild(openButton);
        if (activeProjectReportsView === 'review') {
            const approveButton = document.createElement('button');
            approveButton.type = 'button';
            approveButton.className = 'btn btn-sm btn-success me-1';
            approveButton.innerHTML = '<i class="fas fa-check"></i> Xác nhận kiểm duyệt';
            approveButton.addEventListener('click', () => approveProjectSubmission(item.id));
            actionCell.appendChild(approveButton);
        } else {
            const reopenButton = document.createElement('button');
            reopenButton.type = 'button';
            reopenButton.className = 'btn btn-sm btn-outline-warning me-1';
            reopenButton.innerHTML = '<i class="fas fa-undo"></i> Về chờ duyệt';
            reopenButton.addEventListener('click', () => reopenProjectSubmission(item.id));
            actionCell.appendChild(reopenButton);
        }
        const deleteButton = document.createElement('button');
        deleteButton.type = 'button';
        deleteButton.className = 'btn btn-sm btn-outline-danger';
        deleteButton.innerHTML = '<i class="fas fa-trash"></i>';
        deleteButton.title = 'Xóa hồ sơ';
        deleteButton.addEventListener('click', () => deleteProjectSubmission(item.id));
        actionCell.appendChild(deleteButton);
        body.appendChild(row);
    });
    renderProjectReportPagination(pagination);
}

async function selectProjectReportsFolder(folderPath, page = 1) {
    if (!activeProjectReportsProjectId) return;
    activeProjectReportsFolderPath = folderPath || '';
    activeProjectReportsPage = Number(page) || 1;
    document.querySelectorAll('#projectReportsFolderTree [data-folder-path]').forEach(button => {
        button.classList.toggle('active', button.dataset.folderPath === activeProjectReportsFolderPath);
    });
    const title = document.getElementById('projectReportsFolderTitle');
    if (title) title.textContent = activeProjectReportsFolderPath || 'Tất cả folder';
    setProjectReportsTableMessage('Đang tải hồ sơ...');
    const params = new URLSearchParams({
        view: activeProjectReportsView,
        page: String(activeProjectReportsPage),
        page_size: '20',
    });
    if (activeProjectReportsFolderPath) params.set('folder_path', activeProjectReportsFolderPath);
    const response = await apiCall(
        `/api/projects/${activeProjectReportsProjectId}/submissions?${params.toString()}`,
        {cache: 'no-store'},
    );
    if (!response) return;
    const payload = response.data || {};
    activeProjectReportsPage = Number(payload.pagination?.page || 1);
    renderProjectReportRows(Array.isArray(payload.data) ? payload.data : [], payload.pagination || {});
    updateProjectReportsUrl();
}

// U2: "Hồ sơ hoàn chỉnh" và "Kiểm duyệt" gộp thành một mục menu "Xem hồ sơ đã nhập";
// hai nút trong hộp thoại chuyển giữa hồ sơ chờ kiểm duyệt và hồ sơ đã hoàn chỉnh.
function syncProjectReportsViewButtons() {
    [['projectReportsViewReview', 'review'], ['projectReportsViewCompleted', 'completed']].forEach(([id, view]) => {
        const button = document.getElementById(id);
        if (!button) return;
        const active = activeProjectReportsView === view;
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
}

function switchProjectReportsView(view) {
    if (!activeProjectReportsProjectId) return undefined;
    const target = view === 'completed' ? 'completed' : 'review';
    if (target === activeProjectReportsView) return undefined;
    return openProjectReports(activeProjectReportsProjectId, target);
}

async function openProjectReports(projectId, view, preferredFolderPath = '') {
    const projectsList = typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : [];
    const project = projectsList.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    activeProjectReportsProjectId = Number(project.id);
    activeProjectReportsView = view === 'completed' ? 'completed' : 'review';
    activeProjectReportsFolderPath = preferredFolderPath || '';
    activeProjectReportsPage = 1;
    document.getElementById('projectReportsProjectTitle').textContent = project.name;
    document.getElementById('projectReportsViewTitle').textContent = 'Xem hồ sơ đã nhập';
    syncProjectReportsViewButtons();
    const tree = document.getElementById('projectReportsFolderTree');
    tree.innerHTML = '<div class="text-center text-muted p-3">Đang tải folder...</div>';
    setProjectReportsTableMessage('Chọn một folder để xem hồ sơ.');
    bootstrap.Modal.getOrCreateInstance(document.getElementById('projectReportsModal')).show();

    const params = new URLSearchParams({view: activeProjectReportsView});
    const response = await apiCall(
        `/api/projects/${activeProjectReportsProjectId}/submission-folders?${params.toString()}`,
        {cache: 'no-store'},
    );
    if (!response) return;
    const folders = Array.isArray(response.data?.folders) ? response.data.folders.slice() : [];
    folders.sort((left, right) => String(left.folder_path || '').localeCompare(
        String(right.folder_path || ''),
        'vi',
        {sensitivity: 'base'},
    ));
    tree.replaceChildren();
    if (!folders.length) {
        const empty = document.createElement('div');
        empty.className = 'text-center text-muted p-3';
        empty.textContent = activeProjectReportsView === 'review'
            ? 'Dự án không có hồ sơ chờ kiểm duyệt. Bấm “Đã hoàn chỉnh” để xem hồ sơ đã duyệt.'
            : 'Dự án chưa có hồ sơ hoàn chỉnh.';
        tree.appendChild(empty);
        setProjectReportsTableMessage(empty.textContent);
        renderProjectReportPagination({page: 1, total_pages: 1, total: 0});
        updateProjectReportsUrl();
        return;
    }
    folders.forEach(folder => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'list-group-item list-group-item-action text-start';
        button.dataset.folderPath = folder.folder_path;
        const path = document.createElement('div');
        path.className = 'fw-semibold text-break';
        path.textContent = folder.folder_path;
        const count = document.createElement('small');
        count.className = 'text-muted';
        count.textContent = `${Number(folder.submission_count || 0).toLocaleString('vi-VN')} hồ sơ`;
        button.append(path, count);
        button.addEventListener('click', () => selectProjectReportsFolder(folder.folder_path, 1));
        tree.appendChild(button);
    });
    const selectedFolder = folders.some(folder => folder.folder_path === preferredFolderPath)
        ? preferredFolderPath
        : folders[0].folder_path;
    await selectProjectReportsFolder(selectedFolder, 1);
}

async function reloadProjectReports() {
    if (!activeProjectReportsProjectId) return;
    await openProjectReports(
        activeProjectReportsProjectId,
        activeProjectReportsView,
        activeProjectReportsFolderPath,
    );
}

async function approveProjectSubmission(submissionId) {
    const performApproval = () => apiCall(`/api/submissions/${Number(submissionId)}/toggle_check`, {
        method: 'PUT',
        headers: typeof submissionLeaseHeaders === 'function' ? submissionLeaseHeaders() : {},
    });
    const response = typeof withSubmissionViewLease === 'function'
        ? await withSubmissionViewLease(submissionId, performApproval)
        : await performApproval();
    if (!response || response.status !== 'ok') return;
    await Promise.all([
        reloadProjectReports(),
        typeof loadProjectList === 'function' ? loadProjectList() : Promise.resolve(),
    ]);
    if (typeof showSuccessToast === 'function') showSuccessToast('Đã xác nhận kiểm duyệt hồ sơ.');
}

async function reopenProjectSubmission(submissionId) {
    if (!confirm('Chuyển hồ sơ này về trạng thái Chờ duyệt?')) return;
    const response = await apiCall(`/api/submissions/${Number(submissionId)}/reopen-review`, {method: 'PUT'});
    if (!response || response.status !== 'ok') return;
    await Promise.all([
        reloadProjectReports(),
        typeof loadProjectList === 'function' ? loadProjectList() : Promise.resolve(),
    ]);
    if (typeof showSuccessToast === 'function') showSuccessToast('Đã chuyển hồ sơ về Chờ duyệt.');
}

async function deleteProjectSubmission(submissionId) {
    if (!confirm('Bạn có chắc muốn xóa hồ sơ này?')) return;
    const response = await apiCall(`/api/submissions/${Number(submissionId)}`, {method: 'DELETE'});
    if (!response) return;
    await Promise.all([
        reloadProjectReports(),
        typeof loadProjectList === 'function' ? loadProjectList() : Promise.resolve(),
    ]);
    if (typeof showSuccessToast === 'function') showSuccessToast('Đã xóa hồ sơ.');
}

// V2: một nút "Xuất Excel" thay cho "Xuất toàn bộ" + "Chỉ xuất hồ sơ đã kiểm duyệt": hộp thoại hỏi phạm vi,
// mặc định chỉ hồ sơ đã kiểm duyệt.
function chooseProjectExport(projectId) {
    const projectsList = typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : [];
    const project = projectsList.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    document.getElementById('projectExportProjectId').value = String(project.id);
    document.getElementById('projectExportModalTitle').textContent = project.name;
    document.getElementById('projectExportApproved').checked = true;
    document.getElementById('projectExportAll').checked = false;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('projectExportModal')).show();
}

function runProjectExport() {
    const projectId = Number(document.getElementById('projectExportProjectId')?.value || 0);
    if (!projectId) return undefined;
    const includePendingReview = document.getElementById('projectExportAll')?.checked === true;
    bootstrap.Modal.getInstance(document.getElementById('projectExportModal'))?.hide();
    return exportProjectReports(projectId, includePendingReview, {confirmed: true});
}

async function exportProjectReports(projectId, includePendingReview, {confirmed = false} = {}) {
    const projectsList = typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : [];
    const project = projectsList.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    const exportLabel = includePendingReview ? 'toàn bộ hồ sơ' : 'hồ sơ hoàn chỉnh';
    if (!confirmed && !confirm(`Xuất ${exportLabel} của dự án “${project.name}”?`)) return;
    const buttons = document.querySelectorAll(`[data-project-export-id="${Number(project.id)}"]`);
    buttons.forEach(button => { button.disabled = true; });
    setProjectExportStatus(`Đang khởi tạo tác vụ xuất ${exportLabel} của “${project.name}”...`);
    try {
        const params = new URLSearchParams();
        if (includePendingReview) params.set('include_pending_review', 'true');
        const createResponse = await authFetch(
            `/api/projects/${project.id}/export-jobs?${params.toString()}`,
            {method: 'POST'},
        );
        if (!createResponse) return;
        const createData = await createResponse.json().catch(() => ({}));
        if (!createResponse.ok) {
            throw new Error(formatApiErrorDetail(createData.detail || createData.message));
        }
        const jobId = createData.job?.job_id;
        if (!jobId) throw new Error('Máy chủ không trả về mã tác vụ xuất');
        const deadline = Date.now() + 60 * 60 * 1000;
        while (Date.now() < deadline) {
            await new Promise(resolve => setTimeout(resolve, 2000));
            const statusResponse = await authFetch(`/api/export-jobs/${jobId}`, {cache: 'no-store'});
            if (!statusResponse) return;
            const statusData = await statusResponse.json().catch(() => ({}));
            if (!statusResponse.ok) {
                throw new Error(formatApiErrorDetail(statusData.detail || statusData.message));
            }
            const job = statusData.job || {};
            setProjectExportStatus(job.message || 'Đang tạo file Excel...');
            if (job.state === 'error') throw new Error(job.message || 'Tác vụ xuất thất bại');
            if (job.state !== 'completed') continue;
            const downloadResponse = await authFetch(`/api/export-jobs/${jobId}/download`);
            if (!downloadResponse) return;
            if (!downloadResponse.ok) {
                const errorData = await downloadResponse.json().catch(() => ({}));
                throw new Error(formatApiErrorDetail(errorData.detail || errorData.message));
            }
            await downloadExportResponse(
                downloadResponse,
                job.filename || `DuAn_${project.id}.xlsx`,
            );
            setProjectExportStatus(
                `Đã tải ${Number(job.rows_total || 0).toLocaleString('vi-VN')} hồ sơ của “${project.name}”.`,
            );
            return;
        }
        throw new Error('Tác vụ xuất quá 60 phút chưa hoàn tất');
    } catch (error) {
        setProjectExportStatus(error.message, true);
        alert(`Lỗi xuất báo cáo: ${error.message}`);
    } finally {
        buttons.forEach(button => { button.disabled = false; });
    }
}

// Xem trước đóng gói (G1, trước đây gọi là Kế hoạch chuẩn hóa): Excel mã hồ sơ, mã văn bản, đường dẫn bàn giao QC-03/QC-04. Chỉ đọc.
async function downloadNormalizationPlan(project) {
    if (!project || !Number(project.id)) return false;
    setProjectExportStatus(`Đang lập bản xem trước đóng gói của “${project.name}”...`);
    try {
        const response = await authFetch(`/api/projects/${Number(project.id)}/normalization-plan`);
        if (!response) return false;
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(formatApiErrorDetail(errorData.detail || errorData.message));
        }
        await downloadExportResponse(response, `Xem_truoc_dong_goi_${Number(project.id)}.xlsx`);
        setProjectExportStatus(`Đã tải bản xem trước đóng gói của “${project.name}”. Xem cột "Vấn đề" để sửa trước khi đóng gói.`);
        return true;
    } catch (error) {
        setProjectExportStatus(error.message, true);
        alert(`Lỗi lập bản xem trước đóng gói: ${error.message}`);
        return false;
    }
}

// Khóa sửa hồ sơ sau bàn giao (K1): khóa cần đã đóng gói xong; mở khóa bắt buộc lý do.
async function handoverLockErrorText(response) {
    const errorData = await response.json().catch(() => ({}));
    const detail = errorData.detail;
    return (detail && detail.message) || errorData.message || formatApiErrorDetail(detail);
}

async function sendHandoverLock(project, method, body, doneMessage) {
    const response = await authFetch(`/api/projects/${Number(project.id)}/handover-lock`, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    });
    if (!response) return false;
    if (!response.ok) {
        const message = await handoverLockErrorText(response);
        setProjectExportStatus(message, true);
        alert(message);
        return false;
    }
    setProjectExportStatus(doneMessage);
    if (typeof loadProjectList === 'function') await loadProjectList();
    return true;
}

async function lockProjectHandover(project) {
    if (!project || !Number(project.id)) return false;
    if (!confirm(`Khóa bàn giao dự án “${project.name}”? Sau khi khóa, không ai sửa được hồ sơ của dự án cho tới khi Admin mở khóa.`)) return false;
    const note = prompt('Ghi chú khi khóa (ví dụ số biên bản bàn giao), có thể để trống:', '');
    if (note === null) return false;
    return sendHandoverLock(project, 'POST', { note: note.trim() || null }, `Đã khóa bàn giao dự án “${project.name}”.`);
}

async function unlockProjectHandover(project) {
    if (!project || !Number(project.id)) return false;
    const reason = prompt(`Lý do mở khóa bàn giao dự án “${project.name}” (bắt buộc):`, '');
    if (reason === null) return false;
    if (!reason.trim()) {
        alert('Cần nhập lý do mở khóa.');
        return false;
    }
    return sendHandoverLock(project, 'DELETE', { reason: reason.trim() }, `Đã mở khóa bàn giao dự án “${project.name}”.`);
}

// Đóng gói bàn giao (G2): máy chủ chép file theo kế hoạch chuẩn hóa vào thư mục bàn giao, chạy nền.
const HANDOVER_POLL_MS = 3000;

function handoverProgressText(project, job) {
    const total = Number(job.files_total) || 0;
    const done = Number(job.files_done) || 0;
    const percent = total ? Math.floor(done * 100 / total) : 0;
    return `Đang đóng gói “${project.name}”: ${done}/${total} file (${percent}%).`;
}

async function startHandoverPackage(project, { pollMs = HANDOVER_POLL_MS, maxPolls = 28800 } = {}) {
    if (!project || !Number(project.id)) return null;
    const question = `Đóng gói bàn giao dự án “${project.name}”?\n\n`
        + 'Chỉ hồ sơ không còn vấn đề trong Xem trước đóng gói được chép sang thư mục bàn giao trên máy chủ. '
        + 'Dữ liệu lớn có thể chạy nhiều giờ; chạy lại sẽ bỏ qua file đã chép đúng.';
    if (!confirm(question)) return null;
    const url = `/api/projects/${Number(project.id)}/handover-package`;
    try {
        const response = await authFetch(url, { method: 'POST' });
        if (!response) return null;
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            const message = formatApiErrorDetail(errorData.detail || errorData.message);
            // Đang có lần đóng gói khác của dự án: theo dõi lần đó thay vì báo lỗi.
            if (response.status !== 409 || !message.includes('đang được đóng gói')) throw new Error(message);
        }
        for (let poll = 0; poll < maxPolls; poll++) {
            const statusResponse = await authFetch(url, { cache: 'no-store' });
            if (!statusResponse || !statusResponse.ok) throw new Error('Không đọc được trạng thái đóng gói');
            const job = (await statusResponse.json()).data || {};
            if (job.state === 'done') {
                setProjectExportStatus(job.message);
                return job;
            }
            if (job.state === 'error') throw new Error(job.message || 'Đóng gói thất bại');
            setProjectExportStatus(handoverProgressText(project, job));
            await new Promise(resolve => setTimeout(resolve, pollMs));
        }
        throw new Error('Đóng gói vẫn đang chạy trên máy chủ; bấm Đóng gói bàn giao lần nữa để xem tiến độ.');
    } catch (error) {
        setProjectExportStatus(error.message, true);
        alert(`Lỗi đóng gói: ${error.message}`);
        return null;
    }
}

// Biên bản bàn giao (G3) của lần đóng gói xong gần nhất.
async function downloadHandoverReport(project) {
    if (!project || !Number(project.id)) return false;
    try {
        const response = await authFetch(`/api/projects/${Number(project.id)}/handover-package/report`);
        if (!response) return false;
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(formatApiErrorDetail(errorData.detail || errorData.message));
        }
        await downloadExportResponse(response, `Bien_ban_ban_giao_du_an_${Number(project.id)}.docx`);
        setProjectExportStatus(`Đã tải biên bản bàn giao của “${project.name}”.`);
        return true;
    } catch (error) {
        setProjectExportStatus(error.message, true);
        alert(`Lỗi tải biên bản: ${error.message}`);
        return false;
    }
}

async function restoreProjectManagementNavigation() {
    if (window.location.hash !== '#projects') return false;
    const params = new URLSearchParams(window.location.search);
    const projectId = Number(params.get('project_id'));
    const view = params.get('project_view');
    if (!Number.isInteger(projectId) || projectId <= 0 || !['review', 'completed'].includes(view)) {
        return false;
    }
    await openProjectReports(projectId, view, params.get('return_folder') || '');
    return true;
}
