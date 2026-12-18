// XH3: Admin giao / thu hồi / chuyển giao theo bộ hồ sơ, cho cả người nhập lẫn người kiểm tra.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'frontend', 'admin.html'), 'utf8');
const workflowJs = fs.readFileSync(path.join(root, 'frontend', 'js', 'project_workflow.js'), 'utf8');
const managementJs = fs.readFileSync(path.join(root, 'frontend', 'js', 'project_management.js'), 'utf8');
const adminPageJs = fs.readFileSync(path.join(root, 'frontend', 'admin-page.js'), 'utf8');

// 1. admin.html: tab "Hồ sơ chờ giao" thay "Hộp chờ giao nhập"; "Hồ sơ cần xử lý" thay "Hộp cần xử lý".
assert.match(html, /id="actionNeededDossiersModal"/);
assert.match(html, /id="caseRevokeModal"/);
assert.match(html, /id="workflow-dossiers-tab"[^>]*>Hồ sơ chờ giao</);
assert.match(html, /id="workflow-dossiers-pane"/);
assert.match(html, /id="actionNeededDossiersBtn"/);
assert.doesNotMatch(html, /Hộp chờ giao nhập|workflow-ready-input|Hộp cần xử lý|Phân chia lại/);

// 2. CSP
assert.doesNotMatch(workflowJs, /innerHTML|insertAdjacentHTML|document\.write/, 'project_workflow.js must use textContent only');
assert.match(html, /data-admin-action="open-action-needed-dossiers"/);
assert.match(html, /data-admin-action="submit-case-revoke"/);
assert.match(adminPageJs, /'open-action-needed-dossiers': \(\) => openActionNeededDossiers\(\)/);
assert.match(adminPageJs, /'submit-case-revoke':/);

// 3. API cũ theo hộp đã gỡ.
for (const source of [workflowJs, managementJs]) {
    assert.doesNotMatch(source, /ready-input-cases|assign-input|revoke-input|action-needed-cases/);
}

// 5. R9: múi giờ Việt Nam và ?v= đã nâng.
assert.match(managementJs, /timeZone:\s*'Asia\/Ho_Chi_Minh'/, 'project_management.js must format with Asia/Ho_Chi_Minh');
assert.doesNotMatch(managementJs, /due_at\.substring\(0,\s*16\)/, 'due_at must not use UTC substring');
assert.doesNotMatch(managementJs, /assigned_at\.substring\(0,\s*16\)/, 'assigned_at must not use UTC substring');
assert.match(html, /project_management\.js\?v=2\.35/, 'admin.html must load project_management.js?v=2.35');
assert.match(html, /project_workflow\.js\?v=1\.23/, 'admin.html must load project_workflow.js?v=1.23');

// 6. Fix infinite recursion in formatVietnamDateTime and verify actual timezone output
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');
const ctx = vm.createContext({});
ctx.window = ctx; // Simulate browser global scope
ctx.document = { 
    getElementById: () => null, 
    querySelectorAll: () => [], 
    createElement: () => ({ classList: {}, appendChild: () => {}, setAttribute: () => {}, style: {} }) 
};
ctx.console = console;
ctx.Intl = Intl; // Expose Intl for DateTimeFormat

// Try running both scripts sequentially. Should not throw recursion error.
vm.runInContext(managementJs, ctx);
vm.runInContext(workflowJs, ctx);

// Verify actual timezone formatting matches Vietnam time UTC+7
const tzResult = vm.runInContext('formatVietnamDateTime("2026-10-14T08:30:00Z")', ctx);
assert.strictEqual(tzResult, '2026-10-14 15:30', 'formatVietnamDateTime must convert UTC to VN time correctly (15:30)');

function fakeElement(tag) {
    return {
        tagName: String(tag).toUpperCase(),
        className: '',
        textContent: '',
        value: '',
        disabled: false,
        children: [],
        listeners: {},
        appendChild(child) { this.children.push(child); return child; },
        replaceChildren(...items) { this.children = items; },
        addEventListener(type, handler) { this.listeners[type] = handler; },
    };
}

function findAll(node, predicate, out = []) {
    if (predicate(node)) out.push(node);
    (node.children || []).forEach(child => findAll(child, predicate, out));
    return out;
}

// 7. Tab "Hồ sơ chờ giao" và khung thu hồi chạy thật với dữ liệu đúng dạng API /dossiers.
const DOSSIERS = {
    project_id: 1,
    handover_locked: false,
    dossiers: [
        {
            case_id: 7, case_key: '2020/003', folder_key: '2020/003/0007', label: 'Hộp 3 / Hồ sơ 0007', pdf_count: 6,
            input: null,
            reviewer: { assignment_id: 11, user_id: 3, username: 'hc2', full_name: 'Người kiểm', due_at: '2026-12-10T01:00:00+00:00' },
            entry_qc: null,
        },
        {
            case_id: 7, case_key: '2020/003', folder_key: '2020/003/0008', label: 'Hộp 3 / Hồ sơ 0008', pdf_count: 2,
            input: { assignment_id: 12, user_id: 4, username: 'ctv1', full_name: 'Người nhập', due_at: null },
            reviewer: null,
            entry_qc: { state: 'failed', passed: false, rate_percent: 9, threshold_percent: 5 },
        },
    ],
    eligible_users: {
        input: [
            { id: 3, username: 'hc2', full_name: 'Người kiểm', account_type: 'staff' },
            { id: 4, username: 'ctv1', full_name: 'Người nhập', account_type: 'ctv' },
            { id: 5, username: 'nv5', full_name: 'Nhân viên 5', account_type: 'staff' },
        ],
        reviewer: [
            { id: 3, username: 'hc2', full_name: 'Người kiểm', account_type: 'staff' },
            { id: 4, username: 'ctv0', full_name: 'Trùng người nhập', account_type: 'staff' },
            { id: 6, username: 'nv6', full_name: 'Nhân viên 6', account_type: 'staff' },
        ],
    },
};

(async () => {
    const elements = {};
    ['workflowDossiersBody', 'workflowDossiersSummary', 'caseRevokeTargetInfo', 'caseRevokeRoleLabel',
        'caseRevokeReasonSelect', 'caseRevokeNoteInput', 'caseRevokeNewUserSelect', 'submitCaseRevokeBtn',
        'caseRevokeModal', 'actionNeededDossiersSummary', 'actionNeededDossiersBody', 'actionNeededDossiersModal'].forEach(id => { elements[id] = fakeElement(id.endsWith('Select') ? 'select' : 'div'); });
    const body = elements.workflowDossiersBody;
    const calls = [];
    const alerts = [];
    const toasts = [];
    const uiCtx = vm.createContext({
        console,
        Intl,
        setTimeout,
        clearTimeout,
        alert: message => alerts.push(message),
        document: {
            getElementById: id => elements[id] || null,
            querySelectorAll: () => [],
            createElement: fakeElement,
        },
        bootstrap: { Modal: { getOrCreateInstance: () => ({ show() {} }), getInstance: () => ({ hide() {} }) } },
    });
    uiCtx.window = uiCtx;
    vm.runInContext(managementJs, uiCtx);
    vm.runInContext(workflowJs, uiCtx);
    let refreshed = 0;
    uiCtx.apiCall = async (url, options) => {
        calls.push({ url, options });
        return url.endsWith('/dossiers') ? { status: 'ok', data: DOSSIERS } : { status: 'ok' };
    };
    uiCtx.refreshProjectWorkflow = async () => { refreshed += 1; return true; };
    uiCtx.loadProjectList = async () => true;
    uiCtx.projectWorkflowProjectId = 1;
    uiCtx.showSuccessToast = message => toasts.push(message);

    uiCtx.renderWorkflowDossiers(DOSSIERS);
    assert.strictEqual(elements.workflowDossiersSummary.textContent,
        '2 bộ hồ sơ: 1 bộ chưa giao người nhập, 1 bộ chưa giao người kiểm tra. Hạn mỗi bộ tính từ lúc giao.');
    assert.strictEqual(body.children.length, 2, 'Mỗi bộ hồ sơ một dòng');
    let [first, second] = body.children;
    assert.strictEqual(first.children.length, 5, 'Cột: Bộ hồ sơ, Số PDF, Người nhập, Người kiểm tra, Check nhập');
    // XH5: cột Check nhập: kết quả theo bộ và nút mở hộp thoại của đúng bộ.
    assert.strictEqual(first.children[4].children[0].textContent, 'Chưa chốt');
    assert.strictEqual(second.children[4].children[0].textContent, 'Không đạt, chờ người nhập xác nhận (9% / ngưỡng 5%)');
    const opened = [];
    uiCtx.openEntryQc = (...args) => opened.push(args);
    uiCtx.renderWorkflowDossiers(DOSSIERS);
    const qcBtn = findAll(body.children[1].children[4], node => node.tagName === 'BUTTON')[0];
    assert.strictEqual(qcBtn.textContent, 'Check nhập');
    qcBtn.listeners.click();
    assert.deepStrictEqual(opened, [[7, '2020/003/0008', 'Hộp 3 / Hồ sơ 0008']]);
    delete uiCtx.openEntryQc;
    uiCtx.renderWorkflowDossiers(DOSSIERS);
    [first, second] = body.children;
    assert.strictEqual(first.children[0].children[0].textContent, 'Hộp 3 / Hồ sơ 0007');
    assert.strictEqual(first.children[1].textContent, '6');

    // Bộ 0007 chưa có người nhập: danh sách bỏ người kiểm tra của chính bộ đó (BR-04).
    const select = findAll(first.children[2], node => node.tagName === 'SELECT')[0];
    assert.deepStrictEqual(select.children.map(option => option.value), ['', '4', '5']);
    const assignBtn = findAll(first.children[2], node => node.tagName === 'BUTTON' && node.textContent === 'Giao')[0];
    assert.ok(assignBtn && assignBtn.listeners.click, 'Phải có nút Giao');

    await withTimeout(assignBtn.listeners.click(), 'Giao khi chưa chọn người bị treo');
    assert.strictEqual(calls.length, 0, 'Chưa chọn người thì không gọi API');
    assert.deepStrictEqual(alerts, ['Vui lòng chọn người nhập.']);

    select.value = '5';
    await withTimeout(assignBtn.listeners.click(), 'Giao bị treo');
    assert.strictEqual(calls.length, 1);
    assert.strictEqual(calls[0].url, '/api/projects/1/dossiers/assign');
    assert.strictEqual(calls[0].options.method, 'POST');
    assert.deepStrictEqual(JSON.parse(calls[0].options.body),
        { case_id: 7, folder_key: '2020/003/0007', role: 'input', user_id: 5 });
    assert.strictEqual(refreshed, 1, 'Giao xong vẽ lại tab');
    assert.strictEqual(assignBtn.disabled, false);
    assert.deepStrictEqual(toasts, ['Đã giao Hộp 3 / Hồ sơ 0007 cho Nhân viên 5 (người nhập).']);

    // Máy chủ từ chối: không báo thành công.
    uiCtx.apiCall = async (url, options) => { calls.push({ url, options }); return null; };
    await withTimeout(assignBtn.listeners.click(), 'Giao lỗi bị treo');
    assert.strictEqual(toasts.length, 1, 'Giao lỗi không báo thành công');

    // Bộ 0008 chưa có người kiểm tra: danh sách người kiểm bỏ người nhập của bộ (BR-04).
    const reviewerSelect = findAll(second.children[3], node => node.tagName === 'SELECT')[0];
    assert.deepStrictEqual(reviewerSelect.children.map(option => option.value), ['', '3', '6']);

    // Bộ 0007 đã có người kiểm: nút Thu hồi / Giao lại mở khung theo đúng vai trò.
    uiCtx.apiCall = async (url, options) => {
        calls.push({ url, options });
        return url.endsWith('/dossiers') ? { status: 'ok', data: DOSSIERS } : { status: 'ok' };
    };
    assert.match(first.children[3].children[0].textContent, /Người kiểm/);
    const revokeBtn = findAll(first.children[3], node => node.tagName === 'BUTTON' && node.textContent === 'Thu hồi / Giao lại')[0];
    assert.ok(revokeBtn, 'Bộ đã giao có nút Thu hồi / Giao lại');
    await withTimeout(revokeBtn.listeners.click(), 'Mở khung thu hồi bị treo');
    assert.strictEqual(elements.caseRevokeRoleLabel.textContent, 'người kiểm tra');
    assert.strictEqual(elements.caseRevokeTargetInfo.textContent, 'Hộp 3 / Hồ sơ 0007 – người kiểm tra: Người kiểm');
    // Người nhận mới: bỏ người đang giữ (3); bộ chưa có người nhập nên không loại thêm ai.
    assert.deepStrictEqual(elements.caseRevokeNewUserSelect.children.map(option => option.value), ['', '4', '6']);

    elements.caseRevokeReasonSelect.value = 'overdue';
    elements.caseRevokeNewUserSelect.value = '6';
    const before = calls.length;
    await withTimeout(uiCtx.submitCaseRevoke(), 'Thu hồi bị treo');
    const revokeCall = calls[before];
    assert.strictEqual(revokeCall.url, '/api/projects/1/dossiers/revoke');
    assert.deepStrictEqual(JSON.parse(revokeCall.options.body), {
        case_id: 7, folder_key: '2020/003/0007', role: 'reviewer', reason: 'overdue', note: null, new_user_id: 6,
    });
    assert.strictEqual(alerts[alerts.length - 1], 'Đã chuyển giao bộ hồ sơ.');

    // Bộ 0008: người nhập đang giữ là 4; khung thu hồi người nhập bỏ 4 khỏi danh sách nhận mới.
    const inputRevokeBtn = findAll(second.children[2], node => node.tagName === 'BUTTON' && node.textContent === 'Thu hồi / Giao lại')[0];
    await withTimeout(inputRevokeBtn.listeners.click(), 'Mở khung thu hồi người nhập bị treo');
    assert.deepStrictEqual(elements.caseRevokeNewUserSelect.children.map(option => option.value), ['', '3', '5']);

    // Dự án đã khóa bàn giao: không còn nút giao / thu hồi.
    body.replaceChildren();
    uiCtx.renderWorkflowDossiers({ ...DOSSIERS, handover_locked: true });
    const lockedButtons = findAll(body, node => node.tagName === 'BUTTON');
    assert.deepStrictEqual(lockedButtons, [], 'Dự án đã khóa bàn giao thì không giao / thu hồi được');

    // XH6c (D12): bộ chỉ có file bìa: lời lỗi dữ liệu, không có ô giao, không tính vào số bộ chưa giao.
    const COVER = { case_id: 7, case_key: '2020/003', folder_key: '2020/003/0009', label: 'Hộp 3 / Hồ sơ 0009',
        pdf_count: 1, input: null, reviewer: null, entry_qc: null, cover_only: true,
        data_error: 'Bộ hồ sơ chỉ có file bìa, chưa có PDF văn bản: tải bổ sung hoặc xóa bìa.' };
    body.replaceChildren();
    uiCtx.renderWorkflowDossiers({ ...DOSSIERS, dossiers: [...DOSSIERS.dossiers, COVER] });
    assert.strictEqual(elements.workflowDossiersSummary.textContent,
        '3 bộ hồ sơ: 1 bộ chưa giao người nhập, 1 bộ chưa giao người kiểm tra. Hạn mỗi bộ tính từ lúc giao.'
        + ' 1 bộ chỉ có file bìa (lỗi dữ liệu).');
    const coverRow = body.children[2];
    assert.strictEqual(coverRow.children[0].children[1].textContent, COVER.data_error);
    assert.strictEqual(coverRow.children[0].children[1].className, 'small text-danger');
    for (const index of [2, 3]) {
        assert.strictEqual(coverRow.children[index].textContent, 'Không giao được (lỗi dữ liệu)');
        assert.deepStrictEqual(findAll(coverRow.children[index], node => ['SELECT', 'BUTTON'].includes(node.tagName)), []);
    }

    // "Hồ sơ cần xử lý": bộ chỉ có bìa hiện lỗi dữ liệu, không có nút thu hồi; việc quá hạn vẫn có nút.
    uiCtx.renderActionNeededDossiers([
        { project_name: 'DA', label: 'Hộp 3 / Hồ sơ 0009', role: null, role_label: 'Lỗi dữ liệu', issues: ['cover_only'],
          message: COVER.data_error, is_overdue: false },
        { project_name: 'DA', label: 'Hộp 3 / Hồ sơ 0008', role: 'input', issues: ['overdue'], is_overdue: true,
          overdue_hours: 5, assignee_full_name: 'Người nhập', assignee_username: 'ctv1', due_at: '2026-12-01T01:00:00Z' },
    ]);
    assert.match(elements.actionNeededDossiersSummary.textContent, /^Có 2 việc cần xử lý \(bộ chỉ có file bìa/);
    const [coverItem, overdueItem] = elements.actionNeededDossiersBody.children;
    assert.strictEqual(coverItem.children[2].textContent, 'Lỗi dữ liệu');
    assert.deepStrictEqual(coverItem.children[4].children.map(node => node.textContent),
        ['Chỉ có file bìa', COVER.data_error]);
    assert.deepStrictEqual(findAll(coverItem, node => node.tagName === 'BUTTON'), [], 'Bộ chỉ có bìa: không thu hồi');
    assert.strictEqual(coverItem.children[6].textContent, 'Sửa dữ liệu PDF');
    assert.strictEqual(findAll(overdueItem, node => node.tagName === 'BUTTON')[0].textContent, 'Thu hồi / Giao lại');

    // Mở từ thẻ "Bộ hồ sơ quá hạn" (Thống kê): chỉ việc quá hạn; thu hồi xong nạp lại vẫn giữ bộ lọc.
    const NEEDED = [
        { project_id: 7, project_name: 'DA', label: 'Hộp 3 / Hồ sơ 0009', role: null, role_label: 'Lỗi dữ liệu',
          issues: ['cover_only'], message: COVER.data_error, is_overdue: false },
        { project_id: 7, project_name: 'DA', case_id: 3, folder_key: 'F8', label: 'Hộp 3 / Hồ sơ 0008', role: 'input',
          issues: ['overdue'], is_overdue: true, overdue_hours: 5, assignee_user_id: 4, assignee_full_name: 'Người nhập',
          assignee_username: 'ctv1', due_at: '2026-12-01T01:00:00Z' },
        { project_id: 7, project_name: 'DA', case_id: 3, folder_key: 'F5', label: 'Hộp 3 / Hồ sơ 0005', role: 'reviewer',
          issues: ['user_locked'], is_overdue: false, assignee_user_id: 3, assignee_full_name: 'Người kiểm',
          assignee_username: 'hc2', assignee_locked: true },
    ];
    const neededUrls = [];
    uiCtx.apiCall = async (url, options) => {
        calls.push({ url, options });
        if (url.startsWith('/api/projects/action-needed-dossiers')) { neededUrls.push(url); return { status: 'ok', data: NEEDED }; }
        return url.endsWith('/dossiers') ? { status: 'ok', data: DOSSIERS } : { status: 'ok' };
    };
    await withTimeout(uiCtx.openActionNeededDossiers(7, { overdueOnly: true }), 'Mở danh sách quá hạn bị treo');
    assert.strictEqual(neededUrls.pop(), '/api/projects/action-needed-dossiers?project_id=7');
    assert.deepStrictEqual(elements.actionNeededDossiersBody.children.map(row => findAll(row.children[1], node => node.tagName === 'STRONG')[0].textContent), ['Hộp 3 / Hồ sơ 0008']);
    assert.match(elements.actionNeededDossiersSummary.textContent, /^Có 1 việc quá hạn chưa xong/);
    const overdueRevokeBtn = findAll(elements.actionNeededDossiersBody, node => node.tagName === 'BUTTON')[0];
    await withTimeout(overdueRevokeBtn.listeners.click(), 'Mở thu hồi từ danh sách quá hạn bị treo');
    elements.caseRevokeNewUserSelect.value = '';
    await withTimeout(uiCtx.submitCaseRevoke(), 'Thu hồi từ danh sách quá hạn bị treo');
    assert.strictEqual(neededUrls.pop(), '/api/projects/action-needed-dossiers?project_id=7', 'nạp lại đúng dự án');
    assert.strictEqual(elements.actionNeededDossiersBody.children.length, 1, 'nạp lại vẫn chỉ hiện việc quá hạn');
    // Nút "Hồ sơ cần xử lý" ở tab Dự án: hiện đủ mọi việc.
    await withTimeout(uiCtx.openActionNeededDossiers(), 'Mở danh sách đầy đủ bị treo');
    assert.strictEqual(neededUrls.pop(), '/api/projects/action-needed-dossiers');
    assert.strictEqual(elements.actionNeededDossiersBody.children.length, 3);
    assert.match(elements.actionNeededDossiersSummary.textContent, /^Có 3 việc cần xử lý/);
    uiCtx.renderActionNeededDossiers([], { overdueOnly: true });
    assert.strictEqual(elements.actionNeededDossiersSummary.textContent, 'Hiện không có bộ hồ sơ nào quá hạn.');

    console.log('Dossier assignment self-check passed.');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
