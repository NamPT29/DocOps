// SN7: nút "Duyệt cả bộ" trên trang kiểm tra: hỏi xác nhận (số tệp còn chờ kiểm), gọi máy chủ duyệt và chốt cả bộ,
// báo kết quả rồi mở lại bản đang xem. Nút chỉ hiện khi người kiểm mở bản nhập của một bộ hồ sơ.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const classSet = (initial = []) => {
    const set = new Set(initial);
    return { add: c => set.add(c), remove: c => set.delete(c), contains: c => set.has(c),
             toggle(c, force) { if (force) set.add(c); else set.delete(c); } };
};
const button = { classList: classSet(['d-none']), disabled: false };
const breadcrumb = { textContent: ' / 001 / 0001' };
const calls = [];
let confirmAnswer = false;
let apiResult = null;
const sandbox = {
    URL, console,
    window: { location: { origin: 'http://localhost', pathname: '/index.html' } },
    document: {
        getElementById: id => ({ approveDossierBtn: button, queueExplorerCurrentFolder: breadcrumb }[id] || null),
        querySelectorAll: () => [],
    },
    escapeHTML: value => String(value ?? ''),
    confirm(message) { calls.push(['confirm', message]); return confirmAnswer; },
    alert(message) { calls.push(['alert', message]); },
    async apiCall(url, options) { calls.push(['api', url, options && options.method]); return apiResult; },
};
vm.createContext(sandbox);
vm.runInContext('var currentEditingId = 209;', sandbox);
vm.runInContext(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'), sandbox, { filename: 'admin_panel.js' });
vm.runInContext(`var uploadedFilesQueue = [
    { name: '0000110.pdf', temporary_view: true, review_status: 'pending_review' },
    { name: '0000111.pdf', temporary_view: true, review_status: 'pending_review' },
    { name: '0000112.pdf', temporary_view: true, review_status: 'pending_input_confirmation' },
    { name: 'khac.pdf', temporary_view: false, review_status: 'pending_review' },
];
`, sandbox);
sandbox.recordEdit = id => calls.push(['edit', id]);
vm.runInContext('editSubmission = async id => { recordEdit(id); };', sandbox);

const approve = () => withTimeout(vm.runInContext('approveWholeDossier()', sandbox), 'duyệt cả bộ');

(async () => {
    // 1) Nút ẩn/hiện theo việc người kiểm có mở bản nhập của một bộ hồ sơ.
    vm.runInContext('setApproveDossierButton(true)', sandbox);
    assert.equal(button.classList.contains('d-none'), false);
    vm.runInContext('setApproveDossierButton(false)', sandbox);
    assert.equal(button.classList.contains('d-none'), true);

    // 2) Hỏi xác nhận với số tệp còn chờ kiểm của bộ (chỉ tệp của bộ đang xem); bấm Hủy thì không gọi máy chủ.
    assert.equal(await approve(), false);
    assert.deepEqual(calls.map(call => call[0]), ['confirm']);
    assert.match(calls[0][1], /^Duyệt 2 tệp còn chờ kiểm của bộ hồ sơ "001 \/ 0001" và chốt Check nhập\?/);
    assert.match(calls[0][1], /Dữ liệu giữ nguyên như người nhập đã nhập/);

    // 3) Đồng ý: gọi đúng API, báo kết quả, mở lại bản đang xem.
    calls.length = 0;
    confirmAnswer = true;
    apiResult = { status: 'ok', data: { approved_files: 2, passed: true, rate_percent: 1.5 } };
    assert.equal(await approve(), true);
    assert.deepEqual(JSON.parse(JSON.stringify(calls.slice(1))), [
        ['api', '/api/submissions/209/approve-dossier', 'POST'],
        ['alert', 'Đã duyệt 2 tệp và chốt Check nhập: Đạt (tỷ lệ lỗi 1.5%).'],
        ['edit', 209],
    ]);
    assert.equal(button.disabled, false);

    // 4) Máy chủ từ chối (apiCall đã báo lỗi): không báo thành công, không mở lại.
    calls.length = 0;
    apiResult = null;
    assert.equal(await approve(), false);
    assert.deepEqual(calls.map(call => call[0]), ['confirm', 'api']);

    // 4b) Hàng chờ nạp cả hộp có hai bộ đã nộp: chỉ đếm tệp cùng bộ với tệp đang mở (trước đây ghi 12 cho bộ 6 tệp).
    calls.length = 0;
    confirmAnswer = false;
    vm.runInContext(`
        var getQueueFolderKey = file => '1::' + file.dossier;
        var iframeCurrentIndex = 1;
        uploadedFilesQueue = [
            { name: 'a1.pdf', dossier: '001/0001', temporary_view: true, review_status: 'pending_review' },
            { name: 'a2.pdf', dossier: '001/0001', temporary_view: true, review_status: 'pending_review' },
            { name: 'a3.pdf', dossier: '001/0001', temporary_view: true, review_status: 'pending_review' },
            { name: 'b1.pdf', dossier: '001/0002', temporary_view: true, review_status: 'pending_review' },
            { name: 'b2.pdf', dossier: '001/0002', temporary_view: true, review_status: 'pending_review' },
        ];`, sandbox);
    assert.equal(await approve(), false);
    assert.match(calls[0][1], /^Duyệt 3 tệp còn chờ kiểm/);
    vm.runInContext('iframeCurrentIndex = 4;', sandbox);
    calls.length = 0;
    assert.equal(await approve(), false);
    assert.match(calls[0][1], /^Duyệt 2 tệp còn chờ kiểm/);

    // 5) Trang nhập có nút nhỏ cạnh Làm mới, ẩn sẵn, nối hành động; editSubmission bật/tắt nút.
    const html = fs.readFileSync('frontend/index.html', 'utf8');
    const refreshAt = html.indexOf('id="btnFetchQueue"');
    const buttonAt = html.indexOf('id="approveDossierBtn"');
    assert(refreshAt > 0 && buttonAt > refreshAt && buttonAt - refreshAt < 600, 'nút nằm ngay sau Làm mới');
    assert.match(html, /class="btn btn-outline-success btn-sm fw-semibold d-none" data-action="approveWholeDossier" id="approveDossierBtn"/);
    assert.match(fs.readFileSync('frontend/index-page.js', 'utf8'), /approveWholeDossier: \(\) => approveWholeDossier\(\)/);
    assert.match(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'),
        /setApproveDossierButton\(Boolean\(loadedReviewFolder\)\);/);
    // 6) Cột tệp hẹp (cửa sổ 1024px): chữ nút xuống dòng trong nút, không tràn sang cột PDF làm cột PDF đè lên nút.
    const css = fs.readFileSync('frontend/css/index-page.css', 'utf8');
    const rule = css.match(/\.index-sidebar-actions \.btn \{([^}]*)\}/);
    assert(rule, 'có luật cho nút cột tệp');
    assert.match(rule[1], /white-space: normal;/);
    assert.doesNotMatch(rule[1], /nowrap/);
    assert.match(css, /\.index-sidebar-actions \{[^}]*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\);/);
    assert.match(html, /css\/index-page\.css\?v=1\.09"/);
    console.log('Approve dossier self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
