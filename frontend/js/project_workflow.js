/* global apiCall, projectManagementUsers, projectManagementProjects */

// =============================================================================
// PROJECT PIPELINE ("Quy trình số hóa") ADMIN PANEL
// Nhập liệu -> Check nhập liệu -> Chuẩn hóa -> Bàn giao
// =============================================================================

var projectWorkflowProjectId = 0;
var projectWorkflowConfig = null;

const WORKFLOW_STATUS_LABELS = {
    pending: 'Chờ',
    in_progress: 'Đang làm',
    done: 'Xong',
    rejected: 'Trả lại',
};
const WORKFLOW_STATUS_CLASSES = {
    pending: 'bg-secondary',
    in_progress: 'bg-warning text-dark',
    done: 'bg-success',
    rejected: 'bg-danger',
};



function workflowApiBase() {
    return `/api/projects/${projectWorkflowProjectId}/workflow`;
}

function workflowStatusBadge(status) {
    const badge = document.createElement('span');
    badge.className = `badge ${WORKFLOW_STATUS_CLASSES[status] || 'bg-secondary'}`;
    badge.textContent = WORKFLOW_STATUS_LABELS[status] || status;
    return badge;
}

function workflowTextCell(row, text, className = '') {
    const cell = document.createElement('td');
    if (className) cell.className = className;
    cell.textContent = text;
    row.appendChild(cell);
    return cell;
}

function workflowEnabledKeys() {
    return Array.from(document.querySelectorAll('.workflow-stage-enabled:checked'))
        .map(input => input.value);
}

function renderWorkflowConfig(config) {
    const container = document.getElementById('workflowConfigList');
    if (!container) return;
    container.replaceChildren();
    config.stages.forEach(stage => {
        const card = document.createElement('div');
        card.className = 'border rounded p-2 mb-2';
        const header = document.createElement('div');
        header.className = 'form-check';
        const toggle = document.createElement('input');
        toggle.type = 'checkbox';
        toggle.className = 'form-check-input workflow-stage-enabled';
        toggle.id = `workflow-stage-${stage.key}`;
        toggle.value = stage.key;
        toggle.checked = !!stage.enabled;
        // XH7a: Nhập liệu, Check nhập liệu bắt buộc ở mọi dự án: luôn bật, không bỏ được.
        if (stage.mandatory) {
            toggle.checked = true;
            toggle.disabled = true;
        }
        const label = document.createElement('label');
        label.className = 'form-check-label fw-bold';
        label.htmlFor = toggle.id;
        label.textContent = stage.mandatory ? `${stage.label} (bắt buộc)` : stage.label;
        header.append(toggle, label);
        card.appendChild(header);

        if (stage.members_from_project) {
            const note = document.createElement('div');
            note.className = 'small text-muted mt-1';
            note.textContent = `Nhân sự lấy từ "Người tham gia" của dự án (${stage.member_user_ids.length} người). Trạng thái được tính từ dữ liệu nhập liệu.`;
            card.appendChild(note);
        } else {
            // T8: Chuẩn hóa, Bàn giao chỉ Admin thực hiện, không chọn thành viên bước.
            const note = document.createElement('div');
            note.className = 'small text-muted mt-1';
            note.textContent = 'Chỉ Admin thực hiện bước này.';
            card.appendChild(note);
        }
        container.appendChild(card);
    });
}

function renderWorkflowOverview(overview) {
    const summary = document.getElementById('workflowOverviewSummary');
    const body = document.getElementById('workflowOverviewBody');
    if (!summary || !body) return;
    body.replaceChildren();
    if (!overview.configured) {
        summary.textContent = 'Dự án chưa bật quy trình. Mở tab "Cấu hình" để chọn các bước áp dụng.';
        return;
    }
    const bottleneck = overview.stages.find(stage => stage.key === overview.bottleneck);
    // Bảng Tổng quan đếm theo HỘP (case), không theo bộ hồ sơ: ghi "hộp" để khỏi lệch với số bộ hồ sơ (demo 09/12/2026).
    summary.textContent = `${overview.completed_cases}/${overview.cases_total} hộp đã qua mọi bước`
        + (bottleneck ? ` · điểm nghẽn: ${bottleneck.label} (${bottleneck.backlog} hộp chờ/đang làm)` : '');
    overview.stages.forEach(stage => {
        const row = document.createElement('tr');
        if (!stage.enabled) row.className = 'text-muted';
        if (stage.key === overview.bottleneck) row.className = 'table-warning';
        workflowTextCell(row, stage.label, 'fw-bold');
        if (!stage.enabled) {
            const off = workflowTextCell(row, 'Không áp dụng');
            off.colSpan = 4;
        } else {
            workflowTextCell(row, String(stage.ready));
            workflowTextCell(row, String(stage.counts.pending));
            workflowTextCell(row, String(stage.counts.in_progress));
            // U3: bỏ cột "Trả lại", "Làm lại": từ lát T8 không còn thao tác trả lại nên hai số này luôn 0.
            workflowTextCell(row, String(stage.counts.done));
        }
        body.appendChild(row);
    });
}

// XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án: một dòng mỗi bước, nút theo thao tác máy chủ cho phép,
// chưa bắt đầu được thì ghi lý do (vd. bộ hồ sơ chưa qua Check nhập).
const WORKFLOW_ACTION_LABELS = { start: 'Bắt đầu', complete: 'Hoàn tất', reopen: 'Mở lại' };

function renderWorkflowProjectStages(data) {
    const container = document.getElementById('workflowProjectStages');
    if (!container) return;
    container.replaceChildren();
    (data.stages || []).forEach(stage => {
        const row = document.createElement('div');
        row.className = 'd-flex flex-wrap align-items-center gap-2 mb-1';
        const name = document.createElement('span');
        name.className = 'fw-bold';
        name.textContent = stage.label;
        row.appendChild(name);
        if (!stage.enabled) {
            const off = document.createElement('span');
            off.className = 'text-muted small';
            off.textContent = 'Không áp dụng';
            row.appendChild(off);
            container.appendChild(row);
            return;
        }
        row.appendChild(workflowStatusBadge(stage.status));
        (stage.actions || []).forEach(action => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-sm btn-outline-primary py-0';
            button.textContent = WORKFLOW_ACTION_LABELS[action] || action;
            button.addEventListener('click', () => workflowTransition(stage.key, action, stage.label));
            row.appendChild(button);
        });
        if (stage.blocked_message) {
            const reason = document.createElement('span');
            reason.className = 'small text-danger';
            reason.textContent = stage.blocked_message;
            row.appendChild(reason);
        }
        container.appendChild(row);
    });
}

function renderWorkflowCases(data) {
    const head = document.getElementById('workflowCasesHead');
    const body = document.getElementById('workflowCasesBody');
    if (!head || !body) return;
    head.replaceChildren();
    body.replaceChildren();
    const stagesByKey = new Map(projectWorkflowConfig.stages.map(stage => [stage.key, stage]));
    // XH8: bảng theo hộp chỉ còn Nhập liệu, Check nhập (Chuẩn hóa, Bàn giao ở khung cả dự án, tab Tổng quan).
    const enabled = (data.enabled_stages || []).filter(key => !stagesByKey.get(key)?.project_level);
    const headRow = document.createElement('tr');
    const caseHeader = document.createElement('th');
    caseHeader.textContent = 'Hồ sơ';
    headRow.appendChild(caseHeader);
    enabled.forEach(key => {
        const th = document.createElement('th');
        th.textContent = stagesByKey.get(key)?.label || key;
        headRow.appendChild(th);
    });
    head.appendChild(headRow);

    if (!data.items.length) {
        const row = document.createElement('tr');
        const cell = workflowTextCell(row, enabled.length ? 'Chưa có hồ sơ.' : 'Chưa bật bước nào.', 'text-center text-muted');
        cell.colSpan = enabled.length + 1;
        body.appendChild(row);
        return;
    }
    data.items.forEach(item => {
        const row = document.createElement('tr');
        const nameCell = workflowTextCell(row, item.display_name, 'fw-bold');
        nameCell.title = item.case_key;
        enabled.forEach(key => {
            const cellData = item.stages[key];
            const td = document.createElement('td');
            td.appendChild(workflowStatusBadge(cellData.status));
            if (cellData.rework_count) {
                const rework = document.createElement('small');
                rework.className = 'text-danger ms-1';
                rework.textContent = `↺${cellData.rework_count}`;
                td.appendChild(rework);
            }
            row.appendChild(td);
        });
        body.appendChild(row);
    });
}

async function refreshProjectWorkflow() {
    const [config, overview, cases, dossiers, projectStages] = await Promise.all([
        apiCall(workflowApiBase(), { cache: 'no-store' }),
        apiCall(`${workflowApiBase()}/overview`, { cache: 'no-store' }),
        apiCall(`${workflowApiBase()}/cases?page_size=200`, { cache: 'no-store' }),
        apiCall(`/api/projects/${projectWorkflowProjectId}/dossiers`, { cache: 'no-store' }),
        apiCall(`${workflowApiBase()}/stages`, { cache: 'no-store' }),
    ]);
    if (!config || !overview || !cases) return false;
    projectWorkflowConfig = config.data;
    renderWorkflowConfig(config.data);
    renderWorkflowOverview(overview.data);
    renderWorkflowCases(cases.data);
    if (projectStages && projectStages.data) renderWorkflowProjectStages(projectStages.data);
    if (dossiers && dossiers.data) {
        renderWorkflowDossiers(dossiers.data);
    }
    return true;
}

const DOSSIER_ROLE_LABELS = { input: 'người nhập', reviewer: 'người kiểm tra' };

function dossierUserLabel(user) {
    return `${user.full_name || user.username} (${user.username}${user.account_type === 'ctv' ? ' - CTV' : ''})`;
}

// XH3: tab "Hồ sơ chờ giao": mỗi bộ hồ sơ một dòng; Admin giao / thu hồi / chuyển giao người nhập và người kiểm.
function renderWorkflowDossiers(data) {
    const summary = document.getElementById('workflowDossiersSummary');
    const body = document.getElementById('workflowDossiersBody');
    if (!body) return;
    body.replaceChildren();

    const dossiers = data.dossiers || [];
    const eligible = data.eligible_users || {};
    const locked = Boolean(data.handover_locked);
    // XH6c (D12): bộ chỉ có file bìa là lỗi dữ liệu, không giao được, không tính vào số bộ chưa giao.
    const coverOnly = dossiers.filter(item => item.cover_only).length;
    const missingInput = dossiers.filter(item => !item.input && !item.cover_only).length;
    const missingReviewer = dossiers.filter(item => !item.reviewer && !item.cover_only).length;

    if (summary) {
        if (!dossiers.length) {
            summary.textContent = 'Dự án chưa có bộ hồ sơ nào (chưa tải PDF).';
        } else if (locked) {
            summary.textContent = `Dự án đã khóa bàn giao: ${dossiers.length} bộ hồ sơ, không giao lại được.`;
        } else {
            summary.textContent = `${dossiers.length} bộ hồ sơ: ${missingInput} bộ chưa giao người nhập, `
                + `${missingReviewer} bộ chưa giao người kiểm tra. Hạn mỗi bộ tính từ lúc giao.`
                + (coverOnly ? ` ${coverOnly} bộ chỉ có file bìa (lỗi dữ liệu).` : '');
        }
    }

    if (!dossiers.length) {
        const tr = document.createElement('tr');
        const td = document.createElement('td');
        td.colSpan = 5;
        td.className = 'text-center text-muted';
        td.textContent = 'Chưa có bộ hồ sơ nào.';
        tr.appendChild(td);
        body.appendChild(tr);
        return;
    }

    dossiers.forEach(dossier => {
        const tr = document.createElement('tr');
        const tdLabel = document.createElement('td');
        const strong = document.createElement('strong');
        strong.textContent = dossier.label || dossier.folder_key || '';
        tdLabel.appendChild(strong);
        if (dossier.cover_only) {
            const error = document.createElement('div');
            error.className = 'small text-danger';
            error.textContent = dossier.data_error || 'Bộ hồ sơ chỉ có file bìa, chưa có PDF văn bản.';
            tdLabel.appendChild(error);
        }
        tr.appendChild(tdLabel);

        const tdPdf = document.createElement('td');
        tdPdf.className = 'text-center';
        tdPdf.textContent = String(dossier.pdf_count || 0);
        tr.appendChild(tdPdf);

        ['input', 'reviewer'].forEach(role => {
            tr.appendChild(renderDossierRoleCell(dossier, role, eligible[role] || [], locked));
        });
        tr.appendChild(renderDossierEntryQcCell(dossier));
        body.appendChild(tr);
    });
}

// XH5: kết quả Check nhập của bộ hồ sơ và nút mở hộp thoại Check nhập (js/project_entry_qc.js).
const DOSSIER_ENTRY_QC_LABELS = {
    passed: ['Đạt', 'text-success'],
    passed_unconfirmed: ['Đạt, chờ người nhập xác nhận cả bộ', 'text-info'],
    failed: ['Không đạt, chờ người nhập xác nhận', 'text-danger'],
    acknowledged: ['Không đạt, người nhập đã xác nhận', 'text-warning'],
};

function renderDossierEntryQcCell(dossier) {
    const td = document.createElement('td');
    const result = dossier.entry_qc;
    const state = document.createElement('div');
    if (result) {
        const [label, tone] = DOSSIER_ENTRY_QC_LABELS[result.state] || [result.passed ? 'Đạt' : 'Không đạt', 'text-muted'];
        state.className = `small fw-bold ${tone}`;
        state.textContent = `${label} (${result.rate_percent}% / ngưỡng ${result.threshold_percent}%)`;
    } else {
        state.className = 'small text-muted';
        state.textContent = 'Chưa chốt';
    }
    td.appendChild(state);
    if (typeof openEntryQc === 'function') {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-outline-info mt-1';
        button.textContent = 'Check nhập';
        button.addEventListener('click', () => openEntryQc(dossier.case_id, dossier.folder_key, dossier.label));
        td.appendChild(button);
    }
    return td;
}

function renderDossierRoleCell(dossier, role, users, locked) {
    const td = document.createElement('td');
    const current = dossier[role];
    if (current) {
        const name = document.createElement('div');
        name.textContent = current.full_name || current.username || '';
        td.appendChild(name);
        if (current.due_at) {
            const due = document.createElement('div');
            due.className = 'small text-muted';
            due.textContent = `Hạn: ${typeof formatVietnamDateTime === 'function' ? formatVietnamDateTime(current.due_at) : current.due_at}`;
            td.appendChild(due);
        }
        if (!locked && typeof openCaseRevokeModal === 'function') {
            const revokeBtn = document.createElement('button');
            revokeBtn.type = 'button';
            revokeBtn.className = 'btn btn-sm btn-outline-danger mt-1';
            revokeBtn.textContent = 'Thu hồi / Giao lại';
            revokeBtn.addEventListener('click', () => openCaseRevokeModal({
                project_id: projectWorkflowProjectId,
                case_id: dossier.case_id,
                folder_key: dossier.folder_key,
                label: dossier.label,
                role,
                assignee_user_id: current.user_id,
                assignee_full_name: current.full_name,
                source: 'workflow',
            }));
            td.appendChild(revokeBtn);
        }
        return td;
    }
    if (locked || dossier.cover_only) {
        td.className = 'text-muted fst-italic';
        td.textContent = dossier.cover_only ? 'Không giao được (lỗi dữ liệu)' : 'Chưa giao';
        return td;
    }
    // BR-04: không giao người nhập trùng người kiểm tra của cùng bộ (và ngược lại).
    const other = dossier[role === 'input' ? 'reviewer' : 'input'];
    const wrap = document.createElement('div');
    wrap.className = 'd-flex gap-1';
    const select = document.createElement('select');
    select.className = 'form-select form-select-sm';
    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = `-- Chọn ${DOSSIER_ROLE_LABELS[role]} --`;
    select.appendChild(placeholder);
    users.forEach(user => {
        if (other && Number(other.user_id) === Number(user.id)) return;
        const option = document.createElement('option');
        option.value = String(user.id);
        option.textContent = dossierUserLabel(user);
        select.appendChild(option);
    });
    const assignBtn = document.createElement('button');
    assignBtn.type = 'button';
    assignBtn.className = 'btn btn-sm btn-primary';
    assignBtn.textContent = 'Giao';
    assignBtn.addEventListener('click', async () => {
        if (!select.value) {
            alert(`Vui lòng chọn ${DOSSIER_ROLE_LABELS[role]}.`);
            return;
        }
        assignBtn.disabled = true;
        try {
            const response = await apiCall(`/api/projects/${projectWorkflowProjectId}/dossiers/assign`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    case_id: dossier.case_id,
                    folder_key: dossier.folder_key,
                    role,
                    user_id: Number(select.value),
                }),
            });
            if (response) {
                const chosen = users.find(user => String(user.id) === String(select.value));
                await refreshProjectWorkflow();
                if (typeof loadProjectList === 'function') await loadProjectList();
                if (typeof showSuccessToast === 'function') {
                    showSuccessToast(`Đã giao ${dossier.label || dossier.folder_key} cho ${chosen ? (chosen.full_name || chosen.username) : ''} (${DOSSIER_ROLE_LABELS[role]}).`);
                }
            }
        } finally {
            assignBtn.disabled = false;
        }
    });
    wrap.appendChild(select);
    wrap.appendChild(assignBtn);
    td.appendChild(wrap);
    return td;
}

async function openProjectWorkflow(projectId) {
    const project = projectManagementProjects.find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    projectWorkflowProjectId = Number(project.id);
    document.getElementById('projectWorkflowModalTitle').textContent = project.name;
    if (!(await refreshProjectWorkflow())) return;
    new bootstrap.Modal(document.getElementById('projectWorkflowModal')).show();
}

async function saveProjectWorkflow() {
    if (!projectWorkflowProjectId) return;
    const enabled = workflowEnabledKeys();
    const button = document.getElementById('saveProjectWorkflowButton');
    if (button) button.disabled = true;
    try {
        const response = await apiCall(workflowApiBase(), {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({enabled_stages: enabled}),
        });
        if (!response) return;
        await refreshProjectWorkflow();
        if (typeof showSuccessToast === 'function') showSuccessToast('Đã lưu cấu hình quy trình.');
    } finally {
        if (button) button.disabled = false;
    }
}

const WORKFLOW_TRANSITION_DONE = {start: 'Đã bắt đầu', complete: 'Đã hoàn tất', reopen: 'Đã mở lại'};

async function workflowTransition(stageKey, action, stageLabel) {
    let reason = null;
    if (action === 'reopen') {
        reason = (window.prompt('Nhập lý do:') || '').trim();
        if (!reason) return;
    }
    
    // Use authFetch to manually handle 409 errors
    const res = await authFetch(
        `${workflowApiBase()}/stages/${encodeURIComponent(stageKey)}/transition`,
        {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({action, reason}),
        }
    );
    if (!res) return;
    
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.status === 'ok') {
        await refreshProjectWorkflow();
        if (typeof showSuccessToast === 'function') {
            showSuccessToast(`${WORKFLOW_TRANSITION_DONE[action] || 'Đã cập nhật'} bước ${stageLabel || stageKey} của dự án.`);
        }
        return;
    }
    
    // Check nhập chưa chốt/không đạt chặn bước sau: chỉ chỗ mở hộp thoại Check nhập.
    if (res.status === 409 && data.detail) {
        if (data.detail.code === 'entry_qc_not_finalized' || data.detail.code === 'entry_qc_failed') {
            alert(data.detail.message + ' Mở tab "Hồ sơ chờ giao", nút "Check nhập" ở từng bộ hồ sơ để chốt kết quả.');
            return;
        }
    }
    
    alert('Lỗi: ' + (data.message || (data.detail && data.detail.message) || data.detail || 'Không thực hiện được thao tác.'));
}
