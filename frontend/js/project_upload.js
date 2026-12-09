// =============================================================================
// PROJECT UPLOAD & CHUNKED ENGINE (Số hóa All in One)
// Chuyên trách: Duyệt thư mục PDF, tính SHA-256, chia chunk và upload tiến trình
// =============================================================================

var selectedProjectFileRows = [];
var selectedProjectRootName = '';
var selectedProjectMaximumDepth = 0;
var projectUpdateTargetId = null;
// FR-ARR-01: a project may start before its PDFs (catalogue first). Without a
// folder the admin types the root folder name the PDFs will be uploaded under.
const NO_PDF_FOLDER_LEVELS = 3;

function projectNoPdfRootName() {
    return String(document.getElementById('projectRootFolderInput')?.value || '').trim();
}

function setProjectUploadStatus(message, tone = 'muted') {
    const status = document.getElementById('projectUploadStatus');
    if (!status) return;
    status.textContent = message || '';
    status.className = `small mt-3 text-${tone}`;
}

function setProjectUploadProgress(done, total) {
    const wrapper = document.getElementById('projectUploadProgressWrap');
    const bar = document.getElementById('projectUploadProgress');
    if (!wrapper || !bar) return;

    if (total === 0) {
        wrapper.classList.add('d-none');
        return;
    }
    wrapper.classList.remove('d-none');

    const percent = Math.min(100, Math.round((done / total) * 100));
    bar.style.width = `${percent}%`;
    bar.textContent = `${percent}%`;
    bar.setAttribute('aria-valuenow', String(percent));

    // Tự động ẩn thanh trạng thái sau 1.5 giây khi hoàn thành
    if (percent === 100) {
        if (window.projectUploadProgressTimeout) clearTimeout(window.projectUploadProgressTimeout);
        window.projectUploadProgressTimeout = setTimeout(() => {
            wrapper.classList.add('d-none');
        }, 1500);
    }
}

function projectRelativeFileRow(file) {
    const browserPath = String(file.webkitRelativePath || file.name || '').replace(/\\/g, '/');
    const parts = browserPath.split('/').filter(Boolean);
    const rootName = parts.length > 1 ? parts[0] : '';
    const relativeParts = parts.length > 1 ? parts.slice(1) : parts;
    return {
        file,
        rootName,
        relativePath: relativeParts.join('/'),
        folderDepth: Math.max(0, relativeParts.length - 1),
    };
}

// U1: tự nhận cấp Hộp từ cây thư mục để người dùng không phải hiểu "cấp".
// Thư mục hồ sơ là thư mục chứa PDF; Hộp là thư mục ngay trên nó. Cấu trúc QC-16 <Năm>/<Hộp>/<Hồ sơ>/*.pdf
// có PDF ở độ sâu 3 nên Hộp là cấp 2. PDF ở các độ sâu khác nhau thì báo người dùng xem Tùy chọn nâng cao.
function suggestProjectLevels(rows) {
    const depths = new Set(rows.map(row => row.folderDepth));
    const depth = rows.reduce((maximum, row) => Math.max(maximum, row.folderDepth), 0);
    const caseLevel = depth >= 2 ? depth - 1 : 1;
    const prefix = (row, size) => row.relativePath.split('/').slice(0, size).join('/');
    const boxes = new Set(rows.filter(row => row.folderDepth >= caseLevel).map(row => prefix(row, caseLevel)));
    const dossiers = new Set(rows.filter(row => row.folderDepth > caseLevel).map(row => prefix(row, caseLevel + 1)));
    return {caseLevel, regular: depths.size === 1 && depth >= 1, boxes: boxes.size, dossiers: dossiers.size, depth};
}

function projectFolderSummaryText(rows, rootName, suggestion) {
    const count = rows.length.toLocaleString('vi-VN');
    if (!suggestion.regular) {
        return `${count} PDF trong “${rootName}” nằm ở các cấp thư mục khác nhau: kiểm tra mục Tùy chọn nâng cao bên dưới.`;
    }
    const parts = [`${suggestion.boxes.toLocaleString('vi-VN')} hộp`];
    if (suggestion.dossiers) parts.push(`${suggestion.dossiers.toLocaleString('vi-VN')} hồ sơ`);
    const shape = suggestion.depth === 3 ? ' (Năm › Hộp › Hồ sơ)' : '';
    return `${count} PDF trong ${parts.join(', ')}${shape}. Mỗi PDF là một văn bản.`;
}

function handleProjectFolderSelection() {
    const picker = document.getElementById('projectFolderPicker');
    const summary = document.getElementById('projectFolderSummary');
    const rows = Array.from((picker && picker.files) || [])
        .filter(file => String(file.name || '').toLocaleLowerCase('vi-VN').endsWith('.pdf'))
        .map(projectRelativeFileRow);
    selectedProjectFileRows = rows;
    selectedProjectRootName = rows[0] ? rows[0].rootName : '';
    selectedProjectMaximumDepth = rows.reduce((maximum, row) => Math.max(maximum, row.folderDepth), 0);

    if (!rows.length) {
        if (summary) summary.textContent = 'Folder không có PDF.';
        updateProjectLevelOptions();
        return;
    }
    const roots = new Set(rows.map(row => row.rootName));
    if (roots.size !== 1 || !selectedProjectRootName) {
        selectedProjectFileRows = [];
        if (summary) summary.textContent = 'Không xác định được một folder gốc duy nhất.';
        updateProjectLevelOptions();
        return;
    }
    const nameInput = document.getElementById('projectNameInput');
    if (nameInput && !nameInput.value.trim()) nameInput.value = selectedProjectRootName;
    const suggestion = suggestProjectLevels(rows);
    if (summary) summary.textContent = projectFolderSummaryText(rows, selectedProjectRootName, suggestion);
    const reportMode = document.getElementById('projectReportMode');
    if (reportMode) reportMode.value = 'pdf';
    const advanced = document.getElementById('projectAdvancedOptions');
    if (advanced && !suggestion.regular) advanced.open = true;
    updateProjectLevelOptions(suggestion.caseLevel);
    const resume = getProjectUploadResumeState();
    if (resume && resume.root_name === selectedProjectRootName) {
        setProjectUploadStatus(`Đã tìm thấy phiên tải dở của dự án #${resume.project_id}; bấm nút để tiếp tục.`, 'warning');
    }
    const target = projectUpdateTarget();
    if (target) {
        // Cập nhật dự án có sẵn: không bắt bấm thêm nút nào, hỏi xác nhận rồi tải ngay.
        const message = `Tải ${rows.length.toLocaleString('vi-VN')} PDF trong folder “${selectedProjectRootName}” `
            + `vào dự án “${target.name}”?\nChỉ PDF mới hoặc đã đổi nội dung mới được tải lên.`;
        if (confirm(message)) createAndUploadProject();
    }
}

function updateProjectLevelOptions(suggestedCaseLevel) {
    const caseSelect = document.getElementById('projectCaseLevel');
    const reportSelect = document.getElementById('projectReportLevel');
    if (!caseSelect || !reportSelect) return;
    const previousCase = Number(caseSelect.value || 0);
    const maximumDepth = selectedProjectFileRows.length || !projectNoPdfRootName()
        ? selectedProjectMaximumDepth
        : NO_PDF_FOLDER_LEVELS;
    caseSelect.replaceChildren();
    if (maximumDepth < 1) {
        const option = document.createElement('option');
        option.value = '';
        option.textContent = 'Folder cần ít nhất 1 cấp hồ sơ';
        caseSelect.appendChild(option);
    } else {
        for (let level = 1; level <= maximumDepth; level += 1) {
            const option = document.createElement('option');
            option.value = String(level);
            option.textContent = `Cấp ${level}`;
            caseSelect.appendChild(option);
        }
        // Gợi ý (vừa chọn folder) thắng; sau đó giữ lựa chọn của người dùng; mặc định là cấp Hộp
        // (thư mục ngay trên thư mục hồ sơ), ví dụ cấp 2 với dự án chưa có PDF theo <Năm>/<Hộp>/<Hồ sơ>.
        const inRange = level => level >= 1 && level <= maximumDepth;
        const suggested = Number(suggestedCaseLevel || 0);
        caseSelect.value = String(
            inRange(suggested) ? suggested : inRange(previousCase) ? previousCase : Math.max(1, maximumDepth - 1),
        );
    }

    const caseLevel = Number(caseSelect.value || 0);
    reportSelect.replaceChildren();
    for (let level = caseLevel + 1; level <= maximumDepth; level += 1) {
        const option = document.createElement('option');
        option.value = String(level);
        option.textContent = `Cấp ${level}`;
        reportSelect.appendChild(option);
    }
    if (!reportSelect.options.length) {
        const option = document.createElement('option');
        option.value = '';
        option.textContent = 'Không còn cấp folder sâu hơn';
        reportSelect.appendChild(option);
    }
    syncProjectReportMode();
}

function syncProjectReportMode() {
    const mode = document.getElementById('projectReportMode');
    const group = document.getElementById('projectReportLevelGroup');
    const reportSelect = document.getElementById('projectReportLevel');
    const folderMode = !mode || mode.value === 'folder_level';
    if (group) group.classList.toggle('d-none', !folderMode);
    if (reportSelect) reportSelect.disabled = !folderMode;
}

function prepareProjectFolderUpdate(projectId) {
    const project = (typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : []).find(item => Number(item.id) === Number(projectId));
    if (!project) return alert('Không tìm thấy dự án trong danh sách hiện tại.');
    projectUpdateTargetId = Number(project.id);
    clearProjectUploadResumeState();
    selectedProjectFileRows = [];
    selectedProjectRootName = '';
    selectedProjectMaximumDepth = 0;
    const picker = document.getElementById('projectFolderPicker');
    if (picker) picker.value = '';
    const summary = document.getElementById('projectFolderSummary');
    if (summary) summary.textContent = `Chọn lại folder gốc “${project.root_folder_name}”.`;
    const banner = document.getElementById('projectUpdateTargetBanner');
    if (banner) banner.classList.remove('d-none');
    const name = document.getElementById('projectUpdateTargetName');
    if (name) name.textContent = project.name;
    const buttonText = document.getElementById('createProjectButtonText');
    if (buttonText) buttonText.textContent = 'Cập nhật PDF cho dự án đã chọn';
    setProjectUploadStatus(`Chọn folder “${project.root_folder_name}” trên máy để tải PDF mới vào dự án.`, 'warning');
    setProjectUpdateMode(true);
    if (picker) picker.click();
}

// F3: chế độ cập nhật PDF mở sẵn khung "Thêm dự án", chỉ để lại ô chọn folder và trạng thái tải.
function setProjectUpdateMode(active) {
    const panel = document.getElementById('projectCreatePanel');
    if (!panel) return;
    panel.classList.toggle('project-update-mode', active);
    const label = document.getElementById('projectFolderPickerLabel');
    if (label) label.textContent = active ? 'Chọn folder PDF của dự án' : '1. Chọn folder trên máy admin';
    const title = document.getElementById('projectCreatePanelTitle');
    if (title) title.textContent = active ? 'Thêm / cập nhật PDF' : 'Thêm dự án';
    if (active) {
        if (typeof bootstrap !== 'undefined' && bootstrap.Collapse) {
            bootstrap.Collapse.getOrCreateInstance(panel, {toggle: false}).show();
        } else {
            panel.classList.add('show');
        }
        panel.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
}

// Số "đã có" gồm file không đổi (máy chủ không yêu cầu tải lại) và file trùng nội dung đã có trong kho.
function projectUploadDoneText(session) {
    const imported = Number(session.imported_files || 0);
    const unchanged = Math.max(0, Number(session.total_files || 0) - Number(session.requested_files || 0));
    const existing = unchanged + Number(session.reused_files || 0);
    const removed = Number(session.removed_pdfs || 0);
    const removedText = removed ? ` Đã xóa ${removed.toLocaleString('vi-VN')} PDF không còn trong folder.` : '';
    if (!imported) return `Hoàn tất: không có PDF mới, ${existing.toLocaleString('vi-VN')} PDF đã có sẵn.${removedText}`;
    return `Hoàn tất: ${imported.toLocaleString('vi-VN')} PDF mới, ${existing.toLocaleString('vi-VN')} PDF đã có sẵn.${removedText}`;
}

// XH11: PDF có trong dự án mà không còn trong folder gốc sẽ bị xóa hẳn; Admin xem tóm tắt và đồng ý trước.
function projectRemovalConfirmText(removal) {
    const count = value => Number(value || 0).toLocaleString('vi-VN');
    const list = (names, total) => {
        const shownNames = (Array.isArray(names) ? names : []).join(', ');
        const more = Number(total || 0) - (Array.isArray(names) ? names.length : 0);
        return more > 0 ? `${shownNames} … (thêm ${count(more)})` : shownNames;
    };
    const lines = [`${count(removal.pdf_count)} PDF có trong dự án nhưng không còn trong folder sẽ bị XÓA HẲN khỏi dự án.`];
    if (Number(removal.pdf_with_entries || 0)) {
        lines.push(`Trong đó ${count(removal.pdf_with_entries)} PDF đã có ${count(removal.submission_count)} bản nhập: bản nhập bị xóa theo, công của người nhập / người kiểm vẫn giữ ở Thống kê.`);
    }
    if (Number(removal.box_count || 0)) lines.push(`Hộp không còn PDF: ${list(removal.boxes, removal.box_count)}.`);
    if (Number(removal.emptied_dossier_count || 0)) {
        lines.push(`Bộ hồ sơ không còn PDF (người đang giữ bị thu hồi): ${list(removal.emptied_dossiers, removal.emptied_dossier_count)}.`);
    }
    if (Number(removal.partial_dossier_count || 0)) {
        lines.push(`Bộ hồ sơ bớt PDF (người đang giữ giữ nguyên): ${list(removal.partial_dossiers, removal.partial_dossier_count)}.`);
    }
    lines.push('Không khôi phục được. Đồng ý xóa và cập nhật? (Hủy: không thay đổi gì.)');
    return lines.join('\n');
}

// Tải xong: báo kết quả, trả khung về trạng thái ban đầu và đóng lại (không để lộ form tạo dự án với folder cũ).
function finishProjectFolderUpdate(message) {
    closeProjectCreatePanel();
    alert(message);
}

// V1 (người dùng duyệt 05/12/2026): tạo dự án xong cũng xóa form và đóng khung như khi cập nhật PDF,
// báo việc tiếp theo; trước đây khung Thêm dự án vẫn mở với folder, tên, người tham gia cũ.
function finishProjectCreate(projectName, resultText) {
    closeProjectCreatePanel();
    ['projectStartDate', 'projectEndDate', 'projectRootFolderInput'].forEach(id => {
        const input = document.getElementById(id);
        if (input) input.value = '';
    });
    if (typeof document.querySelectorAll === 'function') {
        document.querySelectorAll('.project-input-user, .project-reviewer-user').forEach(box => { box.checked = false; });
    }
    setProjectUploadStatus('');
    alert(
        `Đã tạo dự án “${projectName}”. ${resultText}\n\n`
        + 'Việc tiếp theo: bấm vào dự án trong Danh sách dự án → Cài đặt dự án (nhập Mã cơ quan) → Quy trình số hóa '
            + '(bật Chuẩn hóa, Bàn giao). Nhân viên tự xin từng bộ hồ sơ để nhập.',
    );
}

function closeProjectCreatePanel() {
    cancelProjectFolderUpdate();
    selectedProjectFileRows = [];
    selectedProjectRootName = '';
    selectedProjectMaximumDepth = 0;
    const picker = document.getElementById('projectFolderPicker');
    if (picker) picker.value = '';
    const nameInput = document.getElementById('projectNameInput');
    if (nameInput) nameInput.value = '';
    const summary = document.getElementById('projectFolderSummary');
    if (summary) summary.textContent = 'Chưa chọn folder.';
    const panel = document.getElementById('projectCreatePanel');
    if (panel && typeof bootstrap !== 'undefined' && bootstrap.Collapse) {
        const collapse = bootstrap.Collapse.getOrCreateInstance(panel, {toggle: false});
        // Tải xong khi khung còn đang mở dần (~0,35 s) thì Bootstrap bỏ qua lệnh đóng: đợi mở xong rồi đóng.
        if (panel.classList.contains('collapsing')) {
            panel.addEventListener('shown.bs.collapse', () => collapse.hide(), {once: true});
        } else {
            collapse.hide();
        }
    } else if (panel) {
        panel.classList.remove('show');
    }
}

function projectUpdateTarget() {
    if (!projectUpdateTargetId) return null;
    const list = typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : [];
    return list.find(item => Number(item.id) === Number(projectUpdateTargetId)) || null;
}

function cancelProjectFolderUpdate() {
    projectUpdateTargetId = null;
    clearProjectUploadResumeState();
    const banner = document.getElementById('projectUpdateTargetBanner');
    if (banner) banner.classList.add('d-none');
    const buttonText = document.getElementById('createProjectButtonText');
    if (buttonText) buttonText.textContent = 'Tạo dự án và tải PDF';
    setProjectUpdateMode(false);
    setProjectUploadStatus('');
}

function projectUploadResumeStorageKey() {
    return 'projectUploadResumeV1';
}

function getProjectUploadResumeState() {
    try {
        return JSON.parse(localStorage.getItem(projectUploadResumeStorageKey()) || 'null');
    } catch (_) {
        return null;
    }
}

function saveProjectUploadResumeState(state) {
    localStorage.setItem(projectUploadResumeStorageKey(), JSON.stringify(state));
}

function clearProjectUploadResumeState() {
    localStorage.removeItem(projectUploadResumeStorageKey());
}

async function sha256ProjectFile(file) {
    const buffer = await file.arrayBuffer();
    const digest = await crypto.subtle.digest('SHA-256', buffer);
    return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
}

async function buildProjectManifest() {
    const manifest = [];
    for (let index = 0; index < selectedProjectFileRows.length; index += 1) {
        const row = selectedProjectFileRows[index];
        setProjectUploadStatus(`Đang kiểm tra SHA-256: ${index + 1}/${selectedProjectFileRows.length}`);
        setProjectUploadProgress(index, selectedProjectFileRows.length);
        manifest.push({
            relative_path: row.relativePath,
            size: row.file.size,
            sha256: await sha256ProjectFile(row.file),
            last_modified: String(row.file.lastModified || ''),
        });
    }
    setProjectUploadProgress(selectedProjectFileRows.length, selectedProjectFileRows.length);
    return manifest;
}

async function uploadOneProjectFile(session, fileInfo, fileByPath, progressState) {
    const file = fileByPath.get(String(fileInfo.relative_path).toLocaleLowerCase('vi-VN'));
    if (!file) throw new Error(`Không tìm thấy file đã chọn: ${fileInfo.relative_path}`);
    let offset = Number(fileInfo.next_offset || 0);
    while (offset < file.size) {
        const chunk = file.slice(offset, Math.min(file.size, offset + session.chunk_size_bytes));
        let responseData = null;
        let lastError = null;
        for (let attempt = 1; attempt <= 5; attempt += 1) {
            try {
                const response = await authFetch(
                    `/api/project-upload-sessions/${encodeURIComponent(session.id)}/files/${Number(fileInfo.file_id)}`,
                    {
                        method: 'PUT',
                        headers: {'X-Upload-Offset': String(offset)},
                        body: chunk,
                    },
                );
                if (!response) throw new Error('Phiên đăng nhập đã hết hạn');
                responseData = await response.json().catch(() => ({}));
                if (response.status === 429 && attempt < 5) {
                    const retryAfterSeconds = Math.max(
                        1,
                        Number(response.headers.get('Retry-After') || 1),
                    );
                    setProjectUploadStatus(
                        `Máy chủ đang điều tiết tốc độ; tự tiếp tục sau ${retryAfterSeconds} giây...`,
                        'warning',
                    );
                    await new Promise(resolve => setTimeout(
                        resolve,
                        retryAfterSeconds * 1000,
                    ));
                    continue;
                }
                if (!response.ok) {
                    throw new Error(formatApiErrorDetail(responseData.detail || responseData.message));
                }
                break;
            } catch (error) {
                lastError = error;
                if (attempt < 5) await new Promise(resolve => setTimeout(resolve, attempt * 500));
            }
        }
        if (!responseData || responseData.status !== 'ok') throw lastError || new Error('Không tải được chunk');
        const nextOffset = Number(responseData.next_offset);
        if (!Number.isFinite(nextOffset) || nextOffset <= offset) throw new Error('Máy chủ trả offset không hợp lệ');
        progressState.doneBytes += nextOffset - offset;
        offset = nextOffset;
        setProjectUploadProgress(progressState.doneBytes, progressState.totalBytes);
        setProjectUploadStatus(
            `Đang tải ${progressState.finishedFiles + 1}/${progressState.totalFiles}: ${fileInfo.relative_path}`,
        );
    }
    progressState.finishedFiles += 1;
}

async function uploadProjectSessionFiles(session) {
    const fileByPath = new Map(
        selectedProjectFileRows.map(row => [row.relativePath.toLocaleLowerCase('vi-VN'), row.file]),
    );
    const queue = session.files.filter(item => item.state !== 'uploaded');
    const progressState = {
        doneBytes: session.files.reduce((sum, item) => sum + Number(item.next_offset || 0), 0),
        totalBytes: session.files.reduce((sum, item) => sum + Number(item.size || 0), 0),
        finishedFiles: session.files.filter(item => item.state === 'uploaded').length,
        totalFiles: session.files.length,
    };
    setProjectUploadProgress(progressState.doneBytes, progressState.totalBytes);
    let cursor = 0;
    async function worker() {
        while (cursor < queue.length) {
            const item = queue[cursor];
            cursor += 1;
            await uploadOneProjectFile(session, item, fileByPath, progressState);
        }
    }
    const workerCount = Math.min(Number(session.concurrency || 4), queue.length);
    await Promise.all(Array.from({length: workerCount}, () => worker()));
}

function projectDateValue(elementId) {
    const value = document.getElementById(elementId)?.value;
    return value ? `${value}T00:00:00` : null;
}

async function createProjectWithoutPdf(rootName) {
    const templateId = Number(document.getElementById('projectTemplateSelect')?.value || 0);
    const caseLevel = Number(document.getElementById('projectCaseLevel')?.value || 0);
    const reportMode = document.getElementById('projectReportMode')?.value || 'folder_level';
    const reportLevel = reportMode === 'folder_level'
        ? Number(document.getElementById('projectReportLevel')?.value || 0)
        : null;
    if (!templateId) return alert('Vui lòng chọn biểu mẫu.');
    if (!caseLevel) return alert('Vui lòng chọn cấp hồ sơ.');
    if (reportMode === 'folder_level' && (!reportLevel || reportLevel <= caseLevel)) {
        return alert('Cấp báo cáo phải sâu hơn cấp hồ sơ.');
    }
    const button = document.getElementById('createProjectButton');
    if (button) button.disabled = true;
    try {
        const created = await apiCall('/api/projects', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                name: document.getElementById('projectNameInput')?.value.trim() || rootName,
                root_folder_name: rootName,
                template_id: templateId,
                start_date: projectDateValue('projectStartDate'),
                end_date: projectDateValue('projectEndDate'),
                case_level: caseLevel,
                report_mode: reportMode,
                report_level: reportLevel,
                input_user_ids: typeof checkedProjectUserIds === 'function' ? checkedProjectUserIds('project-input-user') : [],
                reviewer_user_ids: typeof checkedProjectUserIds === 'function' ? checkedProjectUserIds('project-reviewer-user') : [],
            }),
        });
        if (!created) return;
        const createdName = document.getElementById('projectNameInput')?.value.trim() || rootName;
        if (typeof loadProjectList === 'function') await loadProjectList();
        finishProjectCreate(
            createdName,
            `Dự án chưa có PDF; khi có PDF, bấm vào dự án → "PDF của dự án" → "Tải thêm / cập nhật PDF" và chọn đúng folder “${rootName}”.`,
        );
        updateProjectLevelOptions();
    } finally {
        if (button) button.disabled = false;
    }
}

async function createAndUploadProject() {
    if (!selectedProjectFileRows.length) {
        const rootName = projectNoPdfRootName();
        if (projectUpdateTargetId || !rootName) {
            return alert('Vui lòng chọn folder có PDF, hoặc nhập tên folder gốc để tạo dự án chưa có PDF.');
        }
        return createProjectWithoutPdf(rootName);
    }
    const projectsList = typeof projectManagementProjects !== 'undefined' ? projectManagementProjects : [];
    const updateProject = projectUpdateTargetId
        ? projectsList.find(project => Number(project.id) === Number(projectUpdateTargetId))
        : null;
    if (projectUpdateTargetId && !updateProject) return alert('Dự án cần cập nhật không còn trong danh sách.');
    if (
        updateProject
        && String(selectedProjectRootName).toLocaleLowerCase('vi-VN')
            !== String(updateProject.root_folder_name).toLocaleLowerCase('vi-VN')
    ) {
        return alert(`Folder đã chọn là “${selectedProjectRootName}”, cần chọn đúng folder “${updateProject.root_folder_name}”.`);
    }
    const templateId = Number(document.getElementById('projectTemplateSelect')?.value || 0);
    const caseLevel = Number(document.getElementById('projectCaseLevel')?.value || 0);
    const reportMode = document.getElementById('projectReportMode')?.value || 'folder_level';
    const reportLevel = reportMode === 'folder_level'
        ? Number(document.getElementById('projectReportLevel')?.value || 0)
        : null;
    if (!updateProject && !templateId) return alert('Vui lòng chọn biểu mẫu.');
    if (!updateProject && !caseLevel) return alert('Vui lòng chọn cấp hồ sơ.');
    if (!updateProject && reportMode === 'folder_level' && (!reportLevel || reportLevel <= caseLevel)) {
        return alert('Cấp báo cáo phải sâu hơn cấp hồ sơ.');
    }

    const button = document.getElementById('createProjectButton');
    if (button) button.disabled = true;
    // Tên hiện trong câu báo khi tạo xong (máy chủ lấy tên folder khi bỏ trống tên dự án).
    const createdProjectName = document.getElementById('projectNameInput')?.value.trim() || selectedProjectRootName;
    try {
        const manifest = await buildProjectManifest();
        let resume = getProjectUploadResumeState();
        const targetProjectId = updateProject ? Number(updateProject.id) : null;
        if (
            !resume
            || resume.root_name !== selectedProjectRootName
            || (targetProjectId && Number(resume.project_id) !== targetProjectId)
        ) {
            let projectId = targetProjectId;
            if (!projectId) {
                const created = await apiCall('/api/projects', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        name: document.getElementById('projectNameInput')?.value.trim() || null,
                        root_folder_name: selectedProjectRootName,
                        template_id: templateId,
                        start_date: projectDateValue('projectStartDate'),
                        end_date: projectDateValue('projectEndDate'),
                        case_level: caseLevel,
                        report_mode: reportMode,
                        report_level: reportLevel,
                        input_user_ids: typeof checkedProjectUserIds === 'function' ? checkedProjectUserIds('project-input-user') : [],
                        reviewer_user_ids: typeof checkedProjectUserIds === 'function' ? checkedProjectUserIds('project-reviewer-user') : [],
                    }),
                });
                if (!created) return;
                projectId = Number(created.project_id);
            }
            resume = {
                project_id: projectId,
                client_session_key: `browser-${crypto.randomUUID()}`,
                root_name: selectedProjectRootName,
            };
            saveProjectUploadResumeState(resume);
        }

        setProjectUploadStatus('Đang đối chiếu manifest với máy chủ...');
        const sessionData = await apiCall(`/api/projects/${resume.project_id}/upload-sessions`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                client_session_key: resume.client_session_key,
                files: manifest,
            }),
        });
        if (!sessionData) return;
        const session = sessionData.session;
        const removal = session.removal && Number(session.removal.pdf_count || 0) ? session.removal : null;
        if (removal && !confirm(projectRemovalConfirmText(removal))) {
            clearProjectUploadResumeState();
            setProjectUploadStatus('Đã hủy cập nhật: chưa tải và chưa xóa PDF nào.', 'warning');
            return;
        }
        setProjectUploadStatus(
            `Máy chủ yêu cầu tải ${session.requested_files.toLocaleString('vi-VN')}/${session.total_files.toLocaleString('vi-VN')} PDF.`,
        );
        await uploadProjectSessionFiles(session);
        setProjectUploadStatus('Đang hoàn tất và kiểm tra dữ liệu trên máy chủ...');
        const finalized = await apiCall(
            `/api/project-upload-sessions/${encodeURIComponent(session.id)}/finalize`,
            {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirm_removal: Boolean(removal)}),
            },
        );
        if (!finalized) return;
        clearProjectUploadResumeState();
        setProjectUploadProgress(1, 1);
        const doneText = projectUploadDoneText(finalized.session);
        setProjectUploadStatus(doneText, 'success');
        if (typeof loadProjectList === 'function') await loadProjectList();
        if (updateProject) finishProjectFolderUpdate(`Đã cập nhật PDF cho dự án “${updateProject.name}”. ${doneText}`);
        else finishProjectCreate(createdProjectName, doneText);
    } catch (error) {
        setProjectUploadStatus(`Tạm dừng: ${error.message}. Chọn lại cùng folder để tiếp tục.`, 'danger');
    } finally {
        if (button) button.disabled = false;
    }
}
