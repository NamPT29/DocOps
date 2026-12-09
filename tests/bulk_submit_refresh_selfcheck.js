// Chạy thử dữ liệu thật 09/12/2026: nộp duyệt ở tab "Hồ sơ đã nhập" xong, tab Nhập hồ sơ vẫn ghi "Nộp duyệt xong 1 bộ hồ
// sơ đang giữ rồi mới xin bộ mới" và nút "Xin hồ sơ mới" tắt tới khi bấm Làm mới. Nộp xong phải tải lại khung bộ hồ sơ
// đang giữ của dự án đang mở; thông báo đếm bản nhập (mỗi dòng một PDF), không phải hồ sơ.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const calls = [];
const sandbox = {
    URL, console,
    window: { location: { origin: 'http://localhost', pathname: '/index.html' }, activeProjectId: 3 },
    document: { getElementById: () => null, querySelectorAll: () => [] },
    confirm(message) { calls.push(['confirm', message]); return true; },
    alert(message) { calls.push(['alert', message]); },
    async apiCall(url, options) { calls.push(['api', url, JSON.parse(options.body).action]); return { processed_count: 6 }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'), sandbox, { filename: 'admin_panel.js' });
sandbox.record = (name, value) => calls.push([name, value]);
vm.runInContext(`
    fetchSubmissions = async page => { record('fetchSubmissions', page); };
    bulkSubmitConfirmMessage = ids => 'Nộp duyệt ' + ids.length + ' bản nhập đã chọn?';
    [11, 12, 13, 14, 15, 16].forEach(id => selectedSubmissionIds.add(id));
`, sandbox);
const run = action => withTimeout(vm.runInContext(`runBulkSubmissionAction('${action}')`, sandbox), action);

(async () => {
    // 1) Trang nhân viên (có loadEmployeeDossiers, đang mở dự án 3): nộp xong tải lại bộ hồ sơ đang giữ của dự án đó.
    vm.runInContext("var loadEmployeeDossiers = async id => { record('loadEmployeeDossiers', id); return true; };", sandbox);
    await run('submit_for_review');
    assert.deepEqual(JSON.parse(JSON.stringify(calls.slice(1))), [
        ['api', '/api/submissions/bulk-action', 'submit_for_review'],
        ['alert', 'Đã nộp duyệt thành công 6 bản nhập.'],
        ['fetchSubmissions', 1],
        ['loadEmployeeDossiers', 3],
    ]);

    // 2) Chưa chọn dự án (hoặc trang admin không có khung bộ hồ sơ): không gọi, không lỗi.
    calls.length = 0;
    sandbox.window.activeProjectId = null;
    vm.runInContext('[11, 12].forEach(id => selectedSubmissionIds.add(id));', sandbox);
    await run('delete');
    assert.match(calls[0][1], /^Bạn có chắc muốn xóa \d+ bản nhập đã chọn\?$/);
    assert.equal(calls.some(call => call[0] === 'loadEmployeeDossiers'), false);
    assert.equal(calls.find(call => call[0] === 'alert')[1], 'Đã xóa thành công 6 bản nhập.');
    console.log('Bulk submit refresh self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
