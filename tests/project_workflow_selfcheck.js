const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'frontend', 'js', 'project_workflow.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend', 'admin.html'), 'utf8');
const management = fs.readFileSync(path.join(root, 'frontend', 'js', 'project_management.js'), 'utf8');

// Server-provided names (case folders, usernames) must never be written as HTML.
assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|document\.write/, 'Workflow panel must render with textContent only.');
assert.match(html, /src="js\/project_workflow\.js\?v=[\d.]+"/, 'admin.html must load the workflow panel script.');
assert.match(html, /id="projectWorkflowModal"/);
assert.match(management, /openProjectWorkflow\(project\.id\)/, 'Project actions must expose the workflow panel.');
// BA 3.3: stage member pickers follow each stage's allowed roles (admins included).
// T8: không còn chọn thành viên bước (Chuẩn hóa, Bàn giao chỉ Admin), cấu hình không gửi members.
assert.doesNotMatch(source, /workflow-member/, 'Stage member pickers were removed in T8.');
assert.doesNotMatch(source, /members\}/, 'Saving the workflow must not send members.');
assert.match(source, /Chỉ Admin thực hiện bước này\./);
// Lát T2: bỏ Nộp S và Check scan khỏi trang Admin.
assert.doesNotMatch(html, /js\/project_scan_submit\.js|id="scanSubmitModal"/, 'admin.html không còn Nộp S');
assert.doesNotMatch(source, /openScanSubmit|openScanMatch|scanSubmitCanSubmit/, 'Bảng quy trình không còn nút Nộp S/Xem so khớp');
// Lát T1: Nhập liệu là bước đầu, không còn đánh dấu "hoàn tất bước trước nhập liệu" khi bật quy trình.
assert.doesNotMatch(source, /backfilled_states/, 'Không còn thông báo backfill các bước trước nhập liệu');

const sandbox = { projectManagementUsers: [], projectManagementProjects: [], console };
vm.createContext(sandbox);
vm.runInContext(`${source}\nthis.__api = { workflowCellActions, workflowEnabledKeys };`, sandbox);
const { workflowCellActions } = sandbox.__api;

const work = { kind: 'work', derived: false };
const qc = { kind: 'qc', derived: false };
const derived = { kind: 'work', derived: true };
const labels = (stage, cell) => Array.from(workflowCellActions({}, stage, cell), ([action]) => action);

assert.deepEqual(labels(work, { status: 'pending', available: true }), ['start']);
assert.deepEqual(labels(work, { status: 'pending', available: false }), [], 'Blocked stages offer no action.');
assert.deepEqual(labels(work, { status: 'rejected', available: true }), ['start']);
assert.deepEqual(labels(work, { status: 'in_progress', available: true }), ['complete']);
assert.deepEqual(labels(qc, { status: 'in_progress', available: true }), ['complete'], 'Reject was removed in T8.');
assert.deepEqual(labels(work, { status: 'done', available: true }), ['reopen']);
assert.deepEqual(labels(derived, { status: 'pending', available: true }), [], 'Derived stages are never moved by hand.');

// Test workflowTransition 409 flow
let fetches = [];
let alerts = [];
let prompts = [];
let refreshed = false;

sandbox.authFetch = async (url, options) => {
    fetches.push({ url, options });
    const action = JSON.parse(options.body).action;
    const reason = JSON.parse(options.body).reason;
    if (action === 'complete' && sandbox._mockCode) {
        return { ok: false, status: 409, json: async () => ({ detail: { code: sandbox._mockCode, message: 'Mock message' } }) };
    }
    return { ok: true, status: 200, json: async () => ({ status: 'ok' }) };
};
sandbox.alert = msg => alerts.push(msg);
sandbox.window = { prompt: msg => { prompts.push(msg); return sandbox._mockPromptResult; } };
sandbox.refreshProjectWorkflow = async () => { refreshed = true; };
sandbox.workflowApiBase = () => '/api';
sandbox.encodeURIComponent = encodeURIComponent;

vm.runInContext('this.__testTransition = async (caseId, stageKey, action) => await workflowTransition(caseId, stageKey, action);', sandbox);

(async () => {
    // 1. Lỗi 409 bất kỳ (kể cả mã cũ của Check scan) -> báo message, không hỏi lý do, không gửi lại.
    for (const code of ['scan_processing', 'reason_required', 'invalid_transition']) {
        fetches = []; alerts = []; prompts = [];
        sandbox._mockCode = code;
        await sandbox.__testTransition(1, 'normalization', 'complete');
        assert.deepEqual(prompts, [], code);
        assert.equal(fetches.length, 1, code);
        assert.deepEqual(alerts, ['Lỗi: Mock message'], code);
    }

    // 2. Check nhập chưa chốt -> chỉ chỗ mở hộp thoại Check nhập (XH5: theo bộ hồ sơ, tab Hồ sơ chờ giao).
    fetches = []; alerts = []; prompts = [];
    sandbox._mockCode = 'entry_qc_not_finalized';
    await sandbox.__testTransition(1, 'normalization', 'complete');
    assert.equal(alerts.length, 1);
    assert.match(alerts[0], /^Mock message Mở tab "Hồ sơ chờ giao", nút "Check nhập" ở từng bộ hồ sơ/);

    // 3. Mở lại: hỏi lý do (bỏ trống thì không gửi), có lý do thì gửi kèm và tải lại bảng.
    fetches = []; alerts = []; prompts = [];
    sandbox._mockCode = null;
    sandbox._mockPromptResult = '   ';
    await sandbox.__testTransition(1, 'normalization', 'reopen');
    assert.equal(prompts.length, 1);
    assert.equal(fetches.length, 0);
    sandbox._mockPromptResult = '  Sai mã hồ sơ  ';
    await sandbox.__testTransition(1, 'normalization', 'reopen');
    assert.equal(fetches.length, 1);
    assert.deepEqual(JSON.parse(fetches[0].options.body), { action: 'reopen', reason: 'Sai mã hồ sơ' });
    assert.equal(refreshed, true);

    // 4. U3: bảng Tổng quan không còn cột "Trả lại", "Làm lại" (luôn 0 từ lát T8).
    assert.match(html, /<thead class="table-light"><tr><th>Bước<\/th><th>Sẵn sàng<\/th><th>Chờ<\/th><th>Đang làm<\/th><th>Xong<\/th><\/tr><\/thead>\s*<tbody id="workflowOverviewBody">/);
    const node = tag => ({ tagName: tag, className: '', textContent: '', colSpan: 1, children: [],
        appendChild(child) { this.children.push(child); return child; }, replaceChildren() { this.children = []; } });
    const overviewEls = { workflowOverviewSummary: node('div'), workflowOverviewBody: node('tbody') };
    sandbox.document = { getElementById: id => overviewEls[id] || null, createElement: node };
    sandbox.renderWorkflowOverview({
        configured: true, completed_cases: 1, cases_total: 3, bottleneck: 'data_entry',
        stages: [
            { key: 'data_entry', label: 'Nhập liệu', enabled: true, ready: 2, backlog: 2, rework_total: 5,
                counts: { pending: 2, in_progress: 0, rejected: 7, done: 1 } },
            { key: 'normalization', label: 'Chuẩn hóa', enabled: false, ready: 0, backlog: 0, rework_total: 0,
                counts: { pending: 0, in_progress: 0, rejected: 0, done: 0 } },
        ],
    });
    const cells = row => row.children.map(cell => cell.textContent);
    const [entryRow, offRow] = overviewEls.workflowOverviewBody.children;
    assert.deepEqual(cells(entryRow), ['Nhập liệu', '2', '2', '0', '1'], 'Không còn số Trả lại (7) và Làm lại (5)');
    assert.deepEqual(cells(offRow), ['Chuẩn hóa', 'Không áp dụng']);
    assert.equal(offRow.children[1].colSpan, 4, 'Ô "Không áp dụng" phủ đúng 4 cột số');

    console.log('Project workflow self-check passed.');
})().catch(e => { console.error(e); process.exitCode = 1; });
