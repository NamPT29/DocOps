let formDataCache = {};
let uploadedFilesQueue = [];
let iframeCurrentIndex = -1;
let currentPdfObjectUrl = null;
let currentPdfBlob = null;
// Mặc định ẩn thanh công cụ của trình xem PDF (kèm cột ảnh thu nhỏ): Chrome tính "vừa bề ngang" lúc cột ảnh
// đang mở rồi không tính lại, nên trang chỉ còn khoảng một nửa khung. Ẩn đi thì trang rộng 100% khung.
const PDF_TOOLBAR_STORAGE_KEY = 'entryPdfToolbar';
let pdfToolbarShown = null;

function isPdfToolbarShown() {
    if (pdfToolbarShown === null) {
        try { pdfToolbarShown = localStorage.getItem(PDF_TOOLBAR_STORAGE_KEY) === '1'; } catch (_) { pdfToolbarShown = false; }
    }
    return pdfToolbarShown;
}

function pdfViewFragment() {
    return isPdfToolbarShown() ? '#view=FitH' : '#toolbar=0&navpanes=0&view=FitH';
}

function restorePdfToolbarButton() {
    const button = document.getElementById('pdfToolbarBtn');
    if (!button) return;
    const shown = isPdfToolbarShown();
    button.textContent = shown ? 'Ẩn công cụ PDF' : 'Hiện công cụ PDF';
    button.setAttribute('aria-pressed', shown ? 'true' : 'false');
}

function showPdfBlob(iframe) {
    if (!iframe || !currentPdfBlob) return;
    // Tạo URL mới để trình xem nạp lại với tham số mới (chỉ đổi phần sau dấu # thì không nạp lại).
    if (currentPdfObjectUrl) URL.revokeObjectURL(currentPdfObjectUrl);
    currentPdfObjectUrl = URL.createObjectURL(currentPdfBlob);
    iframe.src = currentPdfObjectUrl + pdfViewFragment();
}

function togglePdfToolbar() {
    pdfToolbarShown = !isPdfToolbarShown();
    try { localStorage.setItem(PDF_TOOLBAR_STORAGE_KEY, pdfToolbarShown ? '1' : '0'); } catch (_) { /* chỉ là tiện ích */ }
    restorePdfToolbarButton();
    showPdfBlob(document.getElementById('pdfIframe'));
}
let activeDocumentRelativePath = null;
let activeDocumentFolderPath = null;
let activeQueueFolderKey = null;
let relativePathObserver = null;

function normalizePdfUrl(url) {
    if (!url) return null;
    if (url.startsWith('/uploads/')) {
        return '/api/files/' + url.substring('/uploads/'.length);
    }
    return url;
}

function normalizeQueuePath(path) {
    return String(path || '').replace(/\\/g, '/').replace(/^\/+|\/+$/g, '');
}

function getQueuePathTail(path) {
    const parts = normalizeQueuePath(path).split('/').filter(Boolean);
    return parts[parts.length - 1] || '';
}

function getQueueDocumentName(file) {
    return getQueuePathTail(file?.name || file?.relative_path) || 'Tài liệu không tên';
}

// Thư mục hiện trong danh sách tệp: dự án theo hộp thì chia tới từng thư mục hồ sơ trong hộp
// (cùng quy tắc thư mục bìa getCoverFolder ở form_renderer.js); trang không nạp form_renderer.js
// thì giữ thư mục hộp.
function getQueueFolderPath(file) {
    const folderPath = normalizeQueuePath(file?.folder_group);
    if (!folderPath || folderPath === '__ROOT__') return folderPath;
    return typeof getCoverFolder === 'function' ? normalizeQueuePath(getCoverFolder(file)) : folderPath;
}

// Nhãn thư mục: hồ sơ trong hộp ghi "Hộp <hộp> / <hồ sơ>", còn lại ghi tên thư mục cuối.
function getQueueFolderLabel(folderPath, boxPath) {
    const path = normalizeQueuePath(folderPath);
    const box = normalizeQueuePath(boxPath);
    if (box && path !== box && path.startsWith(`${box}/`)) {
        return { name: path.slice(box.length + 1), box: getQueuePathTail(box) };
    }
    return { name: getQueuePathTail(path), box: '' };
}

function getQueueFolderKey(file) {
    const folderPath = getQueueFolderPath(file);
    if (!folderPath || folderPath === '__ROOT__') return null;
    return `${file.template_id || 0}::${folderPath}`;
}

function getLinkedPdfPathConfig() {
    const config = window.activeTemplateConfig?.linked_pdf_path;
    const col = Number(config?.col);
    if (config?.enabled !== true || !Number.isInteger(col) || col < 1) return null;
    const parsedLevels = Number(config.folder_levels);
    return {
        col,
        folderLevels: Number.isInteger(parsedLevels) ? Math.min(20, Math.max(0, parsedLevels)) : 0,
    };
}

function formatLinkedPdfPath(path, folderLevels) {
    const normalized = normalizeQueuePath(path);
    if (!normalized || folderLevels === 0) return normalized;
    const parts = normalized.split('/');
    return parts.slice(-Math.min(parts.length, folderLevels + 1)).join('/');
}

function applyDocumentRelativePathToForm() {
    const config = getLinkedPdfPathConfig();
    if (!config) return false;
    const input = document.getElementById(`col_${config.col - 1}`);
    if (!input) return false;
    const value = formatLinkedPdfPath(activeDocumentRelativePath, config.folderLevels);
    if (input.value !== value) {
        input.value = value;
        if (typeof Event === 'function') {
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }
    return true;
}

function setActiveDocumentRelativePath(relativePath, waitForTemplateRender = false) {
    activeDocumentRelativePath = typeof relativePath === 'string'
        ? normalizeQueuePath(relativePath)
        : null;
    if (relativePathObserver) {
        relativePathObserver.disconnect();
        relativePathObserver = null;
    }
    if (!waitForTemplateRender && applyDocumentRelativePathToForm()) return;
    if (!activeDocumentRelativePath) return;
    if (!waitForTemplateRender && !getLinkedPdfPathConfig()) return;

    const formContainer = document.getElementById('form-container');
    if (!formContainer || typeof MutationObserver === 'undefined') return;
    relativePathObserver = new MutationObserver(() => {
        if (applyDocumentRelativePathToForm() || !getLinkedPdfPathConfig()) {
            relativePathObserver.disconnect();
            relativePathObserver = null;
        }
    });
    relativePathObserver.observe(formContainer, { childList: true, subtree: true });
}

function saveQueueState() {
    if (!currentUser) return;
    const activeFile = uploadedFilesQueue[iframeCurrentIndex] || null;
    const persistedQueue = uploadedFilesQueue.filter(file => file.temporary_view !== true);
    const persistedIndex = activeFile && activeFile.temporary_view !== true
        ? persistedQueue.indexOf(activeFile)
        : -1;
    localStorage.setItem(`pdfQueue_${currentUser.username}`, JSON.stringify(persistedQueue));
    localStorage.setItem(`pdfIndex_${currentUser.username}`, persistedIndex);
}

function showEmptyPdfQueueState(message = 'Chưa có tài liệu trong hàng chờ.') {
    iframeCurrentIndex = -1;
    if (typeof setActivePdfDraftFile === 'function') setActivePdfDraftFile(null);
    activeDocumentRelativePath = null;
    activeDocumentFolderPath = null;
    activeQueueFolderKey = null;
    window.pdfLinkState.setLinked(false);
    const iframe = document.getElementById('pdfIframe');
    const placeholder = document.getElementById('pdfPlaceholder');
    if (iframe) iframe.style.display = 'none';
    if (placeholder) {
        placeholder.style.display = 'block';
        placeholder.innerHTML = message;
    }
    updatePdfLinkUI();
}

function clearTemporaryPdfView() {
    const activeFile = uploadedFilesQueue[iframeCurrentIndex] || null;
    const activeWasTemporary = activeFile?.temporary_view === true;
    const originalLength = uploadedFilesQueue.length;
    uploadedFilesQueue = uploadedFilesQueue.filter(file => file.temporary_view !== true);
    if (uploadedFilesQueue.length === originalLength) return false;

    iframeCurrentIndex = activeFile && !activeWasTemporary
        ? uploadedFilesQueue.indexOf(activeFile)
        : -1;
    saveQueueState();
    renderFileQueue();

    if (iframeCurrentIndex >= 0) return true;
    if (uploadedFilesQueue.length > 0) {
        selectFileFromQueue(0, { allowSubmissionNavigation: false });
        return true;
    }

    showEmptyPdfQueueState();
    return true;
}

function restoreQueue() {
    if (!currentUser) return;
    try {
        const storedQueue = localStorage.getItem(`pdfQueue_${currentUser.username}`);
        const storedIndex = localStorage.getItem(`pdfIndex_${currentUser.username}`);
        if (storedQueue) {
            uploadedFilesQueue = JSON.parse(storedQueue);
            if (storedIndex !== null) {
                iframeCurrentIndex = parseInt(storedIndex);
            }
            if (uploadedFilesQueue.length > 0) {
                renderFileQueue();
                if (iframeCurrentIndex >= 0 && iframeCurrentIndex < uploadedFilesQueue.length) {
                    selectFileFromQueue(iframeCurrentIndex, { allowSubmissionNavigation: false });
                }
            }
        }
    } catch (e) {
        console.error("Lỗi phục hồi hàng chờ:", e);
    }
}

function openQueueFolder(folderKey) {
    activeQueueFolderKey = folderKey || null;
    renderFileQueue();
}

function isQueueFileCompleted(file) {
    const reviewStatus = typeof file?.review_status === 'string' ? file.review_status : '';
    return reviewStatus.length > 0 ? reviewStatus === 'completed' : file?.completed === true;
}

// XC2 (D16): danh sách mở từ một bản nhập (có trạng thái kiểm) đếm file đã kiểm: chờ người nhập xác nhận hoặc hoàn
// thành. Danh sách nhập thường đếm file đã nhập như cũ.
const QUEUE_REVIEWED_STATUSES = ['pending_input_confirmation', 'completed'];

function isQueueReviewList(files) {
    return files.some(file => typeof file?.review_status === 'string' && file.review_status.length > 0);
}

function queueDoneCount(files) {
    const list = Array.isArray(files) ? files : [];
    if (isQueueReviewList(list)) return list.filter(file => QUEUE_REVIEWED_STATUSES.includes(file?.review_status)).length;
    return list.filter(isQueueFileCompleted).length;
}

function queueProgressPercent(files) {
    const list = Array.isArray(files) ? files : [];
    if (list.length === 0) return 0;
    return Math.round((queueDoneCount(list) * 100) / list.length);
}

function queueProgressText(files) {
    const list = Array.isArray(files) ? files : [];
    return `${isQueueReviewList(list) ? 'Đã kiểm' : 'Đã nhập'} ${queueDoneCount(list)}/${list.length}`;
}

function appendQueueFileRow(fileQueueList, file, index) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'list-group-item list-group-item-action d-flex align-items-center';
    btn.style.fontSize = '0.9rem';
    btn.title = file.relative_path || file.name;

    const reviewStatus = typeof file.review_status === 'string' ? file.review_status : '';
    const isReviewFile = reviewStatus.length > 0;
    const isCompleted = isQueueFileCompleted(file);
    const statusBadge = document.createElement('span');
    const isAwaitingInput = reviewStatus === 'pending_input_confirmation';
    // Bản nháp người nhập chưa nộp: người kiểm duyệt chưa mở được, không ghi "Chờ kiểm duyệt".
    const isUnsubmittedDraft = reviewStatus === 'draft';
    statusBadge.className = isCompleted
        ? 'badge bg-success me-2'
        : (isAwaitingInput ? 'badge bg-info text-dark me-2'
            : (isReviewFile && !isUnsubmittedDraft ? 'badge bg-warning text-dark me-2' : 'badge bg-secondary me-2'));
    statusBadge.textContent = isReviewFile
        ? (isCompleted ? 'Hoàn thành'
            : (isAwaitingInput ? 'Chờ người nhập xác nhận' : (isUnsubmittedDraft ? 'Chưa nộp duyệt' : 'Chờ kiểm duyệt')))
        : (isCompleted ? 'Đã nhập' : 'Chưa nhập');

    const icon = document.createElement('i');
    icon.className = 'fas fa-file-pdf text-danger me-2';
    const textSpan = document.createElement('span');
    textSpan.className = 'text-truncate flex-grow-1 text-start';
    textSpan.innerText = getQueueDocumentName(file);
    if (isCompleted) textSpan.classList.add('text-success', 'text-decoration-line-through');

    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'btn-close btn-close-sm ms-2';
    removeBtn.style.fontSize = '0.6rem';
    removeBtn.onclick = event => {
        event.stopPropagation();
        uploadedFilesQueue.splice(index, 1);
        if (iframeCurrentIndex === index) {
            if (uploadedFilesQueue.length > 0) {
                selectFileFromQueue(Math.min(index, uploadedFilesQueue.length - 1), { allowSubmissionNavigation: false });
            } else {
                iframeCurrentIndex = -1;
                activeDocumentRelativePath = null;
                activeDocumentFolderPath = null;
                activeQueueFolderKey = null;
                document.getElementById('pdfIframe').style.display = 'none';
                document.getElementById('pdfPlaceholder').style.display = 'block';
                document.getElementById('pdfPlaceholder').innerHTML = 'Chưa có tài liệu nào được tải lên.<br>Vui lòng chọn file PDF hoặc hình ảnh ở cột bên trái.';
                updatePdfLinkUI();
            }
        } else if (iframeCurrentIndex > index) {
            iframeCurrentIndex--;
        }
        saveQueueState();
        renderFileQueue();
    };

    btn.appendChild(statusBadge);
    btn.appendChild(icon);
    btn.appendChild(textSpan);
    if (window.EmployeeOcr) window.EmployeeOcr.appendStatus(btn, file);
    btn.appendChild(removeBtn);
    if (iframeCurrentIndex === index) {
        btn.classList.add('active');
        if (isCompleted) textSpan.classList.remove('text-success');
    }
    btn.onclick = () => selectFileFromQueue(index);
    fileQueueList.appendChild(btn);
}

function renderFileQueue() {
    const fileQueueList = document.getElementById('fileQueueList');
    const breadcrumb = document.getElementById('queueExplorerCurrentFolder');
    if (!fileQueueList) return;
    fileQueueList.innerHTML = '';

    const folders = new Map();
    uploadedFilesQueue.forEach((file, index) => {
        const key = getQueueFolderKey(file);
        if (!key) return;
        if (!folders.has(key)) {
            folders.set(key, {
                key,
                path: getQueueFolderPath(file),
                boxPath: normalizeQueuePath(file.folder_group),
                templateName: file.template_name || 'Không xác định',
                entries: [],
            });
        }
        folders.get(key).entries.push({ file, index });
    });

    if (activeQueueFolderKey && !folders.has(activeQueueFolderKey)) activeQueueFolderKey = null;
    if (breadcrumb) {
        const active = activeQueueFolderKey ? folders.get(activeQueueFolderKey) : null;
        const label = active ? getQueueFolderLabel(active.path, active.boxPath) : null;
        breadcrumb.textContent = label ? ` / ${label.box ? `${label.box} / ` : ''}${label.name}` : '';
    }
    const progress = document.getElementById('queueProgress');
    if (progress) {
        const scope = activeQueueFolderKey
            ? folders.get(activeQueueFolderKey).entries.map(entry => entry.file)
            : uploadedFilesQueue;
        progress.textContent = scope.length > 0 ? queueProgressText(scope) : '';
        const bar = document.getElementById('queueProgressBar');
        if (bar) bar.style.width = `${queueProgressPercent(scope)}%`;
    }

    if (!activeQueueFolderKey) {
        Array.from(folders.values())
            .sort((a, b) => a.path.localeCompare(b.path, 'vi', { numeric: true }))
            .forEach(folder => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'list-group-item list-group-item-action d-flex align-items-center text-start';
                btn.title = folder.path;
                btn.onclick = () => openQueueFolder(folder.key);

                const icon = document.createElement('i');
                icon.className = 'fas fa-folder text-warning fs-4 me-2';
                const labels = document.createElement('span');
                labels.className = 'text-truncate flex-grow-1';
                const name = document.createElement('span');
                name.className = 'd-block fw-semibold text-truncate';
                const label = getQueueFolderLabel(folder.path, folder.boxPath);
                name.textContent = label.name || '(folder gốc)';
                const template = document.createElement('small');
                template.className = 'd-block text-muted text-truncate';
                template.textContent = label.box ? `Hộp ${label.box}` : folder.templateName;
                const count = document.createElement('span');
                count.className = 'badge bg-secondary rounded-pill';
                const done = queueDoneCount(folder.entries.map(entry => entry.file));
                count.textContent = `${done}/${folder.entries.length}`;
                if (done === folder.entries.length) count.className = 'badge bg-success rounded-pill';
                count.title = queueProgressText(folder.entries.map(entry => entry.file));
                labels.appendChild(name);
                labels.appendChild(template);
                btn.appendChild(icon);
                btn.appendChild(labels);
                btn.appendChild(count);
                fileQueueList.appendChild(btn);
            });

        uploadedFilesQueue.forEach((file, index) => {
            if (!getQueueFolderKey(file)) appendQueueFileRow(fileQueueList, file, index);
        });
    } else {
        const back = document.createElement('button');
        back.type = 'button';
        back.className = 'list-group-item list-group-item-action fw-semibold text-primary queue-back-item';
        back.innerHTML = '<i class="fas fa-level-up-alt me-2"></i>Về danh sách folder';
        back.onclick = () => openQueueFolder(null);
        fileQueueList.appendChild(back);
        folders.get(activeQueueFolderKey).entries.forEach(({ file, index }) => {
            appendQueueFileRow(fileQueueList, file, index);
        });
    }

    if (uploadedFilesQueue.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'list-group-item text-muted small';
        empty.textContent = 'Chưa có tài liệu trong hàng chờ.';
        fileQueueList.appendChild(empty);
    }
}


let isEditingFromList = false;

const ENTRY_FOCUS_STORAGE_KEY = 'entryPdfFocus';

// Chế độ "PDF toàn khung": ẩn cột danh sách tệp để PDF chiếm hết bề ngang bên trái.
function setEntryFocus(enabled) {
    const row = document.getElementById('entryPdfRow');
    if (!row) return;
    row.classList.toggle('entry-focus', enabled);
    const button = document.getElementById('entryFocusBtn');
    if (button) {
        button.textContent = enabled ? 'Hiện danh sách tệp' : 'Ẩn danh sách tệp (PDF to)';
        button.setAttribute('aria-pressed', enabled ? 'true' : 'false');
    }
    try { localStorage.setItem(ENTRY_FOCUS_STORAGE_KEY, enabled ? '1' : '0'); } catch (_) { /* chỉ là tiện ích */ }
}

function toggleEntryFocus() {
    const row = document.getElementById('entryPdfRow');
    if (row) setEntryFocus(!row.classList.contains('entry-focus'));
}

function restoreEntryFocus() {
    let saved = null;
    try { saved = localStorage.getItem(ENTRY_FOCUS_STORAGE_KEY); } catch (_) { saved = null; }
    setEntryFocus(saved === '1');
}

function updatePdfCurrentName(file) {
    const label = document.getElementById('pdfCurrentName');
    if (label) label.textContent = file ? getQueueDocumentName(file) : '';
}

function togglePdfLink() {
    window.pdfLinkState.toggle();
    updatePdfLinkUI();
}

function updatePdfLinkUI() {
    const btn = document.getElementById('pdfLinkBtn');
    const text = document.getElementById('pdfLinkText');
    const folderBadge = document.getElementById('folderLinkBadge');
    const folderText = document.getElementById('folderLinkText');
    if (!btn || !text) return;
    
    if (window.pdfLinkState.isLinked()) {
        btn.classList.remove('btn-outline-secondary');
        btn.classList.add('btn-success');
        text.innerText = 'Đã liên kết PDF';
    } else {
        btn.classList.remove('btn-success');
        btn.classList.add('btn-outline-secondary');
        text.innerText = 'Không liên kết PDF';
    }
    if (folderText) folderText.innerText = activeDocumentFolderPath
        ? getQueuePathTail(activeDocumentFolderPath)
        : 'Chưa có folder';
    if (folderBadge) folderBadge.title = activeDocumentFolderPath || 'PDF này không có metadata folder';
}

// Tệp đã nhập được chọn mà không mở bản đã lưu (Làm mới, chọn do chương trình, tệp đã nhập chưa rõ mã bản nhập):
// khóa form, ẩn nút lưu, nhắc bấm tên tệp để xem bản đã lưu; không nhập mới đè lên tệp đã nhập (người dùng 08/12/2026).
function setEnteredFileLock(locked) {
    window.enteredFileLocked = locked;
    document.querySelectorAll('#dataForm input, #dataForm textarea, #dataForm select').forEach(input => {
        input.disabled = locked;
    });
    const actions = document.getElementById('actionButtonsRow');
    if (actions) actions.classList.toggle('d-none', locked);
    const clearButton = document.getElementById('clearFormBtn');
    if (clearButton) clearButton.classList.toggle('d-none', locked);
    const notice = document.getElementById('enteredFileNotice');
    if (notice) notice.classList.toggle('d-none', !locked);
}

const UNSUBMITTED_REVIEW_MESSAGE = 'Bản nhập này người nhập chưa nộp duyệt nên chưa kiểm tra được. '
    + 'Người nhập cần bấm Nộp duyệt trong tab "Hồ sơ đã nhập".';

// SN1/SN3: "Số của văn bản" đề xuất = số của file văn bản gần nhất phía trước cùng bộ + 1 (máy chủ tính).
// Chỉ cho tệp chưa nhập ở hàng chờ nhập. Từ SN3 (người dùng 08/12/2026: "fix lại số cho đề xuất như ngày và
// người kí") số chỉ hiện trong danh sách gợi ý khi bấm vào ô, không tự điền.
// SN2: gợi ý cho Ngày ký (ngày của file trước) và Người ký (2 người gần nhất): bấm hoặc chuyển tới ô thì hiện danh sách
// ngay dưới ô, chọn thì điền; không tự điền. Đổi tệp thì xóa gợi ý cũ. Ô biểu mẫu là <textarea> nên không dùng được
// <datalist> (SN2d): tự dựng danh sách bằng nút Bootstrap.
let entryChoiceValues = {};

function hideEntryChoiceMenu() {
    document.querySelectorAll('[data-entry-choice-menu]').forEach(menu => menu.remove());
}

function clearEntryChoices() {
    entryChoiceValues = {};
    hideEntryChoiceMenu();
    document.querySelectorAll('#dataForm [data-entry-choices]').forEach(input => {
        if (input.dataset?.entryChoices) delete input.dataset.entryChoices;
    });
}

function pickEntryChoice(input, value) {
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    hideEntryChoiceMenu();
}

function showEntryChoicePicker(event) {
    const input = event.currentTarget;
    const values = entryChoiceValues[input.name];
    hideEntryChoiceMenu();
    if (!input.dataset.entryChoices || !Array.isArray(values) || !values.length) return;
    const menu = document.createElement('div');
    menu.className = 'list-group mt-1 shadow-sm';
    menu.dataset.entryChoiceMenu = 'true';
    values.forEach(value => {
        const option = document.createElement('button');
        option.type = 'button';
        option.className = 'list-group-item list-group-item-action py-1 small';
        option.textContent = String(value);
        option.title = 'Gợi ý từ file trước, bấm để điền';
        // Giữ focus ở ô nhập để blur không đóng danh sách trước khi click xong.
        option.addEventListener('mousedown', mouseEvent => mouseEvent.preventDefault());
        option.addEventListener('click', () => pickEntryChoice(input, String(value)));
        menu.appendChild(option);
    });
    input.insertAdjacentElement('afterend', menu);
}

function applyEntryChoices(choices) {
    Object.entries(choices || {}).forEach(([field, values]) => {
        const input = document.querySelector(`#dataForm [name="${field}"]`);
        if (!input || input.disabled || input.readOnly || !Array.isArray(values) || !values.length) return;
        entryChoiceValues[field] = values.map(String);
        input.dataset.entryChoices = 'true';
        if (!input.dataset.entryChoicePicker) {
            input.dataset.entryChoicePicker = 'true';
            input.addEventListener('click', showEntryChoicePicker);
            input.addEventListener('focus', showEntryChoicePicker);
            input.addEventListener('blur', hideEntryChoiceMenu);
            input.addEventListener('keydown', keyEvent => { if (keyEvent.key === 'Escape') hideEntryChoiceMenu(); });
        }
    });
}

async function applyDocumentNumberSuggestion(file) {
    const editing = () => typeof currentEditingId !== 'undefined' && currentEditingId !== null;
    clearEntryChoices();
    if (!file?.uuid || file.temporary_view || file.review_status || isQueueFileCompleted(file) || editing()) return false;
    let result = null;
    try {
        const response = await authFetch(`/api/files/${encodeURIComponent(file.uuid)}/number-suggestion`);
        if (!response || !response.ok) return false;
        result = (await response.json()).data;
    } catch (error) {
        return false;
    }
    if (uploadedFilesQueue[iframeCurrentIndex] !== file || editing()) return false;
    // SN3: Số của văn bản cũng chỉ gợi ý khi bấm vào ô (số file trước + 1), không tự điền.
    const choices = { ...(result?.choices || {}) };
    if (result?.field && result?.value) choices[result.field] = [String(result.value)];
    applyEntryChoices(choices);
    return Boolean(result?.field && result?.value);
}

// SN4: sau Lưu nháp hiện nút "Hồ sơ tiếp theo" (đang được chọn sẵn, Enter là bấm). Tệp kế tiếp là tệp chưa nhập
// sau tệp đang mở trong cùng hồ sơ; hết thì tệp chưa nhập khác của hồ sơ đó, rồi của cả hàng chờ.
function nextQueueFileIndex(from = iframeCurrentIndex) {
    const current = uploadedFilesQueue[from];
    const folderKey = current ? getQueueFolderKey(current) : null;
    const open = uploadedFilesQueue
        .map((file, index) => ({ file, index }))
        .filter(({ file, index }) => index !== from && file && file.temporary_view !== true && !isQueueFileCompleted(file));
    const sameFolder = open.filter(({ file }) => getQueueFolderKey(file) === folderKey);
    const next = sameFolder.find(({ index }) => index > from) || sameFolder[0] || open[0];
    return next ? next.index : -1;
}

function hideNextFileButton() {
    const bar = document.getElementById('nextFileBar');
    if (bar) bar.classList.add('d-none');
}

function showNextFileButton() {
    const bar = document.getElementById('nextFileBar');
    const button = document.getElementById('nextFileBtn');
    if (!bar || !button) return false;
    const next = nextQueueFileIndex();
    bar.classList.remove('d-none');
    button.disabled = next < 0;
    button.textContent = next < 0
        ? 'Đã nhập hết tệp trong hàng chờ'
        : `Hồ sơ tiếp theo: ${getQueueDocumentName(uploadedFilesQueue[next])} (Enter)`;
    if (next >= 0 && typeof button.focus === 'function') button.focus();
    return true;
}

function goToNextQueueFile() {
    const next = nextQueueFileIndex();
    hideNextFileButton();
    if (next < 0) return false;
    selectFileFromQueue(next, { allowSubmissionNavigation: false });
    return true;
}

async function selectFileFromQueue(index, { allowSubmissionNavigation = true } = {}) {
    if (index < 0 || index >= uploadedFilesQueue.length) return;
    hideNextFileButton();
    // Trang kiểm duyệt: bản nháp chưa nộp thì máy chủ không cho người kiểm mở; báo rõ thay vì lỗi quyền.
    if (allowSubmissionNavigation && uploadedFilesQueue[index]?.review_status === 'draft') {
        alert(UNSUBMITTED_REVIEW_MESSAGE);
        return;
    }
    const previousFile = uploadedFilesQueue[iframeCurrentIndex] || null;
    if (previousFile && typeof setActivePdfDraftFile === 'function') setActivePdfDraftFile(previousFile);
    if (previousFile && typeof saveFormDraft === 'function') saveFormDraft();
    const file = uploadedFilesQueue[index];
    if (window.EmployeeOcr) window.EmployeeOcr.selectionStarted(file);
    const previousDraftIdentity = window.activePdfDraftIdentity || (typeof getPdfDraftIdentity === 'function'
        ? getPdfDraftIdentity(previousFile)
        : null);
    if (typeof setActivePdfDraftFile === 'function') setActivePdfDraftFile(file);
    iframeCurrentIndex = index;
    saveQueueState();
    activeQueueFolderKey = getQueueFolderKey(file);
    activeDocumentFolderPath = file.folder_group && file.folder_group !== '__ROOT__'
        ? getQueueFolderPath(file)
        : null;
    const iframe = document.getElementById('pdfIframe');
    const placeholder = document.getElementById('pdfPlaceholder');
    updatePdfCurrentName(file);

    const protectedUrl = normalizePdfUrl(file.url);
    if (!protectedUrl) return;
    placeholder.style.display = 'block';
    placeholder.textContent = 'Đang tải tài liệu...';
    iframe.style.display = 'none';

    try {
        const response = await authFetch(protectedUrl);
        if (!response) return;
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const blob = await response.blob();
        currentPdfBlob = blob;
        showPdfBlob(iframe);
    } catch (error) {
        placeholder.textContent = 'Không thể tải tài liệu.';
        console.error('Lỗi tải tài liệu:', error);
        return;
    }
    iframe.onload = () => {
        placeholder.style.display = 'none';
        iframe.style.display = 'block';
    };
    
    // Auto-switch template if needed
    let templateChanged = false;
    if (file.template_id && window.activeTemplateId !== undefined && parseInt(file.template_id) !== parseInt(window.activeTemplateId)) {
        const select = document.getElementById('templateSelect');
        if (select) {
            templateChanged = true;
            select.value = file.template_id;
            select.dispatchEvent(new Event('change'));
        }
    }
    
    // Bấm tệp đã nhập: mở lại bản nhập đã lưu (như Xem/Sửa). Bấm sang tệp chưa nhập trong lúc đang
    // xem một bản đã lưu: thoát chế độ xem để nhập mới, không ghi nhầm vào bản đang xem.
    const opensSubmission = allowSubmissionNavigation
        && Boolean(file.submission_id)
        && typeof editSubmission === 'function'
        && (isEditingFromList || isQueueFileCompleted(file));
    // Chỉ thoát bản do chính danh sách tệp mở ra; bản mở từ Xem/Sửa hay trang kiểm duyệt giữ nguyên
    // (thoát sẽ trả khóa chỉnh sửa, lưu sau đó báo "Thiếu mã khóa chỉnh sửa").
    if (allowSubmissionNavigation && !opensSubmission && !file.submission_id
        && typeof currentEditingId !== 'undefined' && currentEditingId !== null
        && window.queueOpenedSubmissionId === currentEditingId
        && typeof cancelEdit === 'function') {
        window.queueOpenedSubmissionId = null;
        cancelEdit();
    }

    const editingSaved = typeof currentEditingId !== 'undefined' && currentEditingId !== null;
    if (!opensSubmission && !file.review_status && isQueueFileCompleted(file) && !editingSaved) {
        setEnteredFileLock(true);
    } else if (window.enteredFileLocked) {
        setEnteredFileLock(false);
    }

    // Switch the draft scope together with the reference PDF. A same-PDF
    // selection is intentionally a no-op so an in-progress form stays intact.
    if (previousDraftIdentity !== window.activePdfDraftIdentity
        && !templateChanged
        && typeof applyDraftForActivePdf === 'function') {
        applyDraftForActivePdf();
    }
    setActiveDocumentRelativePath(file.relative_path || null, templateChanged);
    // Tự động liên kết file PDF này với form đang nhập
    window.pdfLinkState.setLinked(true);
    updatePdfLinkUI();
    renderFileQueue();
    
    // Only a deliberate click in the review queue may navigate to another
    if (window.EmployeeOcr) void window.EmployeeOcr.selected(file);
    // submission. Programmatic selections while opening a review must stay on
    // the submission requested by the user.
    if (!opensSubmission) void applyDocumentNumberSuggestion(file);
    if (opensSubmission && typeof currentEditingId !== 'undefined' && currentEditingId != file.submission_id) {
        // Chỉ bản mở từ hàng chờ nhập liệu mới được thoát khi sang tệp chưa nhập; tệp kiểm duyệt thì không.
        window.queueOpenedSubmissionId = file.review_status ? null : file.submission_id;
        setTimeout(() => {
            editSubmission(file.submission_id);
        }, 0);
    }
}

async function fetchMyQueue() {
    try {
        const btn = document.getElementById('btnFetchQueue');
        if(btn) btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang tải...';
        
        const res = await authFetch('/api/documents/my-queue');
        if (!res) return;
        const data = await res.json();
        
        if (data.status === 'ok') {
            const queueGroups = data.data;
            const currentQueueUuids = new Set();
            queueGroups.forEach(group => {
                if (group.files) {
                    group.files.forEach(doc => {
                        if (doc.uuid) currentQueueUuids.add(String(doc.uuid));
                    });
                }
            });

            const activeFile = uploadedFilesQueue[iframeCurrentIndex] || null;
            uploadedFilesQueue = uploadedFilesQueue.filter(file => {
                if (file.temporary_view === true) return false;
                // Nếu là file được giao từ server (có template_id) 
                // nhưng lại không nằm trong danh sách queue mới nhất thì xóa khỏi hàng chờ
                if (file.template_id !== undefined && file.template_id !== null) {
                    return file.uuid && currentQueueUuids.has(String(file.uuid));
                }
                
                return true;
            });
            iframeCurrentIndex = activeFile && uploadedFilesQueue.includes(activeFile)
                ? uploadedFilesQueue.indexOf(activeFile)
                : -1;
            if (queueGroups.length === 0) {
                alert("Bạn không có tài liệu nào đang chờ xử lý.");
            } else {
                let added = 0;
                queueGroups.forEach(group => {
                    group.files.forEach(doc => {
                        const existingFile = uploadedFilesQueue.find(f => f.url === doc.url);
                        if (existingFile) {
                            existingFile.name = doc.name;
                            existingFile.uuid = doc.uuid;
                            existingFile.relative_path = doc.relative_path || null;
                            existingFile.folder_group = doc.folder_group || null;
                            existingFile.template_id = group.template_id;
                            existingFile.template_name = group.template_name;
                            existingFile.temporary_view = false;
                            existingFile.completed = doc.entered === true;
                        } else {
                            uploadedFilesQueue.push({
                                name: doc.name,
                                url: doc.url,
                                uuid: doc.uuid,
                                relative_path: doc.relative_path || null,
                                folder_group: doc.folder_group || null,
                                template_id: group.template_id,
                                template_name: group.template_name,
                                temporary_view: false,
                                completed: doc.entered === true,
                            });
                            added++;
                        }
                    });
                });
                
                uploadedFilesQueue.sort((a, b) => {
                    const templateOrder = (a.template_id || 0) - (b.template_id || 0);
                    if (templateOrder !== 0) return templateOrder;
                    return (a.relative_path || a.name).localeCompare(
                        b.relative_path || b.name,
                        'vi'
                    );
                });
                
                if (added > 0) {
                    alert(`Đã nhận thêm ${added} tài liệu vào danh sách chờ.`);
                }
                
            }

            saveQueueState();
            renderFileQueue();

            // Select first file if nothing is selected
            if (uploadedFilesQueue.length > 0 && iframeCurrentIndex === -1) {
                selectFileFromQueue(0, { allowSubmissionNavigation: false });
            } else if (uploadedFilesQueue.length === 0) {
                showEmptyPdfQueueState();
            }
        }
        
        if(btn) btn.innerHTML = '<i class="fas fa-sync-alt"></i> Làm mới';
    } catch (err) {
        console.error(err);
        alert('Lỗi tải tài liệu: ' + err.message);
    }
}

function addFileToQueueAndSelect(attachedPdf, attachedPdfUuid, attachedPdfUrl, metadata = {}) {
    if (!attachedPdf) return;

    const resolvedUrl = attachedPdfUrl || (attachedPdfUuid
        ? `/api/files/${encodeURIComponent(attachedPdfUuid)}`
        : null);
    if (!resolvedUrl) {
        alert(`Không tìm thấy file PDF đã liên kết: ${attachedPdf}`);
        return;
    }

    const normalizedResolvedUrl = normalizePdfUrl(resolvedUrl);
    const targetRelativePath = normalizeQueuePath(metadata.relative_path);
    const targetFolderPath = normalizeQueuePath(metadata.folder_group);
    const targetDocumentName = getQueuePathTail(attachedPdf);
    const identityMatches = uploadedFilesQueue
        .map((file, index) => ({ file, index }))
        .filter(({ file }) =>
            (attachedPdfUuid && file.uuid === attachedPdfUuid)
            || normalizePdfUrl(file.url) === normalizedResolvedUrl
            || (targetRelativePath && normalizeQueuePath(file.relative_path) === targetRelativePath)
            // Cùng hộp + cùng tên chỉ dùng khi thiếu đường dẫn: hai hồ sơ trong một hộp có thể cùng
            // có "1.pdf", coi là trùng sẽ xóa nhầm tệp của hồ sơ kia khỏi danh sách.
            || (
                targetFolderPath
                && !(targetRelativePath && normalizeQueuePath(file.relative_path))
                && normalizeQueuePath(file.folder_group) === targetFolderPath
                && getQueueDocumentName(file) === targetDocumentName
            )
        );
    // SN4: tệp có sẵn trong hàng chờ nhập liệu được ưu tiên và giữ nguyên là tệp thật (không phải "xem tạm"):
    // mở lại bản đã lưu từ hàng chờ hay từ Xem/Sửa không được làm tệp biến khỏi danh sách tài liệu đang nhập.
    const queueMatch = identityMatches.find(({ file }) => file.temporary_view !== true);
    let fileIndex = queueMatch ? queueMatch.index : (identityMatches.length > 0 ? identityMatches[0].index : -1);
    if (fileIndex === -1) {
        const legacyMatches = uploadedFilesQueue
            .map((file, index) => ({ file, index }))
            .filter(({ file }) => getQueueDocumentName(file) === targetDocumentName && !file.uuid);
        if (legacyMatches.length === 1) {
            fileIndex = legacyMatches[0].index;
        }
    }
    if (fileIndex === -1) {
        uploadedFilesQueue.push({
            name: attachedPdf,
            uuid: attachedPdfUuid,
            url: resolvedUrl,
            relative_path: metadata.relative_path || null,
            folder_group: metadata.folder_group || null,
            template_id: metadata.template_id || null,
            template_name: metadata.template_name || null,
            temporary_view: metadata.temporary_view === true,
        });
        fileIndex = uploadedFilesQueue.length - 1;
        renderFileQueue();
        saveQueueState();
    } else {
        uploadedFilesQueue[fileIndex].name = attachedPdf || uploadedFilesQueue[fileIndex].name;
        uploadedFilesQueue[fileIndex].uuid = attachedPdfUuid || uploadedFilesQueue[fileIndex].uuid;
        uploadedFilesQueue[fileIndex].url = resolvedUrl;
        uploadedFilesQueue[fileIndex].relative_path = metadata.relative_path || uploadedFilesQueue[fileIndex].relative_path || null;
        uploadedFilesQueue[fileIndex].folder_group = metadata.folder_group || uploadedFilesQueue[fileIndex].folder_group || null;
        uploadedFilesQueue[fileIndex].template_id = metadata.template_id || uploadedFilesQueue[fileIndex].template_id || null;
        uploadedFilesQueue[fileIndex].template_name = metadata.template_name || uploadedFilesQueue[fileIndex].template_name || null;
        uploadedFilesQueue[fileIndex].temporary_view = metadata.temporary_view === true
            && uploadedFilesQueue[fileIndex].temporary_view === true;
        const duplicateIndexes = identityMatches
            .map(match => match.index)
            .filter(index => index !== fileIndex)
            .sort((a, b) => b - a);
        duplicateIndexes.forEach(index => {
            uploadedFilesQueue.splice(index, 1);
            if (index < fileIndex) fileIndex--;
        });
        if (duplicateIndexes.length > 0) renderFileQueue();
        saveQueueState();
    }
    
    selectFileFromQueue(fileIndex, { allowSubmissionNavigation: false });
    window.pdfLinkState.setLinked(true);
}

function loadReviewFolderFiles(folderFiles, selectedUuid) {
    if (!Array.isArray(folderFiles) || folderFiles.length === 0) return false;

    const folderPath = normalizeQueuePath(folderFiles[0].folder_group);
    if (folderPath) {
        uploadedFilesQueue = uploadedFilesQueue.filter(file =>
            file.temporary_view !== true
            || normalizeQueuePath(file.folder_group) !== folderPath
        );
    }

    folderFiles.forEach(file => {
        uploadedFilesQueue.push({
            name: file.name,
            uuid: file.uuid,
            url: file.url,
            relative_path: file.relative_path || null,
            folder_group: file.folder_group || null,
            template_id: file.template_id || null,
            template_name: file.template_name || null,
            submission_id: file.submission_id || null,
            review_status: file.review_status || null,
            temporary_view: true,
        });
    });
    uploadedFilesQueue.sort((a, b) =>
        (a.relative_path || a.name || '').localeCompare(
            b.relative_path || b.name || '',
            'vi'
        )
    );
    // Always select the fresh server-backed review entry. A persisted employee
    // queue can contain the same UUID with an obsolete URL, which otherwise
    // wins findIndex() and leaves reviewers/admins with an empty PDF frame.
    let selectedIndex = selectedUuid
        ? uploadedFilesQueue.findIndex(file =>
            file.temporary_view === true
            && normalizeQueuePath(file.folder_group) === folderPath
            && String(file.uuid) === String(selectedUuid)
        )
        : -1;
    if (selectedIndex < 0 && typeof currentEditingId !== 'undefined' && currentEditingId !== null) {
        selectedIndex = uploadedFilesQueue.findIndex(file =>
            file.temporary_view === true
            && file.submission_id !== null
            && String(file.submission_id) === String(currentEditingId)
        );
    }
    const fallbackIndex = uploadedFilesQueue.findIndex(file =>
        file.temporary_view === true
        && normalizeQueuePath(file.folder_group) === folderPath
    );
    const displayIndex = selectedIndex >= 0 ? selectedIndex : fallbackIndex;
    if (displayIndex < 0) return false;
    activeQueueFolderKey = getQueueFolderKey(uploadedFilesQueue[displayIndex]);
    renderFileQueue();
    saveQueueState();
    selectFileFromQueue(displayIndex, { allowSubmissionNavigation: false });
    window.pdfLinkState.setLinked(selectedIndex >= 0);
    return true;
}
