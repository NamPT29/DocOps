/* global apiCall, projectManagementProjects */

// =============================================================================
// PROJECT POLICY (FR-PRJ-03, QC-01/02/03/08)
// An empty field follows the current QC-01 default; only typed values are
// stored for the project.
// =============================================================================

var projectPolicyProjectId = 0;

function projectPolicyFields() {
    return Array.from(document.querySelectorAll('[data-policy-key]'));
}

function formatPolicyDefault(value) {
    if (value === null || value === undefined || value === '') return '(trống)';
    // Vietnamese decimal comma for hints: 1.3 -> 1,3
    return typeof value === 'number' ? String(value).replace('.', ',') : String(value);
}

function setProjectPolicyStatus(message) {
    const status = document.getElementById('projectPolicyStatus');
    if (status) status.textContent = message || '';
}

function fillProjectPolicyForm(policy) {
    const defaults = policy.defaults || {};
    const overrides = policy.overrides || {};
    projectPolicyFields().forEach(field => {
        const key = field.dataset.policyKey;
        const override = overrides[key];
        field.value = override === null || override === undefined ? '' : String(override);
        if (field.type === 'number') {
            field.placeholder = `Mặc định: ${formatPolicyDefault(defaults[key])}`;
        }
    });
    const version = document.getElementById('projectPolicyQcVersion');
    if (version) version.textContent = policy.qc_version || 'QC-01';
    const updated = policy.updated_by
        ? `Sửa lần cuối bởi ${policy.updated_by}${policy.updated_at ? ` lúc ${new Date(policy.updated_at).toLocaleString('vi-VN')}` : ''}.`
        : 'Dự án đang dùng toàn bộ mặc định.';
    setProjectPolicyStatus(updated);
}

function collectProjectPolicyPayload() {
    const payload = {};
    projectPolicyFields().forEach(field => {
        const key = field.dataset.policyKey;
        const raw = String(field.value || '').trim();
        if (!raw) {
            payload[key] = null;
        } else if (field.type === 'number') {
            const number = Number(raw);
            // Leave unparsable text as is so the server explains the error.
            payload[key] = Number.isFinite(number) ? number : raw;
        } else {
            payload[key] = raw;
        }
    });
    return payload;
}

// V2: Cài đặt dự án có 2 tab: "Mã cơ quan và quy chuẩn" (mặc định) và "Người tham gia" (tab = 'members').
async function openProjectPolicy(projectId, tab = 'policy') {
    const project = projectManagementProjects.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    const response = await apiCall(`/api/projects/${Number(project.id)}/policy`, { cache: 'no-store' });
    if (!response) return;
    projectPolicyProjectId = Number(project.id);
    document.getElementById('projectPolicyModalTitle').textContent = project.name;
    fillProjectPolicyForm(response.data);
    if (typeof fillProjectMembersEditor === 'function') fillProjectMembersEditor(project);
    const tabButton = document.getElementById(tab === 'members' ? 'project-settings-members-tab' : 'project-settings-policy-tab');
    if (tabButton && bootstrap.Tab) bootstrap.Tab.getOrCreateInstance(tabButton).show();
    bootstrap.Modal.getOrCreateInstance(document.getElementById('projectPolicyModal')).show();
}

async function saveProjectPolicy() {
    if (!projectPolicyProjectId) return;
    const button = document.getElementById('saveProjectPolicyButton');
    if (button) button.disabled = true;
    try {
        const response = await apiCall(`/api/projects/${projectPolicyProjectId}/policy`, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(collectProjectPolicyPayload()),
        });
        if (!response) return;
        fillProjectPolicyForm(response.data);
        setProjectPolicyStatus('Đã lưu cài đặt dự án.');
    } finally {
        if (button) button.disabled = false;
    }
}

function resetProjectPolicyDefaults() {
    projectPolicyFields().forEach(field => { field.value = ''; });
    setProjectPolicyStatus('Đã xóa giá trị riêng. Bấm "Lưu cài đặt" để áp dụng mặc định QC-01.');
}

// MB2: dự án đang chạy nhận cột mới thêm ở cuối biểu mẫu (đổi tên, bỏ, chèn giữa cột cũ thì máy chủ từ chối).
async function refreshProjectTemplate(project) {
    if (!project || !Number(project.id)) return false;
    const ok = confirm(
        `Cập nhật biểu mẫu cho dự án “${project.name}”?\n\n`
        + 'Dự án sẽ nhận các cột mới thêm ở cuối file biểu mẫu đã tải lên. Bản đã nhập giữ nguyên, ô mới để trống. '
        + 'Nhớ đánh dấu cột mới là ô bìa trong Cấu hình biểu mẫu nếu đó là thông tin bìa.',
    );
    if (!ok) return false;
    const response = await apiCall(`/api/projects/${Number(project.id)}/template-refresh`, { method: 'POST' });
    if (!response) return false;
    const added = (response.data && response.data.added_fields) || [];
    alert(`Đã cập nhật biểu mẫu cho dự án “${project.name}”. Cột mới: ${added.join(', ')}.`);
    return true;
}
