// XH4: trang nhập hiện "Bộ hồ sơ đang giữ" và nút "Xin hồ sơ mới" (Q2–Q6).
// XH6 (D4): bộ không đạt Check nhập: file có lỗi (mở lại bản nhập) và nút xác nhận cả bộ.
// XC2 (D17): bộ đạt còn file chờ xác nhận (passed_unconfirmed) cũng có file đã sửa và nút "Xác nhận cả bộ".
// XH6c (D13): bộ đã nộp xong vào phần "Lịch sử" (thu gọn); bộ chỉ có bìa (D12) ghi chờ Admin xử lý.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const indexPage = fs.readFileSync('frontend/index-page.js', 'utf8');
const workspaceJs = fs.readFileSync('frontend/js/project_workspace.js', 'utf8');

assert.match(html, /id="employeeDossierPanel"/);
assert.match(html, /id="requestDossierButton" data-action="requestInputDossier"/);
assert.match(html, /<details id="employeeDossierHistory" class="[^"]*\bd-none\b[^"]*">/, 'Lịch sử mặc định thu gọn, ẩn khi trống');
assert.match(html, /id="employeeDossierHistoryList"/);
assert.match(html, /id="employeeDossierHistoryCount"/);
assert.match(html, /js\/project_workspace\.js\?v=1\.10/);
assert.match(html, /index-page\.js\?v=1\.08/);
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
        listeners: {},
        addEventListener(type, handler) { this.listeners[type] = handler; },
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
                     toggle(c, force) { if (force) classes.add(c); else classes.delete(c); } },
        appendChild(child) { this.children.push(child); return child; },
        replaceChildren(...items) { this.children = items; },
    };
}

(async () => {
    const elements = {};
    ['employeeDossierPanel', 'employeeDossierList', 'employeeDossierStatus', 'requestDossierButton',
     'employeeDossierHistory', 'employeeDossierHistoryList', 'employeeDossierHistoryCount']
        .forEach(id => { elements[id] = fakeElement(id === 'requestDossierButton' ? 'button' : 'div'); });
    const calls = [];
    const toasts = [];
    const alerts = [];
    const opened = [];
    let confirmAnswer = false;
    let reply = null;
    const ctx = vm.createContext({
        console, Intl, Date, Number, String, Array,
        document: { getElementById: id => elements[id] || null, createElement: fakeElement },
        localStorage: { getItem: () => null, setItem() {} },
        showSuccessToast: message => toasts.push(message),
        alert: message => alerts.push(message),
        confirm: () => confirmAnswer,
        selectFileFromQueue: index => opened.push(index),
        uploadedFilesQueue: [
            { relative_path: '2020/003/0006/a.pdf', submission_id: 70 },
            { relative_path: '2020/003/0006/b.pdf', submission_id: 71 },
        ],
    });
    ctx.window = ctx;
    vm.runInContext(workspaceJs, ctx);
    ctx.apiCall = async (url, options) => {
        const call = { url, method: (options && options.method) || 'GET' };
        if (options && options.body) call.body = JSON.parse(options.body);
        calls.push(call);
        return reply(url, options);
    };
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
    assert.equal(items[1].children[1].textContent, 'Đã nộp xong (đã nộp 2/2 PDF), chờ kiểm');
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

    // XH6: kết quả Check nhập của từng bộ đang giữ.
    const texts = node => [node.textContent, ...(node.children || []).flatMap(texts)];
    const buttons = node => (node.children || []).flatMap(child =>
        (child.tagName === 'BUTTON' ? [child] : []).concat(buttons(child)));
    const FAILED = {
        case_id: 7, folder_key: '2020/003/0006', label: 'Hộp 3 / Hồ sơ 0006', document_count: 2, submitted_count: 2,
        done: true,
        entry_qc: { state: 'failed', passed: false, rate_percent: 9, threshold_percent: 5 },
        error_files: [{ name: 'b.pdf', relative_path: '2020/003/0006/b.pdf', submission_id: 71, changed_field_count: 3 },
                      { name: 'mat.pdf', relative_path: '2020/003/0006/mat.pdf', submission_id: 99, changed_field_count: 1 }],
    };
    const PASSED = { case_id: 7, folder_key: '2020/003/0005', label: 'Hộp 3 / Hồ sơ 0005', document_count: 1,
        submitted_count: 1, done: true, entry_qc: { state: 'passed', passed: true, rate_percent: 1, threshold_percent: 5 },
        error_files: [] };
    const ACKED = Object.assign({}, FAILED, { folder_key: '2020/003/0004', label: 'Hộp 3 / Hồ sơ 0004',
        entry_qc: { state: 'acknowledged', passed: false, rate_percent: 9, threshold_percent: 5 } });
    const ACK_BLOCKED = { held: [FAILED, PASSED, ACKED], can_request: false, available_count: 2,
        blocked_reason: 'Xem lại và xác nhận 1 bộ hồ sơ không đạt Check nhập liệu rồi mới xin bộ mới: Hộp 3 / Hồ sơ 0006.' };
    ctx.renderEmployeeDossiers(ACK_BLOCKED);
    const [failedLi, passedLi, ackedLi] = elements.employeeDossierList.children;
    assert.ok(texts(failedLi).includes('Check nhập: Không đạt, tỷ lệ lỗi 9% (ngưỡng 5%). Xem lại các file có lỗi (ô người kiểm đã sửa được tô sáng) rồi bấm "Xác nhận cả bộ".'));
    assert.deepEqual(buttons(failedLi).map(b => b.textContent), ['b.pdf (3 ô đã sửa)', 'mat.pdf (1 ô đã sửa)', 'Xác nhận cả bộ']);
    assert.ok(texts(passedLi).includes('Check nhập: Đạt, tỷ lệ lỗi 1% (ngưỡng 5%).'));
    assert.deepEqual(buttons(passedLi), [], 'Bộ đạt: không có file lỗi, không có nút xác nhận');
    assert.ok(texts(ackedLi).includes('Check nhập: Không đạt, tỷ lệ lỗi 9% (ngưỡng 5%). Bạn đã xác nhận cả bộ.'));
    assert.deepEqual(buttons(ackedLi).map(b => b.textContent), ['b.pdf (3 ô đã sửa)', 'mat.pdf (1 ô đã sửa)'], 'Đã xác nhận: không còn nút xác nhận');
    assert.equal(elements.requestDossierButton.disabled, true);
    assert.equal(elements.employeeDossierStatus.textContent, ACK_BLOCKED.blocked_reason);

    // Bấm file lỗi: mở đúng tệp trong hàng chờ (bản nhập mở lại, ô đã sửa tô sáng); không có trong hàng chờ: báo.
    const [fileBtn, missingBtn, ackBtn] = buttons(failedLi);
    fileBtn.listeners.click();
    assert.deepEqual(opened, [1]);
    missingBtn.listeners.click();
    assert.deepEqual(opened, [1]);
    assert.equal(alerts.length, 1);

    // Xác nhận: hủy hộp hỏi thì không gọi; đồng ý thì POST đúng bộ, tải lại khung, báo thành công.
    calls.length = 0;
    toasts.length = 0;
    await withTimeout(ackBtn.listeners.click(), 'Xác nhận bị treo');
    assert.equal(calls.length, 0, 'Không đồng ý thì không gửi');
    confirmAnswer = true;
    reply = (url, options) => (options && options.method === 'POST'
        ? { status: 'ok', data: {} }
        : { status: 'ok', data: { held: [PASSED], can_request: true, blocked_reason: null, available_count: 2 } });
    await withTimeout(ackBtn.listeners.click(), 'Xác nhận bị treo');
    assert.deepEqual(calls, [
        { url: '/api/projects/5/workflow/dossiers/entry-qc/acknowledge', method: 'POST',
          body: { case_id: 7, folder_key: '2020/003/0006' } },
        { url: '/api/projects/5/dossiers/request-input', method: 'GET' },
    ]);
    assert.deepEqual(toasts, ['Đã xác nhận cả bộ Hộp 3 / Hồ sơ 0006.']);
    assert.equal(elements.requestDossierButton.disabled, false, 'Tải lại khung theo máy chủ');

    // XC2 (D17): bộ đạt còn file chờ xác nhận: file người kiểm đã sửa và nút "Xác nhận cả bộ"; báo số file hoàn thành.
    const UNCONFIRMED = Object.assign({}, PASSED, { folder_key: '2020/003/0007', label: 'Hộp 3 / Hồ sơ 0007',
        entry_qc: { state: 'passed_unconfirmed', passed: true, rate_percent: 1, threshold_percent: 5 },
        error_files: [{ name: 'b.pdf', relative_path: '2020/003/0006/b.pdf', submission_id: 71, changed_field_count: 1 }] });
    ctx.renderEmployeeDossiers({ held: [UNCONFIRMED], can_request: false, available_count: 2, blocked_reason: 'x' });
    const unconfirmedLi = elements.employeeDossierList.children[0];
    assert.ok(texts(unconfirmedLi).includes('Check nhập: Đạt, tỷ lệ lỗi 1% (ngưỡng 5%). Xem lại các file người kiểm đã sửa (nếu có) rồi bấm "Xác nhận cả bộ".'));
    assert.deepEqual(buttons(unconfirmedLi).map(b => b.textContent), ['b.pdf (1 ô đã sửa)', 'Xác nhận cả bộ']);
    calls.length = 0;
    toasts.length = 0;
    reply = (url, options) => (options && options.method === 'POST'
        ? { status: 'ok', data: { state: 'passed', confirmed_files: 3 } }
        : { status: 'ok', data: { held: [PASSED], can_request: true, blocked_reason: null, available_count: 2 } });
    await withTimeout(buttons(unconfirmedLi).at(-1).listeners.click(), 'Xác nhận bộ đạt bị treo');
    assert.deepEqual(calls[0], { url: '/api/projects/5/workflow/dossiers/entry-qc/acknowledge', method: 'POST',
        body: { case_id: 7, folder_key: '2020/003/0007' } });
    assert.deepEqual(toasts, ['Đã xác nhận cả bộ Hộp 3 / Hồ sơ 0007: 3 file hoàn thành.']);

    // Máy chủ từ chối: không báo thành công, bật lại nút.
    ctx.renderEmployeeDossiers(ACK_BLOCKED);
    const retryBtn = buttons(elements.employeeDossierList.children[0]).at(-1);
    calls.length = 0;
    reply = () => null;
    await withTimeout(retryBtn.listeners.click(), 'Xác nhận lỗi bị treo');
    assert.equal(calls.length, 1);
    assert.equal(toasts.length, 1);
    assert.equal(retryBtn.disabled, false);

    // XH6c (D13): máy chủ chia phần; bộ đã nộp xong vào Lịch sử, mỗi dòng ghi trạng thái.
    const HISTORY = {
        held: [
            Object.assign({}, FAILED, { section: 'active' }),
            { folder_key: '2020/003/0009', label: 'Hộp 3 / Hồ sơ 0009', document_count: 2, submitted_count: 0,
              done: false, section: 'active' },
            Object.assign({}, PASSED, { section: 'history' }),
            Object.assign({}, ACKED, { section: 'history' }),
            { folder_key: '2020/003/0003', label: 'Hộp 3 / Hồ sơ 0003', document_count: 2, submitted_count: 2,
              done: true, entry_qc: null, section: 'history' },
            { folder_key: '2020/003/0002', label: 'Hộp 3 / Hồ sơ 0002', document_count: 0, submitted_count: 0,
              done: true, cover_only: true, entry_qc: null, section: 'history' },
        ],
        can_request: false, available_count: 1, blocked_reason: 'x',
    };
    ctx.renderEmployeeDossiers(HISTORY);
    const nameOf = li => li.children[0].textContent;
    assert.deepEqual(elements.employeeDossierList.children.map(nameOf), ['Hộp 3 / Hồ sơ 0006', 'Hộp 3 / Hồ sơ 0009'],
        'Đang giữ: chưa nộp xong hoặc không đạt chờ xác nhận');
    const historyItems = elements.employeeDossierHistoryList.children;
    assert.deepEqual(historyItems.map(nameOf),
        ['Hộp 3 / Hồ sơ 0005', 'Hộp 3 / Hồ sơ 0004', 'Hộp 3 / Hồ sơ 0003', 'Hộp 3 / Hồ sơ 0002']);
    assert.equal(elements.employeeDossierHistoryCount.textContent, '4');
    assert.equal(elements.employeeDossierHistory.classList.contains('d-none'), false, 'Có lịch sử thì hiện');
    assert.ok(texts(historyItems[0]).includes('Check nhập: Đạt, tỷ lệ lỗi 1% (ngưỡng 5%).'));
    assert.ok(texts(historyItems[1]).includes('Check nhập: Không đạt, tỷ lệ lỗi 9% (ngưỡng 5%). Bạn đã xác nhận cả bộ.'));
    assert.equal(historyItems[2].children[1].textContent, 'Đã nộp xong (đã nộp 2/2 PDF), chờ kiểm');
    assert.equal(historyItems[3].children[1].textContent, 'Bộ chỉ có file bìa, chưa có PDF văn bản: chờ Admin xử lý');
    // Chỉ còn lịch sử: lời trạng thái coi như chưa giữ bộ nào.
    ctx.renderEmployeeDossiers({ held: HISTORY.held.slice(2), can_request: true, blocked_reason: null, available_count: 1 });
    assert.equal(elements.employeeDossierList.children.length, 0);
    assert.equal(elements.employeeDossierStatus.textContent,
        'Bạn chưa giữ bộ hồ sơ nào. Còn 1 bộ chờ nhập: bấm "Xin hồ sơ mới".');
    // Hết lịch sử: ẩn phần Lịch sử, danh sách cũ bị xóa.
    ctx.renderEmployeeDossiers({ held: [], can_request: true, blocked_reason: null, available_count: 1 });
    assert.equal(elements.employeeDossierHistoryList.children.length, 0);
    assert.equal(elements.employeeDossierHistory.classList.contains('d-none'), true);

    // XH10: bộ bị thu hồi (Admin cập nhật PDF làm bộ không còn / thay PDF) hiện đầu khung, trước bộ đang giữ.
    ctx.renderEmployeeDossiers({
        held: [{ folder_key: '2020/003/0009', label: 'Hộp 3 / Hồ sơ 0009', document_count: 1, submitted_count: 0, done: false }],
        revoked: [{ folder_key: '2020/003/0008', label: 'Hộp 3 / Hồ sơ 0008', end_reason: 'pdf_replaced',
                    reason_label: 'Admin thay PDF trong bộ hồ sơ', ended_at: '2026-12-09T01:00:00+00:00' }],
        can_request: true, blocked_reason: null, available_count: 2,
    });
    const revokedItems = elements.employeeDossierList.children;
    assert.equal(revokedItems.length, 2);
    assert.equal(revokedItems[0].children[0].textContent, 'Hộp 3 / Hồ sơ 0008');
    assert.equal(revokedItems[0].children[1].textContent,
        'Đã bị thu hồi lúc 09/12 08:00: Admin thay PDF trong bộ hồ sơ. Bạn có thể xin bộ hồ sơ khác.');
    assert.equal(revokedItems[1].children[0].textContent, 'Hộp 3 / Hồ sơ 0009');
    assert.equal(elements.requestDossierButton.disabled, false);

    console.log('Employee dossier request self-check: OK');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
