const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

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
vm.runInContext(source, sandbox);

// XH8 (D5): Chuẩn hóa, Bàn giao theo cả dự án, không còn nút theo từng hộp.
assert.doesNotMatch(source, /workflowCellActions/, 'Bảng theo hộp không còn nút chuyển bước');
assert.match(html, /id="workflowProjectStages"/, 'Tab Tổng quan có khung bước cả dự án');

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

vm.runInContext('this.__testTransition = async (caseId, stageKey, action) => await workflowTransition(stageKey, action);', sandbox);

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
    assert.equal(overviewEls.workflowOverviewSummary.textContent,
        '1/3 hộp đã qua mọi bước · điểm nghẽn: Nhập liệu (2 hộp chờ/đang làm)', 'Đếm theo hộp thì ghi "hộp"');

    // 5. XH8: khung bước cả dự án.
    const els = {};
    const mk = tag => {
        const el = node(tag);
        el.listeners = {};
        el.classList = { add() {}, remove() {}, toggle() {} };
        el.addEventListener = (type, fn) => { el.listeners[type] = fn; };
        return el;
    };
    els.workflowProjectStages = mk('div');
    sandbox.document = { getElementById: id => els[id] || null, createElement: mk };
    sandbox.renderWorkflowProjectStages({ stages: [
        { key: 'normalization', label: 'Chuẩn hóa', enabled: true, status: 'pending', actions: [],
            blocked_code: 'entry_qc_not_finalized', blocked_message: 'Còn 2/5 bộ hồ sơ của dự án chưa chốt.' },
        { key: 'handover', label: 'Bàn giao', enabled: false, status: 'pending', actions: [] },
    ] });
    const texts = el => el.children.map(child => child.textContent);
    let [normRow, handRow] = els.workflowProjectStages.children;
    assert.ok(texts(normRow).includes('Còn 2/5 bộ hồ sơ của dự án chưa chốt.'), 'Hiện lý do bị chặn');
    assert.equal(normRow.children.filter(c => c.tagName === 'button').length, 0, 'Bị chặn: không có nút');
    assert.deepEqual(texts(handRow), ['Bàn giao', 'Không áp dụng']);

    sandbox.renderWorkflowProjectStages({ stages: [
        { key: 'normalization', label: 'Chuẩn hóa', enabled: true, status: 'done', actions: ['reopen'] },
        { key: 'handover', label: 'Bàn giao', enabled: true, status: 'in_progress', actions: ['complete'] },
    ] });
    [normRow, handRow] = els.workflowProjectStages.children;
    const buttons = row => row.children.filter(c => c.tagName === 'button');
    assert.deepEqual(buttons(normRow).map(b => b.textContent), ['Mở lại']);
    assert.deepEqual(buttons(handRow).map(b => b.textContent), ['Hoàn tất']);
    fetches = [];
    sandbox._mockCode = null;
    await buttons(handRow)[0].listeners.click();
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'bấm Hoàn tất bước dự án');
    assert.equal(fetches.length, 1);
    assert.equal(fetches[0].url, '/api/stages/handover/transition', 'Gọi API bước cả dự án');
    assert.deepEqual(JSON.parse(fetches[0].options.body), { action: 'complete', reason: null });

    // 6. XH8: bảng theo hộp không có cột Chuẩn hóa, Bàn giao.
    els.workflowCasesHead = mk('thead');
    els.workflowCasesBody = mk('tbody');
    vm.runInContext(`projectWorkflowConfig = { stages: [
        { key: 'data_entry', label: 'Nhập liệu' }, { key: 'entry_qc', label: 'Check nhập' },
        { key: 'normalization', label: 'Chuẩn hóa', project_level: true },
        { key: 'handover', label: 'Bàn giao', project_level: true } ] };`, sandbox);
    sandbox.renderWorkflowCases({
        enabled_stages: ['data_entry', 'entry_qc', 'normalization', 'handover'],
        items: [{ display_name: 'Hộp 1', case_key: 'h1', stages: {
            data_entry: { status: 'done' }, entry_qc: { status: 'pending' },
            normalization: { status: 'pending' }, handover: { status: 'pending' } } }],
    });
    assert.deepEqual(texts(els.workflowCasesHead.children[0]), ['Hồ sơ', 'Nhập liệu', 'Check nhập']);
    assert.equal(els.workflowCasesBody.children[0].children.length, 3);

    // 7. XC1: ô Check nhập của bộ đạt còn file chờ người nhập xác nhận cả bộ.
    const qcCell = sandbox.renderDossierEntryQcCell({ case_id: 1, folder_key: 'h1/01', label: 'Hộp 1 / Hồ sơ 01',
        entry_qc: { state: 'passed_unconfirmed', passed: true, rate_percent: 1, threshold_percent: 5 } });
    assert.equal(qcCell.children[0].textContent, 'Đạt, chờ người nhập xác nhận cả bộ (1% / ngưỡng 5%)');
    assert.match(qcCell.children[0].className, /text-info/);

    console.log('Project workflow self-check passed.');
})().catch(e => { console.error(e); process.exitCode = 1; });
