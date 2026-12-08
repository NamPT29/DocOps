// SN4: tệp đã lưu nháp ở lại danh sách tài liệu đang nhập (mở lại bản đã lưu không biến tệp thành "xem tạm"),
// lưu bản mở từ danh sách không sang tab "Hồ sơ đã nhập", và sau Lưu nháp có nút "Hồ sơ tiếp theo" (Enter).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const classSet = (initial = []) => {
    const set = new Set(initial);
    return { add: c => set.add(c), remove: c => set.delete(c), contains: c => set.has(c),
             toggle(c, force) { if (force) set.add(c); else set.delete(c); } };
};
const calls = [];
const elements = {
    pdfIframe: { style: {}, src: '' },
    pdfPlaceholder: { style: {}, textContent: '' },
    actionButtonsRow: { classList: classSet() },
    clearFormBtn: { classList: classSet() },
    enteredFileNotice: { classList: classSet(['d-none']) },
    nextFileBar: { classList: classSet(['d-none']) },
    nextFileBtn: { disabled: false, textContent: '', focus() { calls.push(['focus']); } },
    'data-tab': { click() { calls.push(['data-tab']); } },
    cancelEditBtn: { classList: classSet() },
};
const storage = new Map();
let linked = true;
let saveResponse = { status: 'ok', id: 77 };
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
    window: {
        activeTemplateConfig: {},
        reviewEditMode: false,
        activeTemplateId: 1,
        pdfLinkState: { setLinked(value) { linked = value; }, isLinked: () => linked },
    },
    document: {
        getElementById: id => elements[id] || null,
        querySelectorAll: () => [],
    },
    async authFetch(url, options) {
        if (options && options.method) {
            calls.push(['save', options.method, url]);
            return { ok: true, async json() { return saveResponse; } };
        }
        return { ok: true, async blob() { return { size: 1 }; } };
    },
    formatApiErrorDetail: value => String(value),
    editSubmission(id) { calls.push(['edit', id]); sandbox.currentEditingId = id; },
    fetchSubmissions() {},
    applyDraftForActivePdf() {},
    alert(message) { calls.push(['alert', message]); },
};
vm.createContext(sandbox);
vm.runInContext('var currentEditingId = null;', sandbox);
vm.runInContext(fs.readFileSync('frontend/js/pdf_handler.js', 'utf8'), sandbox);
vm.runInContext(fs.readFileSync('frontend/js/submission.js', 'utf8'), sandbox);
// Đổi tên tệp đang mở không chạy nháp/ OCR trong selfcheck này.
sandbox.setActivePdfDraftFile = () => {};

const tick = () => withTimeout(new Promise(resolve => setTimeout(resolve, 5)), 'chờ mở tệp');
const run = (code, label) => withTimeout(Promise.resolve(vm.runInContext(code, sandbox)), label);
const queueNames = () => JSON.parse(vm.runInContext('JSON.stringify(uploadedFilesQueue.map(f => f.name + (f.temporary_view ? ":T" : "")))', sandbox));
const current = () => vm.runInContext('uploadedFilesQueue[iframeCurrentIndex] && uploadedFilesQueue[iframeCurrentIndex].name', sandbox);
const barShown = () => !elements.nextFileBar.classList.contains('d-none');

function resetQueue(activeIndex) {
    vm.runInContext(`uploadedFilesQueue = [
        { name: '0000001.pdf', uuid: 'u1', url: '/api/files/u1', folder_group: 'project/1/A', completed: true, submission_id: 11 },
        { name: '0000002.pdf', uuid: 'u2', url: '/api/files/u2', folder_group: 'project/1/A', completed: false },
        { name: '0000003.pdf', uuid: 'u3', url: '/api/files/u3', folder_group: 'project/1/A', completed: true, submission_id: 13 },
        { name: '0000004.pdf', uuid: 'u4', url: '/api/files/u4', folder_group: 'project/1/A', completed: false },
        { name: '0000101.pdf', uuid: 'v1', url: '/api/files/v1', folder_group: 'project/1/B', completed: false },
    ]; iframeCurrentIndex = ${activeIndex};`, sandbox);
}

(async () => {
    // 1) Mở lại bản đã lưu (Xem/Sửa gửi temporary_view: true) không biến tệp trong hàng chờ thành "xem tạm".
    resetQueue(1);
    await run(`addFileToQueueAndSelect('0000001.pdf', 'u1', '/api/files/u1', {
        folder_group: 'project/1/A', template_id: 1, temporary_view: true })`, 'mở lại tệp đã lưu');
    await tick();
    assert.deepEqual(queueNames(), ['0000001.pdf', '0000002.pdf', '0000003.pdf', '0000004.pdf', '0000101.pdf']);
    assert.equal(current(), '0000001.pdf');
    vm.runInContext('clearTemporaryPdfView()', sandbox);
    assert.equal(queueNames().length, 5, 'Thoát bản đã lưu không được xóa tệp khỏi danh sách tài liệu đang nhập');
    assert.deepEqual(JSON.parse(storage.get('pdfQueue_hc1')).map(f => f.name).length, 5);

    // 1b) Có cả bản xem tạm lẫn tệp thật cùng uuid: giữ tệp thật, bỏ bản tạm.
    vm.runInContext(`uploadedFilesQueue.unshift({ name: '0000003.pdf', uuid: 'u3', url: '/api/files/u3',
        folder_group: 'project/1/A', temporary_view: true }); iframeCurrentIndex = 0;`, sandbox);
    await run(`addFileToQueueAndSelect('0000003.pdf', 'u3', '/api/files/u3', {
        folder_group: 'project/1/A', temporary_view: true })`, 'mở tệp có bản tạm');
    await tick();
    assert.deepEqual(queueNames(), ['0000001.pdf', '0000002.pdf', '0000003.pdf', '0000004.pdf', '0000101.pdf']);
    assert.equal(current(), '0000003.pdf');

    // 2) Tệp kế tiếp: tệp chưa nhập sau tệp đang mở trong cùng hồ sơ; hết thì quay về đầu hồ sơ, rồi hồ sơ khác.
    resetQueue(1);
    assert.equal(vm.runInContext('nextQueueFileIndex(1)', sandbox), 3, 'bỏ qua 0000003 đã nhập');
    assert.equal(vm.runInContext('nextQueueFileIndex(3)', sandbox), 1, 'hết phía sau thì về tệp chưa nhập của hồ sơ');
    vm.runInContext(`uploadedFilesQueue.push({ name: '0000102.pdf', uuid: 'v2', url: '/api/files/v2',
        folder_group: 'project/1/B', completed: false });`, sandbox);
    assert.equal(vm.runInContext('nextQueueFileIndex(4)', sandbox), 5, 'ưu tiên tệp cùng hồ sơ, không nhảy về hồ sơ trước');
    vm.runInContext('uploadedFilesQueue.pop(); uploadedFilesQueue[1].completed = true;', sandbox);
    assert.equal(vm.runInContext('nextQueueFileIndex(3)', sandbox), 4, 'hồ sơ đã nhập hết thì sang hồ sơ khác');
    vm.runInContext('uploadedFilesQueue[4].completed = true;', sandbox);
    assert.equal(vm.runInContext('nextQueueFileIndex(3)', sandbox), -1);

    // 3) Lưu nháp tệp mới: tệp ở lại hàng chờ (Đã nhập), hiện nút Hồ sơ tiếp theo được chọn sẵn, không hộp thông báo.
    resetQueue(1);
    calls.length = 0;
    linked = true;
    await run("submitData('draft')", 'lưu nháp tệp mới');
    assert.deepEqual(calls.filter(call => call[0] === 'save'), [['save', 'POST', '/api/submit']]);
    assert.equal(queueNames().length, 5);
    assert.equal(vm.runInContext('uploadedFilesQueue[1].completed', sandbox), true);
    assert.equal(barShown(), true, 'Sau Lưu nháp phải hiện nút Hồ sơ tiếp theo');
    assert.match(elements.nextFileBtn.textContent, /^Hồ sơ tiếp theo: 0000004\.pdf \(Enter\)$/);
    assert.equal(elements.nextFileBtn.disabled, false);
    assert(calls.some(call => call[0] === 'focus'), 'Nút phải được chọn sẵn để Enter chuyển tệp');
    assert.equal(calls.filter(call => call[0] === 'alert').length, 0, 'Hộp thông báo sẽ nuốt phím Enter');
    assert.equal(calls.filter(call => call[0] === 'data-tab').length, 0);

    // 4) Bấm nút (hoặc Enter): mở tệp kế tiếp, ẩn nút.
    calls.length = 0;
    assert.equal(vm.runInContext('goToNextQueueFile()', sandbox), true);
    await tick();
    assert.equal(current(), '0000004.pdf');
    assert.equal(barShown(), false);
    assert.equal(calls.filter(call => call[0] === 'edit').length, 0, 'tệp chưa nhập không mở bản đã lưu nào');

    // 5) Lưu bản mở từ danh sách tài liệu đang nhập: ở lại trang nhập, tệp vẫn trong hàng chờ, có nút tiếp theo.
    resetQueue(0);
    vm.runInContext("currentEditingId = 11; window.queueOpenedSubmissionId = 11;", sandbox);
    calls.length = 0;
    linked = true;
    await run("submitData('draft')", 'lưu bản mở từ danh sách');
    assert.deepEqual(calls.filter(call => call[0] === 'save'), [['save', 'PUT', '/api/submissions/11']]);
    assert.equal(calls.filter(call => call[0] === 'data-tab').length, 0, 'Không được tự sang tab Hồ sơ đã nhập');
    assert.equal(queueNames().length, 5);
    assert.equal(current(), '0000001.pdf');
    assert.equal(sandbox.currentEditingId, null);
    assert.equal(sandbox.window.queueOpenedSubmissionId, null);
    assert.equal(barShown(), true);
    assert.match(elements.nextFileBtn.textContent, /0000002\.pdf/);
    assert.equal(calls.filter(call => call[0] === 'alert').length, 0);

    // 6) Bản mở từ tab Hồ sơ đã nhập (không phải từ danh sách): giữ cách cũ, quay lại tab đó.
    resetQueue(0);
    vm.runInContext("currentEditingId = 11; window.queueOpenedSubmissionId = null;", sandbox);
    calls.length = 0;
    await run("submitData('draft')", 'lưu bản mở từ Xem/Sửa');
    assert.equal(calls.filter(call => call[0] === 'data-tab').length, 1);
    assert.deepEqual(calls.filter(call => call[0] === 'alert'), [['alert', 'Lưu thành công!']]);

    // 7) Trang nhập có nút và nối hành động; phiên bản script được nâng.
    const html = fs.readFileSync('frontend/index.html', 'utf8');
    assert.match(html, /id="nextFileBar"/);
    assert.match(html, /id="nextFileBtn" data-action="goToNextQueueFile"/);
    assert.match(fs.readFileSync('frontend/index-page.js', 'utf8'), /goToNextQueueFile: \(\) => goToNextQueueFile\(\)/);
    for (const page of ['frontend/index.html', 'frontend/admin.html']) {
        const pageHtml = fs.readFileSync(page, 'utf8');
        assert.match(pageHtml, /js\/pdf_handler\.js\?v=101\.16/);
        assert.match(pageHtml, /js\/submission\.js\?v=100\.13/);
    }
    console.log('Next queue file self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
