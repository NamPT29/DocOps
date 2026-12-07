// TB1: thông báo nổi "thành công" dùng chung (auth.js) và các chỗ lưu ở phần dự án trước đây im lặng.
// Giao hộp và Check nhập (Chốt/Duyệt) kiểm ở case_assignment_selfcheck.js và project_entry_qc_selfcheck.js.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const read = path => fs.readFileSync(path, 'utf8');
const authSource = read('frontend/auth.js');
const workflowSource = read('frontend/js/project_workflow.js');
const managementSource = read('frontend/js/project_management.js');
const reportsSource = read('frontend/js/project_reports.js');

function pick(source, pattern, label) {
    const match = source.match(pattern);
    assert.ok(match, `không tìm thấy ${label}`);
    return match[0];
}
const fn = (source, name) => pick(source, new RegExp(`(?:async )?function ${name}\\([\\s\\S]*?\\n\\}`), name);

// --- tĩnh: một định nghĩa duy nhất, ở auth.js mà cả hai trang đều nạp ---
for (const page of ['frontend/admin.html', 'frontend/index.html']) {
    assert.match(read(page), /<script src="auth\.js\?v=[\d.]+"><\/script>/, `${page} phải nạp auth.js`);
}
const definers = fs.readdirSync('frontend/js').filter(name => name.endsWith('.js'))
    .filter(name => /function showSuccessToast\b/.test(read(`frontend/js/${name}`)));
assert.deepEqual(definers, [], 'showSuccessToast chỉ định nghĩa ở auth.js');
assert.doesNotMatch(pick(authSource, /function showSuccessToast[\s\S]*?\n\}/, 'showSuccessToast'), /innerHTML/,
    'Thông báo hiển thị bằng textContent');

// --- (A) hàm dùng chung trong auth.js ---
function fakeElement(tag) {
    return {
        tagName: String(tag).toUpperCase(), id: '', className: '', textContent: '', children: [], attributes: {},
        parent: null,
        appendChild(child) { child.parent = this; this.children.push(child); return child; },
        setAttribute(name, value) { this.attributes[name] = value; },
        remove() { if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); },
    };
}
const body = fakeElement('body');
const timers = [];
const toastCtx = vm.createContext({
    String,
    setTimeout: (callback, ms) => { timers.push({ callback, ms }); return timers.length; },
    document: {
        body,
        createElement: fakeElement,
        getElementById: id => body.children.find(child => child.id === id) || null,
    },
});
vm.runInContext(pick(authSource, /const SUCCESS_TOAST_MS[\s\S]*?\nfunction showSuccessToast[\s\S]*?\n\}/, 'toast'), toastCtx);

assert.equal(toastCtx.showSuccessToast('   '), null, 'Câu rỗng: không hiện gì');
assert.equal(body.children.length, 0);
const first = toastCtx.showSuccessToast('Đã lưu <b>cấu hình</b>.');
const container = body.children[0];
assert.equal(container.id, 'appToastContainer');
assert.match(container.className, /\btoast-container\b/, 'Dùng toast-container của Bootstrap (nổi trên hộp thoại)');
assert.match(container.className, /\bposition-fixed\b/);
assert.match(container.className, /\bbottom-0\b.*\bend-0\b/, 'Góc phải dưới');
assert.equal(first.textContent, 'Đã lưu <b>cấu hình</b>.', 'Giữ nguyên chữ, không dựng HTML');
assert.match(first.className, /\balert-success\b/);
assert.equal(first.attributes.role, 'status', 'Trình đọc màn hình đọc được');
toastCtx.showSuccessToast('Lần hai');
assert.equal(body.children.length, 1, 'Dùng lại một vùng thông báo');
assert.equal(container.children.length, 2);
assert.deepEqual(timers.map(timer => timer.ms), [3000, 3000], 'Tự tắt sau 3 giây');
timers[0].callback();
assert.deepEqual(container.children.map(child => child.textContent), ['Lần hai'], 'Hết giờ thì gỡ đúng thông báo đó');

// --- (B) các chỗ lưu ở phần dự án ---
const toasts = [];
const calls = [];
const alerts = [];
let apiReply = { status: 'ok' };
let fetchReply = null;
let promptAnswer = null;
const saveButton = { disabled: false };
const ctx = vm.createContext({
    console, String, Number, JSON, Promise,
    showSuccessToast: message => toasts.push(message),
    alert: message => alerts.push(message),
    confirm: () => true,
    window: { prompt: () => promptAnswer },
    document: { getElementById: id => (id === 'saveProjectWorkflowButton' ? saveButton : null) },
    async apiCall(url, options = {}) { calls.push({ url, method: options.method || 'GET' }); return apiReply; },
    async authFetch(url, options = {}) { calls.push({ url, method: options.method || 'GET' }); return fetchReply; },
    async refreshProjectWorkflow() { return true; },
    async reloadProjectReports() {},
    async loadProjectList() {},
    workflowApiBase: () => '/api/projects/5/workflow',
    workflowEnabledKeys: () => ['data_entry', 'entry_qc'],
    projectWorkflowProjectId: 5,
});
vm.runInContext([
    fn(workflowSource, 'saveProjectWorkflow'),
    pick(workflowSource, /const WORKFLOW_TRANSITION_DONE[^\n]*\n/, 'WORKFLOW_TRANSITION_DONE'),
    fn(workflowSource, 'workflowTransition'),
    pick(managementSource, /const PROJECT_STATUS_LABELS = \{[\s\S]*?\n\};/, 'PROJECT_STATUS_LABELS'),
    pick(managementSource, /const PROJECT_STATUS_CLASSES = \{[\s\S]*?\n\};/, 'PROJECT_STATUS_CLASSES'),
    fn(managementSource, 'updateProjectStatus'),
    fn(reportsSource, 'approveProjectSubmission'),
    fn(reportsSource, 'reopenProjectSubmission'),
    fn(reportsSource, 'deleteProjectSubmission'),
].join('\n'), ctx);
const reply = (code, data) => ({ ok: code >= 200 && code < 300, status: code, json: async () => data });
const run = (promise, label) => withTimeout(promise, label);
const lastToast = () => toasts[toasts.length - 1];

(async () => {
    // (1) Lưu cấu hình quy trình
    await run(ctx.saveProjectWorkflow(), 'Lưu cấu hình quy trình');
    assert.deepEqual(calls.pop(), { url: '/api/projects/5/workflow', method: 'PUT' });
    assert.deepEqual(toasts, ['Đã lưu cấu hình quy trình.']);
    assert.equal(saveButton.disabled, false);
    apiReply = null; // apiCall đã báo lỗi và trả null
    await run(ctx.saveProjectWorkflow(), 'Lưu cấu hình quy trình lỗi');
    assert.equal(toasts.length, 1, 'Lưu lỗi: không báo thành công');
    apiReply = { status: 'ok' };

    // (3) Chuyển trạng thái bước
    fetchReply = reply(200, { status: 'ok' });
    await run(ctx.workflowTransition(9, 'normalization', 'complete', 'Chuẩn hóa', '2020 / Hộp 001'), 'Hoàn tất bước');
    assert.equal(lastToast(), 'Đã hoàn tất bước Chuẩn hóa của hộp 2020 / Hộp 001.');
    await run(ctx.workflowTransition(9, 'handover', 'start', 'Bàn giao', ''), 'Bắt đầu bước');
    assert.equal(lastToast(), 'Đã bắt đầu bước Bàn giao.');
    promptAnswer = 'Sai tên file';
    await run(ctx.workflowTransition(9, 'normalization', 'reopen', 'Chuẩn hóa', '2020 / Hộp 001'), 'Mở lại bước');
    assert.equal(lastToast(), 'Đã mở lại bước Chuẩn hóa của hộp 2020 / Hộp 001.');
    const beforeErrors = toasts.length;
    fetchReply = reply(409, { status: 'error', detail: { code: 'x', message: 'Bước trước chưa xong.' } });
    await run(ctx.workflowTransition(9, 'handover', 'complete', 'Bàn giao', '2020 / Hộp 001'), 'Chuyển bước lỗi');
    assert.equal(toasts.length, beforeErrors, 'Chuyển bước lỗi: không báo thành công');
    assert.ok(alerts.length >= 1, 'Lỗi vẫn báo như cũ');
    promptAnswer = '';
    await run(ctx.workflowTransition(9, 'normalization', 'reopen', 'Chuẩn hóa', ''), 'Mở lại không lý do');
    assert.equal(toasts.length, beforeErrors, 'Bỏ nhập lý do: không gọi, không báo');

    // (5) Đổi trạng thái dự án
    const project = { id: 3, name: 'BoYTe', status: 'active' };
    const select = { value: 'completed', className: '' };
    apiReply = { status: 'ok', data: { status: 'completed' } };
    await run(ctx.updateProjectStatus(project, 'completed', select), 'Đổi trạng thái dự án');
    assert.equal(lastToast(), `Đã đổi trạng thái dự án “BoYTe” thành ${vm.runInContext('PROJECT_STATUS_LABELS.completed', ctx)}.`);
    const beforeStatusError = toasts.length;
    apiReply = null;
    await assert.rejects(run(ctx.updateProjectStatus(project, 'active', select), 'Đổi trạng thái lỗi'));
    assert.equal(toasts.length, beforeStatusError, 'Đổi trạng thái lỗi: không báo thành công');

    // (6) Báo cáo của dự án
    apiReply = { status: 'ok' };
    await run(ctx.approveProjectSubmission(41), 'Xác nhận kiểm duyệt');
    assert.equal(lastToast(), 'Đã xác nhận kiểm duyệt hồ sơ.');
    await run(ctx.reopenProjectSubmission(41), 'Chuyển chờ duyệt');
    assert.equal(lastToast(), 'Đã chuyển hồ sơ về Chờ duyệt.');
    await run(ctx.deleteProjectSubmission(41), 'Xóa hồ sơ');
    assert.equal(lastToast(), 'Đã xóa hồ sơ.');
    const beforeReportErrors = toasts.length;
    apiReply = null;
    await run(ctx.approveProjectSubmission(41), 'Duyệt lỗi');
    await run(ctx.reopenProjectSubmission(41), 'Chuyển chờ duyệt lỗi');
    await run(ctx.deleteProjectSubmission(41), 'Xóa lỗi');
    assert.equal(toasts.length, beforeReportErrors, 'Báo cáo lỗi: không báo thành công');

    console.log('Success toast self-check: OK');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
