// Màn nhập: bấm tệp "Đã nhập" mở lại bản nhập đã lưu; bấm sang tệp chưa nhập thì thoát chế độ xem.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const classSet = () => {
    const set = new Set();
    return { add: c => set.add(c), remove: c => set.delete(c), contains: c => set.has(c),
             toggle(c, force) { if (force) set.add(c); else set.delete(c); } };
};
const formInput = { disabled: false };
const elements = {
    pdfIframe: { style: {}, src: '' },
    pdfPlaceholder: { style: {}, textContent: '' },
    actionButtonsRow: { classList: classSet() },
    clearFormBtn: { classList: classSet() },
    enteredFileNotice: { classList: classSet() },
};
const locked = () => formInput.disabled && elements.actionButtonsRow.classList.contains('d-none')
    && !elements.enteredFileNotice.classList.contains('d-none');
const calls = [];
const storage = new Map();
const sandbox = {
    console,
    currentUser: { id: 2, username: 'hc1' },
    setTimeout,
    clearTimeout,
    URL: { createObjectURL: () => 'blob:x', revokeObjectURL() {} },
    localStorage: {
        getItem: key => (storage.has(key) ? storage.get(key) : null),
        setItem: (key, value) => storage.set(key, String(value)),
        removeItem: key => storage.delete(key),
    },
    window: { activeTemplateConfig: {}, pdfLinkState: { setLinked() {}, isLinked: () => true } },
    document: { getElementById: id => elements[id] || null,
                querySelectorAll: selector => (selector.includes('#dataForm') ? [formInput] : []) },
    async authFetch() { return { ok: true, async blob() { return { size: 1 }; } }; },
    editSubmission(id) { calls.push(['edit', id]); sandbox.currentEditingId = id; },
    cancelEdit() { calls.push(['cancel']); sandbox.currentEditingId = null; },
    applyDraftForActivePdf() { calls.push(['draft']); },
    alert(message) { calls.push(['alert', message]); },
};
vm.createContext(sandbox);
vm.runInContext('var currentEditingId = null;', sandbox);
vm.runInContext(fs.readFileSync('frontend/js/pdf_handler.js', 'utf8'), sandbox);
// Mỗi tệp một bản nháp riêng để applyDraftForActivePdf được gọi khi đổi tệp.
let identity = 0;
sandbox.setActivePdfDraftFile = () => { identity += 1; sandbox.window.activePdfDraftIdentity = `id-${identity}`; };

const tick = () => withTimeout(new Promise(resolve => setTimeout(resolve, 5)), 'chờ mở bản nhập');
const select = index => withTimeout(vm.runInContext(`selectFileFromQueue(${index})`, sandbox), `chọn tệp ${index}`);

(async () => {
    vm.runInContext(`uploadedFilesQueue = [
        { name: 'BIA.pdf', url: '/api/files/a', folder_group: 'project/1/001', completed: true, submission_id: 16 },
        { name: '0000282.pdf', url: '/api/files/b', folder_group: 'project/1/001', completed: false },
        { name: '0000281.pdf', url: '/api/files/c', folder_group: 'project/1/001', completed: true, submission_id: 15 },
        { name: '0000283.pdf', url: '/api/files/d', folder_group: 'project/1/001', completed: true },
    ];`, sandbox);

    // 1) Tệp đã nhập: mở đúng bản nhập đã lưu.
    await select(0);
    await tick();
    assert.deepEqual(calls.filter(call => call[0] === 'edit'), [['edit', 16]]);
    assert.equal(sandbox.currentEditingId, 16);

    // 2) Sang tệp đã nhập khác: mở bản của tệp đó, không thoát giữa chừng.
    calls.length = 0;
    await select(2);
    await tick();
    assert.deepEqual(calls.filter(call => call[0] !== 'draft'), [['edit', 15]]);

    // 3) Sang tệp chưa nhập: thoát chế độ xem trước khi nạp nháp, để nhập mới không ghi vào bản 15.
    calls.length = 0;
    await select(1);
    await tick();
    assert.deepEqual(calls, [['cancel'], ['draft']]);
    assert.equal(sandbox.currentEditingId, null);

    assert.equal(locked(), false, 'tệp chưa nhập: form mở để nhập');

    // 4) Tệp đánh dấu đã nhập nhưng chưa biết mã bản nhập: không mở gì, nạp nháp như cũ; form bị khóa.
    calls.length = 0;
    await select(3);
    await tick();
    assert.deepEqual(calls, [['draft']]);
    assert.equal(locked(), true, 'tệp đã nhập: khóa form, ẩn nút lưu, hiện nhắc bấm tên tệp');
    await select(1);
    assert.equal(locked(), false, 'sang tệp chưa nhập thì mở khóa');

    // 4b) "Làm mới" chọn tệp đã nhập do chương trình: không mở bản đã lưu nhưng khóa form.
    calls.length = 0;
    await withTimeout(vm.runInContext('selectFileFromQueue(0, { allowSubmissionNavigation: false })', sandbox), 'chọn ngầm tệp đã nhập');
    await tick();
    assert.equal(calls.some(call => call[0] === 'edit'), false);
    assert.equal(locked(), true);
    // Bấm tên tệp đó: mở bản đã lưu (editSubmission tự đặt chế độ xem), bỏ khóa của tệp đã nhập.
    await select(0);
    await tick();
    assert.deepEqual(calls.filter(call => call[0] === 'edit'), [['edit', 16]]);
    assert.equal(elements.enteredFileNotice.classList.contains('d-none'), true);
    sandbox.currentEditingId = null;

    // 5) Chọn tệp do chương trình (allowSubmissionNavigation: false): không mở, không thoát.
    calls.length = 0;
    sandbox.currentEditingId = 99;
    await withTimeout(vm.runInContext('selectFileFromQueue(1, { allowSubmissionNavigation: false })', sandbox), 'chọn ngầm');
    await tick();
    assert.equal(calls.some(call => call[0] === 'cancel' || call[0] === 'edit'), false);
    assert.equal(sandbox.currentEditingId, 99);

    // 5b) Bản mở ngoài danh sách tệp (trang kiểm duyệt check_id, Xem/Sửa): bấm tệp không có mã bản nhập
    // không được thoát, vì thoát trả khóa chỉnh sửa và lưu sẽ báo "Thiếu mã khóa chỉnh sửa".
    calls.length = 0;
    sandbox.currentEditingId = 26;
    await select(1);
    await tick();
    assert.equal(calls.some(call => call[0] === 'cancel'), false, 'không thoát bản mở từ trang kiểm duyệt');
    assert.equal(sandbox.currentEditingId, 26);

    // 5b2) Bản mở bằng cách bấm tệp KIỂM DUYỆT trong danh sách: sang tệp chưa nhập cũng không thoát.
    vm.runInContext(`uploadedFilesQueue.push({ name: 'kd.pdf', url: '/api/files/e', folder_group: 'project/1/001', submission_id: 26, review_status: 'pending_review' });`, sandbox);
    vm.runInContext('isEditingFromList = true', sandbox);
    sandbox.currentEditingId = 30;
    calls.length = 0;
    await select(4);
    await tick();
    assert.deepEqual(calls.filter(call => call[0] === 'edit'), [['edit', 26]]);
    calls.length = 0;
    await select(1);
    await tick();
    assert.equal(calls.some(call => call[0] === 'cancel'), false, 'không thoát bản kiểm duyệt');
    assert.equal(sandbox.currentEditingId, 26);
    vm.runInContext('isEditingFromList = false', sandbox);

    // 5b3) Trang kiểm duyệt: bấm bản nháp chưa nộp thì báo rõ, không mở (máy chủ sẽ báo không có quyền).
    vm.runInContext(`uploadedFilesQueue.push({ name: 'nhap.pdf', url: '/api/files/f', folder_group: 'project/1/001', submission_id: 27, review_status: 'draft' });`, sandbox);
    vm.runInContext('isEditingFromList = true', sandbox);
    const before = vm.runInContext('iframeCurrentIndex', sandbox);
    calls.length = 0;
    await select(5);
    await tick();
    assert.equal(calls.length, 1);
    assert.equal(calls[0][0], 'alert');
    assert.match(calls[0][1], /chưa nộp duyệt/);
    assert.equal(vm.runInContext('iframeCurrentIndex', sandbox), before, 'không chuyển sang bản nháp');
    vm.runInContext('isEditingFromList = false', sandbox);

    // 5c) Mọi lần chọn tệp do chương trình đều không mở/thoát bản nhập; chỉ cú bấm vào dòng tệp mới được.
    const sources = ['frontend/js/pdf_handler.js', 'frontend/js/project_workspace.js', 'frontend/js/submission.js']
        .map(path => fs.readFileSync(path, 'utf8')).join('\n');
    const navigatingCalls = sources.split('\n')
        .filter(line => line.includes('selectFileFromQueue(') && !line.includes('function selectFileFromQueue'))
        .filter(line => !line.includes('allowSubmissionNavigation: false'))
        .map(line => line.trim());
    // XH6: bấm tên file lỗi trong khung "Bộ hồ sơ đang giữ" cũng là cú bấm của người dùng (mở bản nhập, ô đã sửa tô sáng).
    assert.deepEqual(navigatingCalls, [
        'btn.onclick = () => selectFileFromQueue(index);',
        "if (typeof selectFileFromQueue === 'function') selectFileFromQueue(index);",
    ], 'chỉ btn.onclick và nút file lỗi được mở bản nhập');
    assert.match(fs.readFileSync('frontend/js/project_workspace.js', 'utf8'),
        /button\.addEventListener\('click', \(\) => openDossierErrorFile\(file\)\);/,
        'openDossierErrorFile chỉ chạy khi người dùng bấm nút file lỗi');

    // 6) Hàng chờ dự án mang mã bản nhập từ máy chủ.
    const workspace = fs.readFileSync('frontend/js/project_workspace.js', 'utf8');
    assert(workspace.includes('submission_id: Number(file.submission_id) || null,'));
    console.log('Queue open entered self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
