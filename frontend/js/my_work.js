// js/my_work.js

var projectWorkflowProjectId = null;
var myWorkHasProjects = false;

/**
 * Hiện tab "Việc của tôi" khi người dùng có việc quy trình. auth.js
 * (configureCapabilityUI) ẩn cả thanh tab với người không có quyền nhập/kiểm tra
 * và gọi lại hàm này ở cuối, nên thứ tự chạy của hai bên không quan trọng.
 */
function applyMyWorkVisibility() {
    const item = document.getElementById('myWorkTabItem');
    if (!item) return;
    item.classList.toggle('d-none', !myWorkHasProjects);
    if (!myWorkHasProjects) return;
    const tabs = document.getElementById('employeeTabs');
    if (tabs) tabs.classList.remove('d-none');
    const notice = document.getElementById('noAssignmentNotice');
    if (notice) notice.classList.add('d-none');
    const hasOtherTab = ['inputTabItem', 'dataTabItem', 'reviewTabItem'].some(id => {
        const node = document.getElementById(id);
        return node && !node.classList.contains('d-none');
    });
    if (hasOtherTab) return;
    // Chỉ làm việc quy trình: mở luôn tab này.
    document.querySelectorAll('#appTabsContent > .tab-pane').forEach(pane => pane.classList.remove('show', 'active'));
    document.querySelectorAll('#employeeTabs .nav-link').forEach(link => link.classList.remove('active'));
    const pane = document.getElementById('my-work-pane');
    if (pane) pane.classList.add('show', 'active');
    const button = document.getElementById('my-work-tab');
    if (button) button.classList.add('active');
}

async function refreshProjectWorkflow() {
    await fetchMyWork();
}

async function fetchMyProjects() {
    try {
        const response = await authFetch('/api/workflow/my-projects');
        if (!response.ok) throw new Error('Không thể tải danh sách dự án');
        
        const data = await response.json();
        const myWorkProjectSelect = document.getElementById('myWorkProjectSelect');
        
        myWorkHasProjects = Boolean(data.data && data.data.length > 0);
        applyMyWorkVisibility();
        if (myWorkHasProjects) {
            myWorkProjectSelect.replaceChildren();
            
            data.data.forEach(proj => {
                const option = document.createElement('option');
                option.value = proj.project_id;
                option.textContent = proj.name;
                myWorkProjectSelect.appendChild(option);
            });
            
            
            await fetchMyWork();
        }
    } catch (error) {
        console.error('Lỗi tải danh sách dự án Việc của tôi:', error);
    }
}

async function fetchMyWork() {
    const projectId = document.getElementById('myWorkProjectSelect').value;
    if (!projectId) return;
    
    const tbody = document.querySelector('#myWorkTable tbody');
    setMyWorkMessage(tbody, 'Đang tải...', 'text-muted');
    
    try {
        const response = await authFetch(`/api/projects/${projectId}/workflow/my-work`);
        if (!response.ok) throw new Error('Lỗi tải việc của tôi');
        
        const data = await response.json();
        renderMyWorkTable(data.data);
    } catch (error) {
        setMyWorkMessage(tbody, `Lỗi: ${error.message}`, 'text-danger');
    }
}

function setMyWorkMessage(tbody, text, className) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = 4;
    td.className = `text-center ${className}`;
    td.textContent = text;
    tr.appendChild(td);
    tbody.replaceChildren(tr);
}

const STAGE_LABELS = {
    entry_qc: "Check nhập",
    normalization: "Chuẩn hóa",
    handover: "Bàn giao",
};

const STATUS_LABELS = {
    pending: "Chờ",
    in_progress: "Đang làm",
    rejected: "Bị trả lại",
    done: "Xong",

    // XH5: Check nhập theo bộ hồ sơ
    entry_qc_waiting_review: "Chưa duyệt xong PDF",
    entry_qc_ready: "Duyệt xong, chờ chốt Check nhập",
};

function renderMyWorkTable(items) {
    const tbody = document.querySelector('#myWorkTable tbody');
    tbody.replaceChildren();
    
    if (!items || items.length === 0) {
        setMyWorkMessage(tbody, 'Không có việc cần làm', 'text-muted');
        return;
    }
    
    items.forEach(item => {
        const tr = document.createElement('tr');
        
        const tdCase = document.createElement('td');
        tdCase.textContent = item.display_name || item.case_key;
        tr.appendChild(tdCase);
        
        const tdStage = document.createElement('td');
        tdStage.textContent = STAGE_LABELS[item.stage_key] || item.stage_key;
        tr.appendChild(tdStage);
        
        const tdStatus = document.createElement('td');
        const statusLabel = item.gate_code ? STATUS_LABELS[item.gate_code] : STATUS_LABELS[item.status] || item.status;
        const progress = item.documents_total ? ` (đã duyệt ${Number(item.documents_approved || 0)}/${Number(item.documents_total)} PDF)` : '';
        tdStatus.textContent = `${statusLabel || item.status || ''}${progress}`;
        tr.appendChild(tdStatus);
        
        const tdAction = document.createElement('td');
        renderActionButtons(tdAction, item);
        tr.appendChild(tdAction);
        
        tbody.appendChild(tr);
    });
}

function renderActionButtons(td, item) {
    const { stage_key, case_id, folder_key, display_name } = item;
    // Chỉ Check nhập có nút ở tab này (Chỉnh lý, Scan, Check scan đã bỏ).
    if (stage_key === 'entry_qc') {
        // XH5: Check nhập theo bộ hồ sơ, dùng chung hộp thoại với trang Admin (js/project_entry_qc.js).
        const btnQc = document.createElement('button');
        btnQc.className = 'btn btn-sm btn-outline-primary me-2 mb-1';
        btnQc.textContent = 'Check nhập';
        btnQc.addEventListener('click', () => {
            projectWorkflowProjectId = document.getElementById('myWorkProjectSelect').value;
            if (typeof openEntryQc === 'function') {
                openEntryQc(case_id, folder_key, display_name);
            }
        });
        td.appendChild(btnQc);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    // Add event listeners when DOM is loaded
    const btnRefresh = document.getElementById('btnRefreshMyWork');
    if (btnRefresh) {
        btnRefresh.addEventListener('click', fetchMyWork);
    }
    
    const projectSelect = document.getElementById('myWorkProjectSelect');
    if (projectSelect) {
        projectSelect.addEventListener('change', fetchMyWork);
    }
    
    // Auto-fetch if user is logged in
    // This assumes fetchMyProjects is called from somewhere or we can call it here if we have a token
    if (localStorage.getItem('token')) {
        fetchMyProjects();
    }
});
