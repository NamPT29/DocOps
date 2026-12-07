// XH4: trang nhập hiện "Bộ hồ sơ đang giữ" và nút "Xin hồ sơ mới" (Q2–Q6).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const indexPage = fs.readFileSync('frontend/index-page.js', 'utf8');
const workspaceJs = fs.readFileSync('frontend/js/project_workspace.js', 'utf8');

assert.match(html, /id="employeeDossierPanel"/);
assert.match(html, /id="requestDossierButton" data-action="requestInputDossier"/);
assert.match(html, /js\/project_workspace\.js\?v=1\.04/);
assert.match(html, /index-page\.js\?v=1\.06/);
assert.match(indexPage, /requestInputDossier: \(\) => requestInputDossier\(\)/);
assert.doesNotMatch(workspaceJs, /innerHTML/);

function fakeElement(tag) {
    const classes = new Set(['d-none']);
    return {
        tagName: String(tag).toUpperCase(),
        className: '',
        textContent: '',
        title: '',
        disabled: false,
        children: [],
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) },
        appendChild(child) { this.children.push(child); return child; },
        replaceChildren(...items) { this.children = items; },
    };
}

(async () => {
    const elements = {};
    ['employeeDossierPanel', 'employeeDossierList', 'employeeDossierStatus', 'requestDossierButton']
        .forEach(id => { elements[id] = fakeElement(id === 'requestDossierButton' ? 'button' : 'div'); });
    const calls = [];
    const toasts = [];
    let reply = null;
    const ctx = vm.createContext({
        console, Intl, Date, Number, String, Array,
        document: { getElementById: id => elements[id] || null, createElement: fakeElement },
        localStorage: { getItem: () => null, setItem() {} },
        showSuccessToast: message => toasts.push(message),
    });
    ctx.window = ctx;
    vm.runInContext(workspaceJs, ctx);
    ctx.apiCall = async (url, options) => { calls.push({ url, method: (options && options.method) || 'GET' }); return reply(url, options); };
    let workspaceLoads = 0;
    ctx.loadEmployeeProjectWorkspace = async () => { workspaceLoads += 1; return true; };

    const BLOCKED = {
        held: [
            { folder_key: '2020/003/0008', label: 'Hộp 3 / Hồ sơ 0008', document_count: 3, submitted_count: 1, done: false,
              due_at: '2026-12-09T01:00:00+00:00', is_overdue: true },
            { folder_key: '2020/003/0007', label: 'Hộp 3 / Hồ sơ 0007', document_count: 2, submitted_count: 2, done: true },
        ],
        can_request: false,
        blocked_reason: 'Nộp duyệt xong 1 bộ hồ sơ đang giữ rồi mới xin bộ mới: Hộp 3 / Hồ sơ 0008.',
        available_count: 4,
    };
    ctx.renderEmployeeDossiers(BLOCKED);
    assert.equal(elements.employeeDossierPanel.classList.contains('d-none'), false, 'Khung hiện khi có dự án');
    const items = elements.employeeDossierList.children;
    assert.equal(items.length, 2);
    assert.equal(items[0].children[0].textContent, 'Hộp 3 / Hồ sơ 0008');
    assert.equal(items[0].children[1].textContent, 'đã nộp 1/3 PDF · hạn 09/12 08:00 · quá hạn');
    assert.equal(items[0].children[1].className, 'text-danger ms-2');
    assert.equal(items[1].children[1].textContent, 'Đã nộp xong (đã nộp 2/2 PDF)');
    assert.equal(elements.requestDossierButton.disabled, true, 'Còn bộ chưa nộp xong thì không xin được');
    assert.equal(elements.requestDossierButton.title, BLOCKED.blocked_reason);
    assert.equal(elements.employeeDossierStatus.textContent, BLOCKED.blocked_reason);

    ctx.renderEmployeeDossiers({ held: [], can_request: true, blocked_reason: null, available_count: 3 });
    assert.equal(elements.employeeDossierList.children.length, 0);
    assert.equal(elements.requestDossierButton.disabled, false);
    assert.equal(elements.employeeDossierStatus.textContent,
        'Bạn chưa giữ bộ hồ sơ nào. Còn 3 bộ chờ nhập: bấm "Xin hồ sơ mới".');

    // Xin thành công: gọi POST, tải lại tài liệu được giao, báo đã nhận.
    ctx.activeProjectId = 5;
    reply = () => ({ status: 'ok', label: 'Hộp 3 / Hồ sơ 0009', pdf_count: 4 });
    await withTimeout(ctx.requestInputDossier(), 'Xin hồ sơ bị treo');
    assert.deepEqual(calls, [{ url: '/api/projects/5/dossiers/request-input', method: 'POST' }]);
    assert.equal(workspaceLoads, 1);
    assert.deepEqual(toasts, ['Đã nhận Hộp 3 / Hồ sơ 0009 (4 PDF).']);

    // Bị từ chối: không báo thành công, vẽ lại trạng thái theo máy chủ.
    calls.length = 0;
    reply = (url, options) => (options && options.method === 'POST' ? null : { status: 'ok', data: BLOCKED });
    await withTimeout(ctx.requestInputDossier(), 'Xin hồ sơ bị từ chối bị treo');
    assert.deepEqual(calls.map(call => call.method), ['POST', 'GET']);
    assert.equal(workspaceLoads, 1);
    assert.equal(toasts.length, 1);
    assert.equal(elements.requestDossierButton.disabled, true);

    // Mất kết nối cả lần tải lại: bật lại nút để bấm lại được.
    reply = () => null;
    await withTimeout(ctx.requestInputDossier(), 'Xin hồ sơ mất kết nối bị treo');
    assert.equal(elements.requestDossierButton.disabled, false);

    console.log('Employee dossier request self-check: OK');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
