/* global activeProjectReportsProjectId:writable, activeProjectReportsFolderPath:writable */

// =============================================================================
// PROJECT MANAGEMENT CORE CONTROLLER (Số hóa All in One)
// Chuyên trách: Danh sách dự án, phân công nhân sự, quản lý tài nguyên và xóa dự án
// =============================================================================

var projectManagementLoaded = false;
var projectManagementUsers = [];
var projectManagementProjects = [];

const PROJECT_STATUS_LABELS = {
    new: 'Mới',
    in_progress: 'Đang tiến hành',
    completed: 'Hoàn thành',
    overdue: 'Quá hạn',
};
const PROJECT_STATUS_CLASSES = {
    new: 'text-secondary',
    in_progress: 'text-warning',
    completed: 'text-success',
    overdue: 'text-danger',
};

function appendProjectCell(row, text, className = '') {
    const cell = document.createElement('td');
    cell.className = className;
    cell.textContent = text;
    row.appendChild(cell);
    return cell;
}

function projectUserLabel(user) {
    if (user.role === 'admin') return `${user.username} (Admin)`;
    return user.account_type === 'ctv' ? `${user.username} (CTV)` : user.username;
}

function projectReviewerCandidates(users) {
    return users.filter(user => user.role === 'admin' || user.account_type !== 'ctv');
}

function formatVietnamDateTime(isoString) {
    if (!isoString) return '';
    try {
        const date = new Date(isoString);
        if (isNaN(date.getTime())) return String(isoString);
        const parts = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Asia/Ho_Chi_Minh',
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            hour12: false,
        }).formatToParts(date);
        const values = Object.fromEntries(parts.map(p => [p.type, p.value]));
        return `${values.year}-${values.month}-${values.day} ${values.hour}:${values.minute}`;
    } catch {
        return String(isoString).substring(0, 16).replace('T', ' ');
    }
}
if (typeof window !== 'undefined') {
    window.formatVietnamDateTime = formatVietnamDateTime;
}

function renderProjectUserOptions(containerId, users, roleName) {
    const container = document.getElementById(containerId);
    if (!container) return;
    container.replaceChildren();
    if (!users.length) {
        const empty = document.createElement('span');
        empty.className = 'text-muted';
        empty.textContent = 'Không có tài khoản phù hợp.';
        container.appendChild(empty);
        return;
    }
    users.forEach(user => {
        const wrapper = document.createElement('div');
        wrapper.className = 'form-check';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.className = `form-check-input project-${roleName}-user`;
        input.value = String(Number(user.id));
        input.id = `project-${roleName}-user-${Number(user.id)}`;
        const label = document.createElement('label');
        label.className = 'form-check-label';
        label.htmlFor = input.id;
        label.textContent = projectUserLabel(user);
        wrapper.append(input, label);
        container.appendChild(wrapper);
    });
}

async function loadProjectFormOptions() {
    const [templateData, userData] = await Promise.all([
        apiCall('/api/templates'),
        apiCall('/api/users'),
    ]);
    if (templateData) {
        const select = document.getElementById('projectTemplateSelect');
        if (select) {
            select.replaceChildren();
            const placeholder = document.createElement('option');
            placeholder.value = '';
            placeholder.textContent = '-- Chọn biểu mẫu --';
            select.appendChild(placeholder);
            templateData.data.forEach(template => {
                const option = document.createElement('option');
                option.value = String(Number(template.id));
                option.textContent = template.name;
                select.appendChild(option);
            });
        }
    }
    if (userData) {
        const users = Array.isArray(userData.data) ? userData.data : [];
        projectManagementUsers = users;
        // BA 3.3: every account type may enter data, admins included.
        renderProjectUserOptions('projectInputUsers', users, 'input');
        renderProjectUserOptions('projectReviewerUsers', projectReviewerCandidates(users), 'reviewer');
    }
}

async function updateProjectStatus(project, status, select) {
    const previousStatus = project.status;
    try {
        const response = await apiCall(`/api/projects/${Number(project.id)}/status`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({status}),
        });
        if (!response) throw new Error('Không thể cập nhật trạng thái dự án.');
        project.status = response.data?.status || status;
        select.className = `form-select form-select-sm ${PROJECT_STATUS_CLASSES[project.status] || ''}`.trim();
        if (typeof showSuccessToast === 'function') showSuccessToast(`Đã đổi trạng thái dự án “${project.name}” thành ${PROJECT_STATUS_LABELS[project.status] || project.status}.`);
    } catch (error) {
        project.status = previousStatus;
        select.value = previousStatus;
        throw error;
    }
}

async function loadProjectList() {
    const body = document.getElementById('projectListBody');
    if (body) body.innerHTML = `
        <tr class="skeleton-table-row">
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
        </tr>
        <tr class="skeleton-table-row">
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div><div class="skeleton-loader skeleton-text short mt-1"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
        </tr>`;
    const data = await apiCall('/api/projects', { cache: 'no-store' });
    if (!data || !body) return;
    projectManagementProjects = Array.isArray(data.data) ? data.data : [];
    body.replaceChildren();
    if (!projectManagementProjects.length) {
        body.innerHTML = '<tr><td colspan="4" class="text-center text-muted">Chưa có dự án.</td></tr>';
        return;
    }
    projectManagementProjects.forEach(project => {
        const metrics = project.metrics || {};
        const row = document.createElement('tr');
        const nameCell = appendProjectCell(row, '');
        const strong = document.createElement('strong');
        strong.textContent = project.name;
        const detail = document.createElement('div');
        detail.className = 'small text-muted mt-1';
        detail.textContent = project.template_name;
        const chevron = document.createElement('i');
        chevron.className = 'fas fa-chevron-right admin-project-chevron me-2';
        nameCell.append(chevron, strong);
        if (project.handover_locked_at) {
            // K1: dự án đã khóa bàn giao, không sửa được hồ sơ.
            const badge = document.createElement('span');
            badge.className = 'badge bg-secondary ms-2';
            badge.dataset.handoverLocked = 'true';
            badge.textContent = 'Đã bàn giao';
            nameCell.append(badge);
        }
        nameCell.append(detail);
        const assignmentCell = appendProjectCell(row, '');
        assignmentCell.className = 'admin-project-metrics';
        assignmentCell.innerHTML = `<div><span>Nhập</span><strong>${Number(metrics.input_assigned_dossiers || 0)}/${Number(metrics.total_dossiers || 0)}</strong></div><div><span>Kiểm</span><strong>${Number(metrics.reviewer_assigned_dossiers || 0)}/${Number(metrics.total_dossiers || 0)}</strong></div>`;
        assignmentCell.title = 'Số bộ hồ sơ đã giao / tổng số bộ hồ sơ';
        const progressCell = appendProjectCell(row, '');
        progressCell.className = 'admin-project-metrics';
        progressCell.innerHTML = `<div><span>Nhập</span><strong>${metrics.entered_reports || 0}/${metrics.required_reports || 0}</strong></div><div><span>Duyệt</span><strong>${metrics.approved_reports || 0}/${metrics.entered_reports || 0}</strong></div><div class="text-muted"><span>PDF</span><strong>${metrics.total_pdfs || 0}</strong>${metrics.error_pdfs ? ` · lỗi ${metrics.error_pdfs}` : ''}</div>`;
        const statusCell = appendProjectCell(row, '');
        const statusSelect = document.createElement('select');
        statusSelect.className = `form-select form-select-sm ${PROJECT_STATUS_CLASSES[project.status] || ''}`.trim();
        Object.entries(PROJECT_STATUS_LABELS).forEach(([value, label]) => {
            const option = document.createElement('option');
            option.value = value;
            option.textContent = label;
            option.selected = project.status === value;
            statusSelect.appendChild(option);
        });
        statusSelect.addEventListener('change', async () => {
            try {
                await updateProjectStatus(project, statusSelect.value, statusSelect);
            } catch (error) {
                statusSelect.value = project.status;
                if (typeof setProjectUploadStatus === 'function') {
                    setProjectUploadStatus(error.message || 'Không thể cập nhật trạng thái.', 'danger');
                }
            }
        });
        statusCell.appendChild(statusSelect);
        // V2 (người dùng duyệt 05/12/2026): bỏ cột Thao tác; bấm vào dòng dự án mở khung việc ngay dưới dòng.
        statusSelect.addEventListener('click', event => event.stopPropagation());
        row.className = 'admin-project-row';
        row.dataset.projectId = String(project.id);
        row.tabIndex = 0;
        row.setAttribute('role', 'button');
        row.setAttribute('aria-label', `Mở các việc của dự án ${project.name}`);
        const detailRow = buildProjectDetailRow(project);
        const toggle = () => toggleProjectDetail(project.id);
        row.addEventListener('click', toggle);
        row.addEventListener('keydown', event => {
            if (event.target !== row || (event.key !== 'Enter' && event.key !== ' ')) return;
            event.preventDefault();
            toggle();
        });
        body.appendChild(row);
        body.appendChild(detailRow);
        setProjectDetailOpen(row, detailRow, Number(project.id) === Number(openProjectDetailId));
    });
}

// Dự án đang mở khung việc; giữ nguyên khi danh sách tải lại (sau khi lưu, tải PDF...).
var openProjectDetailId = null;

function setProjectDetailOpen(row, detail, open) {
    detail.classList.toggle('d-none', !open);
    row.classList.toggle('admin-project-row-open', open);
    row.setAttribute('aria-expanded', open ? 'true' : 'false');
    const chevron = row.querySelector ? row.querySelector('.admin-project-chevron') : null;
    if (chevron) chevron.className = `fas ${open ? 'fa-chevron-down' : 'fa-chevron-right'} admin-project-chevron me-2`;
}

function toggleProjectDetail(projectId) {
    openProjectDetailId = Number(openProjectDetailId) === Number(projectId) ? null : Number(projectId);
    const body = document.getElementById('projectListBody');
    Array.from(body?.children || []).forEach(child => {
        if (child.className.split(' ').includes('admin-project-row')) {
            const detail = child.nextElementSibling || null;
            if (detail) setProjectDetailOpen(child, detail, Number(child.dataset.projectId) === openProjectDetailId);
        }
    });
}

// Các việc của một dự án, xếp theo thứ tự làm (chuẩn bị -> làm việc -> bàn giao -> khác).
// Gộp so với menu cũ 14 mục: "Thêm / cập nhật PDF" + "Quản lý / xóa PDF" -> "PDF của dự án";
// "Người tham gia" vào "Cài đặt dự án"; "Xuất toàn bộ" + "Chỉ xuất hồ sơ đã kiểm duyệt" -> "Xuất Excel" (hỏi phạm vi).
function projectDetailGroups(project) {
    return [
        {title: '1. Chuẩn bị', actions: [
            {label: 'PDF của dự án', hint: 'Tải thêm, xem, xóa PDF', icon: 'fa-file-pdf',
                handler: () => openProjectAssets(project.id)},
            {label: 'Quét OCR cả dự án', hint: 'Đọc trước mọi PDF chưa nhập', icon: 'fa-robot',
                handler: () => startProjectOcrScan(project)},
            {label: 'Cài đặt dự án', hint: 'Mã cơ quan, người tham gia', icon: 'fa-sliders',
                handler: () => openProjectPolicy(project.id)},
            // MG1: đóng gói không cần mục lục nên bỏ mục "Mục lục hồ sơ" khỏi việc của dự án.
            {label: 'Cập nhật biểu mẫu', hint: 'Nhận cột mới thêm ở cuối biểu mẫu', icon: 'fa-table-columns',
                handler: () => refreshProjectTemplate(project)},
        ]},
        {title: '2. Làm việc', actions: [
            {label: 'Quy trình số hóa', hint: 'Bật bước, giao hồ sơ, check nhập, chuyển bước', icon: 'fa-diagram-project',
                handler: () => openProjectWorkflow(project.id)},
            {label: 'Xem hồ sơ đã nhập', hint: 'Chờ kiểm duyệt, đã hoàn chỉnh', icon: 'fa-folder-open',
                handler: () => openProjectReports(project.id, 'review')},
        ]},
        {title: '3. Bàn giao', actions: [
            {label: 'Xem trước đóng gói (Excel)', hint: 'Kiểm mã hồ sơ trước khi đóng gói', icon: 'fa-list-check',
                handler: () => downloadNormalizationPlan(project), trackExport: true},
            {label: 'Đóng gói bàn giao', hint: 'Thư mục bàn giao, metadata, mã kiểm tra', icon: 'fa-box',
                handler: () => startHandoverPackage(project), trackExport: true},
            {label: 'Tải biên bản bàn giao', hint: 'File Word', icon: 'fa-file-signature',
                handler: () => downloadHandoverReport(project), trackExport: true},
            project.handover_locked_at
                ? {label: 'Mở khóa bàn giao', hint: 'Cho sửa lại hồ sơ', icon: 'fa-lock-open',
                    handler: () => unlockProjectHandover(project)}
                : {label: 'Khóa bàn giao', hint: 'Không cho sửa sau bàn giao', icon: 'fa-lock',
                    handler: () => lockProjectHandover(project)},
        ]},
        {title: 'Khác', actions: [
            {label: 'Xuất Excel', hint: 'Dữ liệu nhập theo biểu mẫu', icon: 'fa-file-excel',
                handler: () => chooseProjectExport(project.id), trackExport: true},
            {label: 'Xóa dự án', hint: 'Xóa vĩnh viễn', icon: 'fa-trash', danger: true,
                handler: () => deleteProject(project)},
        ]},
    ];
}

function buildProjectDetailRow(project) {
    const detail = document.createElement('tr');
    detail.className = 'admin-project-detail';
    detail.dataset.projectId = String(project.id);
    const cell = document.createElement('td');
    cell.colSpan = 4;
    const grid = document.createElement('div');
    grid.className = 'admin-project-detail-grid';
    projectDetailGroups(project).forEach(group => {
        const section = document.createElement('section');
        section.className = 'admin-project-detail-group';
        const heading = document.createElement('h6');
        heading.textContent = group.title;
        section.appendChild(heading);
        group.actions.forEach(action => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `admin-project-action${action.danger ? ' admin-project-action-danger' : ''}`;
            const icon = document.createElement('i');
            icon.className = `fas ${action.icon}`;
            const text = document.createElement('span');
            const label = document.createElement('strong');
            label.textContent = action.label;
            const hint = document.createElement('small');
            hint.textContent = action.hint;
            text.append(label, hint);
            button.append(icon, text);
            button.addEventListener('click', action.handler);
            if (action.trackExport) button.dataset.projectExportId = String(project.id);
            section.appendChild(button);
        });
        grid.appendChild(section);
    });
    cell.appendChild(grid);
    detail.appendChild(cell);
    return detail;
}

async function deleteProject(project) {
    if (!project || !Number(project.id)) return;
    const warning = (
        `Xóa vĩnh viễn dự án “${project.name}”?\n\n`
        + 'Toàn bộ folder, PDF, báo cáo đã lưu, phân công và công việc kiểm duyệt '
        + 'của dự án sẽ bị xóa. Thao tác này không thể hoàn tác.'
    );
    if (!confirm(warning)) return;
    const typedName = prompt(`Nhập chính xác tên dự án để xác nhận:\n${project.name}`);
    if (typedName === null) return;
    if (typedName.trim() !== String(project.name || '').trim()) {
        alert('Tên dự án không khớp. Hệ thống chưa xóa dữ liệu.');
        return;
    }

    const response = await apiCall(`/api/projects/${Number(project.id)}`, {
        method: 'DELETE',
    });
    if (!response) return;

    if (typeof getProjectUploadResumeState === 'function') {
        const resume = getProjectUploadResumeState();
        if (resume && Number(resume.project_id) === Number(project.id)) {
            clearProjectUploadResumeState();
        }
    }
    if (typeof projectUpdateTargetId !== 'undefined' && Number(projectUpdateTargetId) === Number(project.id)) {
        cancelProjectFolderUpdate();
    }
    if (typeof activeProjectReportsProjectId !== 'undefined' && Number(activeProjectReportsProjectId) === Number(project.id)) {
        bootstrap.Modal.getInstance(document.getElementById('projectReportsModal'))?.hide();
        activeProjectReportsProjectId = null;
        activeProjectReportsFolderPath = '';
        const url = new URL(window.location.href);
        url.search = '';
        url.hash = 'projects';
        window.history.replaceState({}, '', url);
    }

    const deleted = response.data?.deleted || {};
    alert(
        `Đã xóa dự án “${project.name}”: `
        + `${Number(deleted.assets || 0)} PDF, `
        + `${Number(deleted.submissions || 0)} báo cáo và `
        + `${Number(deleted.submission_review_assignments || 0)} việc kiểm duyệt.`,
    );
    await loadProjectList();
}

function renderProjectMemberEditor(containerId, users, selectedUserIds, className, reportStats = null) {
    const container = document.getElementById(containerId);
    if (!container) return;
    const selected = new Set((selectedUserIds || []).map(Number));
    const showReportStats = Array.isArray(reportStats);
    const statsByUser = new Map(
        (Array.isArray(reportStats) ? reportStats : [])
            .map(item => [Number(item.user_id), item]),
    );
    container.replaceChildren();
    if (!users.length) {
        const empty = document.createElement('span');
        empty.className = 'text-muted';
        empty.textContent = 'Không có tài khoản phù hợp.';
        container.appendChild(empty);
        return;
    }
    users.forEach(user => {
        const wrapper = document.createElement('div');
        wrapper.className = 'form-check';
        const input = document.createElement('input');
        input.type = 'checkbox';
        input.className = `form-check-input ${className}`;
        input.value = String(Number(user.id));
        input.id = `${className}-${Number(user.id)}`;
        input.checked = selected.has(Number(user.id));
        const label = document.createElement('label');
        label.className = 'form-check-label';
        label.htmlFor = input.id;
        const name = document.createElement('span');
        name.textContent = projectUserLabel(user);
        label.appendChild(name);
        if (showReportStats) {
            const stats = statsByUser.get(Number(user.id)) || {};
            const details = document.createElement('small');
            details.className = 'd-block text-muted';
            details.textContent = [
                `Lỗi ${Number(stats.error_reports || 0)}`,
                `Chờ duyệt ${Number(stats.pending_review_reports || 0)}`,
                `Tổng ${Number(stats.total_reports || 0)}`,
            ].join(' / ');
            label.appendChild(details);
        }
        wrapper.append(input, label);
        container.appendChild(wrapper);
    });
}

function fillProjectMembersEditor(project) {
    document.getElementById('projectMembersProjectId').value = String(project.id);
    renderProjectMemberEditor(
        'projectMembersInputList',
        projectManagementUsers,
        project.input_user_ids,
        'project-member-input',
        project.member_report_stats,
    );
    renderProjectMemberEditor(
        'projectMembersReviewerList',
        projectReviewerCandidates(projectManagementUsers),
        project.reviewer_user_ids,
        'project-member-reviewer',
    );
}

function checkedMemberEditorIds(className) {
    return Array.from(document.querySelectorAll(`.${className}:checked`))
        .map(input => Number(input.value))
        .filter(Number.isInteger);
}

async function saveProjectMembers() {
    const projectId = Number(document.getElementById('projectMembersProjectId')?.value || 0);
    if (!projectId) return;
    if (!confirm('Lưu danh sách người tham gia? Người bị bỏ khỏi nhóm sẽ trả lại các bộ hồ sơ đang giữ ở nhóm đó (bộ về "chưa giao"); hệ thống không tự chia lại.')) return;
    const button = document.getElementById('saveProjectMembersButton');
    if (button) button.disabled = true;
    try {
        const response = await apiCall(`/api/projects/${projectId}/members`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                input_user_ids: checkedMemberEditorIds('project-member-input'),
                reviewer_user_ids: checkedMemberEditorIds('project-member-reviewer'),
            }),
        });
        if (!response) return;
        const result = response.data || {};
        const released = Number(result.input_dossiers_released || 0) + Number(result.reviewer_dossiers_released || 0);
        alert(released
            ? `Đã lưu người tham gia. ${Number(result.input_dossiers_released || 0)} bộ hồ sơ về "chưa giao người nhập", `
              + `${Number(result.reviewer_dossiers_released || 0)} bộ về "chưa giao người kiểm tra": giao lại ở Quy trình số hóa → tab Hồ sơ chờ giao.`
            : 'Đã lưu người tham gia.');
        await loadProjectList();
        // Hộp thoại Cài đặt dự án vẫn mở: vẽ lại danh sách theo dữ liệu mới.
        const saved = projectManagementProjects.find(item => Number(item.id) === projectId);
        if (saved) fillProjectMembersEditor(saved);
    } finally {
        if (button) button.disabled = false;
    }
}

function formatProjectAssetSize(byteSize) {
    const size = Number(byteSize || 0);
    if (size < 1024) return `${size} B`;
    if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
    return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

async function openProjectAssets(projectId) {
    const project = projectManagementProjects.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    document.getElementById('projectAssetsProjectId').value = String(project.id);
    document.getElementById('projectAssetsModalTitle').textContent = project.name;
    const body = document.getElementById('projectAssetsTableBody');
    body.innerHTML = `
        <tr class="skeleton-table-row">
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
        </tr>
        <tr class="skeleton-table-row">
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
            <td><div class="skeleton-loader skeleton-text"></div></td>
        </tr>`;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('projectAssetsModal')).show();
    const response = await apiCall(`/api/projects/${project.id}/assets`, { cache: 'no-store' });
    if (!response) return;
    body.replaceChildren();
    if (!response.data.length) {
        body.innerHTML = '<tr><td colspan="6" class="text-center text-muted">Dự án chưa có PDF hoạt động.</td></tr>';
        return;
    }
    response.data.forEach(asset => {
        const row = document.createElement('tr');
        appendProjectCell(row, asset.relative_path, 'text-break');
        appendProjectCell(row, asset.case_name || '');
        appendProjectCell(row, asset.report_name || '');
        appendProjectCell(row, formatProjectAssetSize(asset.byte_size));
        appendProjectCell(row, String(asset.submission_count || 0));
        const actionCell = appendProjectCell(row, '');
        const deleteButton = document.createElement('button');
        deleteButton.type = 'button';
        deleteButton.className = 'btn btn-sm btn-danger';
        deleteButton.innerHTML = '<i class="fas fa-trash"></i> Xóa PDF';
        deleteButton.disabled = Number(asset.submission_count || 0) > 0;
        deleteButton.title = deleteButton.disabled
            ? 'PDF đã có dữ liệu nhập nên không thể xóa'
            : 'Xóa cứng PDF lỗi khỏi dự án';
        deleteButton.addEventListener('click', () => deleteProjectAsset(project.id, asset.id, asset.relative_path));
        actionCell.appendChild(deleteButton);
        body.appendChild(row);
    });
}

// V2: "PDF của dự án" gộp "Thêm / cập nhật PDF" và "Quản lý / xóa PDF": nút tải thêm trong hộp thoại.
function startProjectAssetsUpload() {
    const projectId = Number(document.getElementById('projectAssetsProjectId')?.value || 0);
    if (!projectId) return;
    bootstrap.Modal.getInstance(document.getElementById('projectAssetsModal'))?.hide();
    prepareProjectFolderUpdate(projectId);
}

async function deleteProjectAsset(projectId, assetId, relativePath) {
    if (!confirm(`Xóa cứng PDF “${relativePath}”? File chỉ xuất hiện lại khi admin chọn lại folder và cập nhật dự án.`)) return;
    const response = await apiCall(`/api/projects/${Number(projectId)}/assets/${Number(assetId)}`, {
        method: 'DELETE',
    });
    if (!response) return;
    alert('Đã xóa PDF và lưu nhật ký thao tác.');
    await openProjectAssets(projectId);
    await loadProjectList();
}

async function initializeProjectManagement() {
    if (!projectManagementLoaded) {
        projectManagementLoaded = true;
        await loadProjectFormOptions();
        if (typeof syncProjectReportMode === 'function') syncProjectReportMode();
    }
    await loadProjectList();
}

function checkedProjectUserIds(className) {
    return Array.from(document.querySelectorAll(`.${className}:checked`))
        .map(input => Number(input.value))
        .filter(Number.isInteger);
}

var activeActionNeededProjectId = null;
// Mở từ thẻ "Bộ hồ sơ quá hạn" (Thống kê): chỉ hiện việc quá hạn chưa xong.
var activeActionNeededOverdueOnly = false;
var activeCaseRevokeItem = null;
const ACTION_NEEDED_ROLE_LABELS = { input: 'Người nhập', reviewer: 'Người kiểm tra' };

function actionNeededMessageRow(bodyEl, text) {
    bodyEl.replaceChildren();
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 7;
    td.className = 'text-center text-muted';
    td.textContent = text;
    tr.appendChild(td);
    bodyEl.appendChild(tr);
}

// XH3: "Hồ sơ cần xử lý": bộ hồ sơ quá hạn mà chưa xong, hoặc người giữ bị khóa / CTV hết hạn (cả hai vai trò).
async function openActionNeededDossiers(projectId = null, options = {}) {
    activeActionNeededProjectId = projectId ? Number(projectId) : null;
    activeActionNeededOverdueOnly = Boolean(options && options.overdueOnly);
    const modalEl = document.getElementById('actionNeededDossiersModal');
    if (!modalEl) return;
    const bodyEl = document.getElementById('actionNeededDossiersBody');
    if (bodyEl) actionNeededMessageRow(bodyEl, 'Đang tải dữ liệu...');
    bootstrap.Modal.getOrCreateInstance(modalEl).show();

    const url = activeActionNeededProjectId
        ? `/api/projects/action-needed-dossiers?project_id=${activeActionNeededProjectId}`
        : '/api/projects/action-needed-dossiers';
    const response = await apiCall(url, { cache: 'no-store' });
    if (!response || !response.data) return;
    const items = activeActionNeededOverdueOnly ? response.data.filter(item => item.is_overdue) : response.data;
    renderActionNeededDossiers(items, { overdueOnly: activeActionNeededOverdueOnly });
}

function renderActionNeededDossiers(items, options = {}) {
    const overdueOnly = Boolean(options && options.overdueOnly);
    const summaryEl = document.getElementById('actionNeededDossiersSummary');
    const bodyEl = document.getElementById('actionNeededDossiersBody');
    if (!bodyEl) return;
    if (summaryEl) {
        if (overdueOnly) {
            summaryEl.textContent = items.length === 0
                ? 'Hiện không có bộ hồ sơ nào quá hạn.'
                : `Có ${items.length} việc quá hạn chưa xong (người nhập chưa nộp xong hoặc người kiểm chưa chốt Check nhập; bộ quá hạn ở cả hai vai hiện hai dòng).`;
        } else {
            summaryEl.textContent = items.length === 0
                ? 'Hiện không có bộ hồ sơ nào cần xử lý.'
                : `Có ${items.length} việc cần xử lý (bộ chỉ có file bìa, quá hạn chưa xong, hoặc người giữ bị khóa / CTV hết hạn).`;
        }
    }
    if (!items.length) {
        actionNeededMessageRow(bodyEl, overdueOnly ? 'Không có bộ hồ sơ nào quá hạn.' : 'Không có bộ hồ sơ nào cần xử lý.');
        return;
    }
    bodyEl.replaceChildren();
    items.forEach(item => {
        const tr = document.createElement('tr');
        const cells = [
            item.project_name || '',
            item.label || item.folder_key || '',
            ACTION_NEEDED_ROLE_LABELS[item.role] || item.role_label || item.role || '',
        ];
        cells.forEach((text, index) => {
            const td = document.createElement('td');
            if (index === 1) {
                const strong = document.createElement('strong');
                strong.textContent = text;
                td.appendChild(strong);
            } else {
                td.textContent = text;
            }
            tr.appendChild(td);
        });

        const tdUser = document.createElement('td');
        tdUser.textContent = item.assignee_full_name || item.assignee_username || '';
        if (item.assignee_username && item.assignee_full_name !== item.assignee_username) {
            const small = document.createElement('small');
            small.className = 'text-muted ms-1';
            small.textContent = `(${item.assignee_username})`;
            tdUser.appendChild(small);
        }
        tr.appendChild(tdUser);

        const tdStatus = document.createElement('td');
        const badges = [];
        if (item.is_overdue) badges.push(['bg-danger', `Quá hạn ${Number(item.overdue_hours || 0)} giờ`]);
        if (item.assignee_locked) badges.push(['bg-danger', 'Tài khoản bị khóa']);
        if (item.assignee_expired) badges.push(['bg-danger', 'CTV hết hạn']);
        const coverOnly = Array.isArray(item.issues) && item.issues.includes('cover_only');
        if (coverOnly) badges.push(['bg-warning text-dark', 'Chỉ có file bìa']);
        badges.forEach(([cls, text]) => {
            const badge = document.createElement('span');
            badge.className = `badge ${cls} me-1`;
            badge.textContent = text;
            tdStatus.appendChild(badge);
        });
        if (coverOnly && item.message) {
            const note = document.createElement('div');
            note.className = 'small text-danger';
            note.textContent = item.message;
            tdStatus.appendChild(note);
        }
        tr.appendChild(tdStatus);

        const tdDates = document.createElement('td');
        tdDates.className = 'small';
        if (item.due_at) {
            const dueDiv = document.createElement('div');
            dueDiv.textContent = `Hạn: ${formatVietnamDateTime(item.due_at)}`;
            tdDates.appendChild(dueDiv);
        }
        if (item.assigned_at) {
            const assignDiv = document.createElement('div');
            assignDiv.className = 'text-muted';
            assignDiv.textContent = `Giao: ${formatVietnamDateTime(item.assigned_at)}`;
            tdDates.appendChild(assignDiv);
        }
        tr.appendChild(tdDates);

        const tdAction = document.createElement('td');
        tdAction.className = 'text-center';
        if (coverOnly) {
            // D12: sửa dữ liệu (tải bổ sung PDF văn bản hoặc xóa bìa), không có người giữ để thu hồi.
            tdAction.className = 'text-center small text-muted';
            tdAction.textContent = 'Sửa dữ liệu PDF';
        } else {
            const revokeBtn = document.createElement('button');
            revokeBtn.type = 'button';
            revokeBtn.className = 'btn btn-sm btn-outline-danger';
            revokeBtn.textContent = 'Thu hồi / Giao lại';
            revokeBtn.addEventListener('click', () => openCaseRevokeModal({ ...item, source: 'action-needed' }));
            tdAction.appendChild(revokeBtn);
        }
        tr.appendChild(tdAction);
        bodyEl.appendChild(tr);
    });
}

// Thu hồi (bộ về "chưa giao") hoặc chuyển giao một vai trò của một bộ hồ sơ.
async function openCaseRevokeModal(item) {
    activeCaseRevokeItem = item;
    const roleLabel = (ACTION_NEEDED_ROLE_LABELS[item.role] || '').toLowerCase();
    const titleEl = document.getElementById('caseRevokeRoleLabel');
    if (titleEl) titleEl.textContent = roleLabel;
    const targetInfoEl = document.getElementById('caseRevokeTargetInfo');
    if (targetInfoEl) {
        targetInfoEl.textContent = `${item.label || item.folder_key} – ${roleLabel}: ${item.assignee_full_name || item.assignee_username || ''}`;
    }

    const reasonSelect = document.getElementById('caseRevokeReasonSelect');
    if (reasonSelect) {
        reasonSelect.value = (item.assignee_locked || item.assignee_expired) ? 'member_unavailable' : 'overdue';
    }
    const noteInput = document.getElementById('caseRevokeNoteInput');
    if (noteInput) noteInput.value = '';

    const newUserSelect = document.getElementById('caseRevokeNewUserSelect');
    if (newUserSelect) {
        newUserSelect.replaceChildren();
        const defaultOpt = document.createElement('option');
        defaultOpt.value = '';
        defaultOpt.textContent = '-- Để trống: bộ hồ sơ về "chưa giao" --';
        newUserSelect.appendChild(defaultOpt);

        const response = await apiCall(`/api/projects/${item.project_id}/dossiers`, { cache: 'no-store' });
        const data = response && response.data;
        if (data) {
            const dossier = (data.dossiers || []).find(row => Number(row.case_id) === Number(item.case_id)
                && row.folder_key === item.folder_key);
            const other = dossier ? dossier[item.role === 'input' ? 'reviewer' : 'input'] : null;
            ((data.eligible_users || {})[item.role] || []).forEach(user => {
                if (Number(user.id) === Number(item.assignee_user_id)) return;
                if (other && Number(other.user_id) === Number(user.id)) return; // BR-04
                const opt = document.createElement('option');
                opt.value = String(user.id);
                opt.textContent = `${user.full_name || user.username} (${user.username}${user.account_type === 'ctv' ? ' - CTV' : ''})`;
                newUserSelect.appendChild(opt);
            });
        }
    }

    bootstrap.Modal.getOrCreateInstance(document.getElementById('caseRevokeModal')).show();
}

async function submitCaseRevoke() {
    if (!activeCaseRevokeItem) return;
    const item = activeCaseRevokeItem;
    const reasonSelect = document.getElementById('caseRevokeReasonSelect');
    const noteInput = document.getElementById('caseRevokeNoteInput');
    const newUserSelect = document.getElementById('caseRevokeNewUserSelect');

    const reason = reasonSelect ? reasonSelect.value : 'overdue';
    const note = noteInput ? noteInput.value.trim() : '';
    const newUserId = (newUserSelect && newUserSelect.value) ? Number(newUserSelect.value) : null;

    if (reason === 'other' && !note) {
        alert('Vui lòng nhập ghi chú khi chọn lý do khác.');
        return;
    }

    const submitBtn = document.getElementById('submitCaseRevokeBtn');
    if (submitBtn) submitBtn.disabled = true;

    try {
        const response = await apiCall(`/api/projects/${item.project_id}/dossiers/revoke`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                case_id: item.case_id,
                folder_key: item.folder_key,
                role: item.role,
                reason,
                note: note || null,
                new_user_id: newUserId,
            }),
        });
        if (!response) return;

        const modalEl = document.getElementById('caseRevokeModal');
        if (modalEl) {
            const instance = bootstrap.Modal.getInstance(modalEl);
            if (instance) instance.hide();
        }

        alert(newUserId ? 'Đã chuyển giao bộ hồ sơ.' : 'Đã thu hồi bộ hồ sơ (bộ về "chưa giao").');
        if (item.source === 'action-needed') {
            await openActionNeededDossiers(activeActionNeededProjectId, { overdueOnly: activeActionNeededOverdueOnly });
        }
        if (typeof refreshProjectWorkflow === 'function' && typeof projectWorkflowProjectId !== 'undefined'
            && Number(projectWorkflowProjectId) === Number(item.project_id)) {
            await refreshProjectWorkflow();
        }
        await loadProjectList();
    } finally {
        if (submitBtn) submitBtn.disabled = false;
    }
}

