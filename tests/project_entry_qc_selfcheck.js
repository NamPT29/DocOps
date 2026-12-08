const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('frontend/js/project_entry_qc.js', 'utf8');
const workflowSource = fs.readFileSync('frontend/js/project_workflow.js', 'utf8');
const managementSource = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const html = fs.readFileSync('frontend/admin.html', 'utf8');

// --- static checks ---
assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|document\.write/, 'Render with textContent only.');
assert.doesNotMatch(
    source,
    /function\s+formatVietnamDateTime\b|(?:var|let|const)\s+formatVietnamDateTime\b|\bformatVietnamDateTime\s*=(?!=)/,
    'Reuse the shared formatter; never redeclare it.',
);

const scripts = Array.from(html.matchAll(/<script src="([^"]+)"/g), match => match[1]);
const entryIndex = scripts.findIndex(src => /^js\/project_entry_qc\.js\?v=[\d.]+$/.test(src));
const workflowIndex = scripts.findIndex(src => /^js\/project_workflow\.js\?v=[\d.]+$/.test(src));
assert.ok(entryIndex > workflowIndex && workflowIndex >= 0, 'project_entry_qc.js loads after project_workflow.js');
assert.ok(scripts.some(src => /^js\/project_workflow\.js\?v=[\d.]+$/.test(src)), 'project_workflow.js version check');

assert.match(workflowSource, /typeof openEntryQc === 'function'/, 'Check nhập button is rendered in the dossier tab');
// Check nhập vòng 2 đã bỏ (TG18): giao diện không còn lấy mẫu, check chéo, chốt/duyệt vòng 2.
assert.doesNotMatch(workflowSource, /entry_qc_round2/, 'Không còn mã chặn vòng 2');
assert.doesNotMatch(source, /round2|Vòng 2|vòng 2|openRound2Item/i, 'Không còn giao diện vòng 2');
assert.doesNotMatch(source, /\.checked_at\b/, 'Không dùng item.checked_at');
assert.doesNotMatch(source, /sample\.rate_percent\b/, 'Không dùng sample.rate_percent');

// --- a small DOM ---
function element(tag) {
    const classes = new Set();
    return {
        tagName: String(tag).toUpperCase(),
        className: '',
        textContent: '',
        children: [],
        listeners: {},
        dataset: {},
        disabled: false,
        _value: '',
        get value() {
            if (this.tagName === 'SELECT') {
                const selectedOpt = this.children.find(c => c.tagName === 'OPTION' && c.selected);
                if (selectedOpt) return selectedOpt.value;
                if (this.children.length > 0 && this.children[0].tagName === 'OPTION') return this.children[0].value;
                return '';
            }
            return this._value;
        },
        set value(v) {
            this._value = v;
            if (this.tagName === 'SELECT') {
                this.children.forEach(c => {
                    if (c.tagName === 'OPTION') c.selected = (c.value === v);
                });
            }
        },
        classList: {
            add: name => classes.add(name),
            remove: name => classes.delete(name),
            toggle(name, force) { if (force) classes.add(name); else classes.delete(name); },
            contains: name => classes.has(name),
        },
        style: {},
        setAttribute(name, value) { this[name] = value; },
        append(...items) { this.children.push(...items); },
        appendChild(child) { this.children.push(child); return child; },
        insertBefore(newNode, referenceNode) {
            const idx = this.children.indexOf(referenceNode);
            if (idx >= 0) this.children.splice(idx, 0, newNode);
            else this.children.push(newNode);
            return newNode;
        },
        replaceChildren() { this.children = []; },
        addEventListener(type, handler) { this.listeners[type] = handler; },
        remove() {},
    };
}

const text = node => {
    if (typeof node === 'string') return node;
    if (node.nodeType === 3) return node.textContent; // Text node mock
    return [node.textContent, ...node.children.map(text)].join(' ');
};

const find = (node, predicate, found = []) => {
    if (predicate(node)) found.push(node);
    if (node.children) node.children.forEach(child => find(child, predicate, found));
    return found;
};

const requests = [];
let routes = {};
function respond(status, body) {
    return { ok: status >= 200 && status < 300, status, json: async () => body, blob: async () => body };
}

const body = element('body');
let confirmResult = false;
let promptResult = null;
let alertMessages = [];
let createdUrls = [];
let revokedUrls = [];
let toasts = [];

const formatter = managementSource.match(/function formatVietnamDateTime[\s\S]*?\n\}/)[0];
const authSource = fs.readFileSync('frontend/auth.js', 'utf8');
const errorFormatter = authSource.match(/function formatApiErrorDetail[\s\S]*?\n\}/)[0];

const sandbox = {
    console,
    Promise,
    Date,
    encodeURIComponent,
    projectWorkflowProjectId: 1,
    document: {
        body,
        createElement: tag => element(tag),
        createTextNode: txt => ({ nodeType: 3, textContent: txt, children: [] })
    },
    window: {
        confirm: msg => confirmResult,
        prompt: msg => promptResult,
        alert: msg => alertMessages.push(msg)
    },
    async authFetch(url, options = {}) {
        const bodyStr = options.body ? JSON.parse(options.body) : null;
        requests.push({ url, method: options.method || 'GET', body: bodyStr });
        const route = routes[`${options.method || 'GET'} ${url}`] || routes[`GET ${url}`];
        if (route) {
            const res = route();
            if (res && res._status) return respond(res._status, res._body);
            return respond(200, res);
        }
        return respond(404, { status: 'error', detail: 'Not found' });
    },
    WORKFLOW_STATUS_LABELS: { done: 'Xong', in_progress: 'Đang xử lý', pending: 'Chờ' },
    currentUser: { role: 'admin' },
    refreshProjectWorkflow: () => { refreshCount++; },
    showSuccessToast: message => toasts.push(message),
    URL: {
        createObjectURL: (blob) => {
            const url = 'blob:test-' + Math.random();
            createdUrls.push(url);
            return url;
        },
        revokeObjectURL: (url) => {
            revokedUrls.push(url);
        }
    }
};
vm.runInNewContext(formatter + '\n' + errorFormatter + '\n' + source, sandbox);

const API = '/api/projects/1/workflow/dossiers/entry-qc';
const GET_0008 = `GET ${API}?case_id=2&folder_key=${encodeURIComponent('2020/003/0008')}`;

function summary(extra) {
    return {
        status: 'ok',
        data: Object.assign({
            case_id: 2, folder_key: '2020/003/0008', label: 'Hộp 3 / Hồ sơ 0008',
            documents_total: 2, documents_approved: 2, review_done: true, live: null, result: null,
            state: 'not_finalized', can_finalize: true, blocked_code: null, blocked_reason: null,
        }, extra || {}),
    };
}

async function open(name) {
    body.replaceChildren();
    await sandbox.openEntryQc(2, '2020/003/0008', name);
    const overlay = body.children[body.children.length - 1];
    return { overlay, txt: text(overlay) };
}

const buttonOf = (overlay, label) => find(overlay, n => n.tagName === 'BUTTON' && n.textContent === label)[0];

async function runTest() {
    // XH5: hộp thoại theo bộ hồ sơ; khóa bộ có "/" đi qua tham số truy vấn đã mã hóa.
    assert.match(workflowSource, /openEntryQc\(dossier\.case_id, dossier\.folder_key, dossier\.label\)/,
                 'Tab Hồ sơ chờ giao mở Check nhập theo bộ');
    assert.doesNotMatch(workflowSource, /openEntryQc\(item\.case_id/, 'Bảng hộp không còn nút Check nhập theo hộp');
    assert.doesNotMatch(source, /Duyệt kèm lý do|\/resolve|entry-qc\/round1|\/cases\//, 'Bỏ duyệt kèm lý do và API theo hộp (D4)');

    // (a) kiểm xong, chưa chốt -> có 'Chốt kết quả'
    let refreshCount = 0;
    sandbox.refreshProjectWorkflow = () => { refreshCount++; };
    routes = {
        [GET_0008]: () => summary(),
        [`POST ${API}/finalize`]: () => ({ status: 'ok', data: {} }),
    };
    let { overlay, txt } = await open('Hộp 3 / Hồ sơ 0008');
    assert.equal(requests[requests.length - 1].url, GET_0008.slice(4));
    assert.match(txt, /Check nhập liệu: Hộp 3 \/ Hồ sơ 0008/);
    assert.match(txt, /Đã kiểm:\s+2\/2 PDF văn bản \(kiểm xong\)/);
    assert.match(txt, /Chưa có phiếu nào được kiểm/);
    const btnChot = buttonOf(overlay, 'Chốt kết quả');
    assert.ok(btnChot, 'Có nút Chốt kết quả');

    // confirm = false -> không gọi API
    confirmResult = false;
    requests.length = 0;
    await btnChot.listeners.click();
    assert.equal(requests.length, 0, 'No API call if confirm false');
    assert.deepEqual(toasts, [], 'TB1: không chốt thì không báo thành công');

    // confirm = true -> POST đúng bộ
    confirmResult = true;
    await btnChot.listeners.click();
    assert.equal(requests[0].method, 'POST');
    assert.equal(requests[0].url, `${API}/finalize`);
    assert.deepEqual(requests[0].body, { case_id: 2, folder_key: '2020/003/0008' });
    assert.equal(refreshCount, 1);
    assert.deepEqual(toasts, ['Đã chốt kết quả Check nhập liệu Hộp 3 / Hồ sơ 0008.'], 'TB1: chốt xong báo thành công');

    // 409 -> hiện lời máy chủ, không báo thành công, không tải lại
    routes[`POST ${API}/finalize`] = () => ({ _status: 409, _body: { status: 'error', detail: { code: 'self_review', message: 'Lỗi trùng người nhập' } } });
    ({ overlay } = await open('Hộp 3 / Hồ sơ 0008'));
    refreshCount = 0;
    await buttonOf(overlay, 'Chốt kết quả').listeners.click();
    assert.match(text(overlay), /Lỗi trùng người nhập/);
    assert.equal(refreshCount, 0);
    assert.equal(toasts.length, 1, 'TB1: lỗi 409 không báo thành công');

    // (b) chưa kiểm xong -> không có nút, hiện lý do
    routes = { [GET_0008]: () => summary({ documents_approved: 1, review_done: false, can_finalize: false,
        blocked_code: 'entry_qc_not_done', blocked_reason: 'Bộ hồ sơ chưa kiểm xong: đã kiểm 1/2 PDF văn bản.' }) };
    ({ overlay, txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.doesNotMatch(txt, /Chốt kết quả/);
    assert.match(txt, /Đã kiểm:\s+1\/2 PDF văn bản/);
    assert.doesNotMatch(txt, /kiểm xong\)/);
    assert.match(txt, /chưa kiểm xong: đã kiểm 1\/2/);

    // (c) đã chốt không đạt -> kết quả, chờ người nhập xác nhận; không có nút duyệt nào
    process.env.TZ = 'Asia/Ho_Chi_Minh';
    routes = { [GET_0008]: () => summary({ can_finalize: false, blocked_code: 'already_finalized', blocked_reason: 'x',
        state: 'failed', result: { round: 1, state: 'failed', passed: false, rate_percent: 10, threshold_percent: 5,
            created_at: '2026-10-07T07:29:58', created_by_name: 'Kiểm tra A', acknowledged_at: null } }) };
    ({ overlay, txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Kết quả: 10% \/ ngưỡng 5% - Không đạt, chờ người nhập xác nhận đã xem/);
    assert.match(txt, /Chốt bởi Kiểm tra A lúc 2026-10-07 14:29/);
    assert.doesNotMatch(txt, /Chốt kết quả|Duyệt kèm lý do|Người nhập xác nhận:/);
    assert.equal(find(overlay, n => n.tagName === 'BUTTON' && n.textContent !== '').map(n => n.textContent).join('|'), 'Đóng');

    // (d) không đạt, người nhập đã xác nhận (XH6) -> hiện người, giờ xác nhận
    routes = { [GET_0008]: () => summary({ can_finalize: false, state: 'acknowledged', result: { round: 1,
        state: 'acknowledged', passed: false, rate_percent: 10, threshold_percent: 5, created_at: null,
        acknowledged_at: '2026-10-08T01:00:00+00:00', acknowledged_by_name: 'Nhập A' } }) };
    ({ txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Không đạt, người nhập đã xác nhận/);
    assert.match(txt, /Người nhập xác nhận: Nhập A lúc 2026-10-08 08:00/);

    // (e) đạt
    routes = { [GET_0008]: () => summary({ can_finalize: false, state: 'passed',
        result: { round: 1, state: 'passed', passed: true, rate_percent: 1, threshold_percent: 5 } }) };
    ({ txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Kết quả: 1% \/ ngưỡng 5% - Đạt/);
    assert.doesNotMatch(txt, /Chốt kết quả/);

    // (e2) XC1: đạt, bộ còn file chờ người nhập xác nhận cả bộ
    routes = { [GET_0008]: () => summary({ can_finalize: false, state: 'passed_unconfirmed',
        result: { round: 1, state: 'passed_unconfirmed', passed: true, rate_percent: 1, threshold_percent: 5 } }) };
    ({ txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Kết quả: 1% \/ ngưỡng 5% - Đạt, chờ người nhập xác nhận cả bộ/);

    // (f) rate 5, ngưỡng 5 -> dự kiến không đạt; số liệu theo phiếu
    routes = { [GET_0008]: () => summary({ live: { reports_total: 10, reports_assessed: 10, error_reports: 2,
        total_fields: 100, error_fields: 5, rate_percent: 5, threshold_percent: 5, would_pass: false } }) };
    ({ txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Dự kiến: Không đạt/);
    assert.match(txt, /Phiếu đã kiểm 10\/10; Phiếu lỗi 2/, 'Số liệu hiện tại đếm theo phiếu, tử và mẫu cùng đơn vị');

    // (g) lỗi tải (403) -> hộp báo lỗi, không có nút chốt
    routes = { [GET_0008]: () => ({ _status: 403, _body: { detail: { code: 'forbidden', message: 'Chỉ người kiểm tra đang giữ bộ' } } }) };
    ({ overlay, txt } = await open('Hộp 3 / Hồ sơ 0008'));
    assert.match(txt, /Chỉ người kiểm tra đang giữ bộ/);
    assert.ok(!buttonOf(overlay, 'Chốt kết quả'));

    // (h) XH6b: bộ đã chốt, Admin có nút "Mở lại bộ" (bắt buộc lý do).
    const { withTimeout } = require('./js_helpers');
    const finalized = () => summary({ can_finalize: false, state: 'passed', can_reopen: true,
        result: { round: 1, state: 'passed', passed: true, rate_percent: 1, threshold_percent: 5 } });
    routes = { [GET_0008]: finalized };
    ({ overlay } = await withTimeout(open('Hộp 3 / Hồ sơ 0008'), 'Mở bộ đã chốt'));
    const reopenBtn = buttonOf(overlay, 'Mở lại bộ');
    assert.ok(reopenBtn, 'Có nút Mở lại bộ khi can_reopen');
    toasts = [];
    alertMessages = [];
    requests.length = 0;
    promptResult = null;
    await withTimeout(reopenBtn.listeners.click(), 'Hủy nhập lý do');
    promptResult = '   ';
    await withTimeout(reopenBtn.listeners.click(), 'Lý do rỗng');
    assert.equal(requests.length, 0, 'Hủy hoặc lý do rỗng: không gọi API');
    assert.deepEqual(alertMessages, ['Cần nhập lý do mở lại bộ.']);
    routes[`POST ${API}/reopen`] = () => ({ _status: 423, _body: { status: 'error',
        detail: { code: 'project_handed_over', message: 'Dự án đã bàn giao' } } });
    promptResult = '  Sai số hồ sơ ';
    refreshCount = 0;
    await withTimeout(reopenBtn.listeners.click(), 'Mở lại lỗi');
    assert.deepEqual(requests[0], { url: `${API}/reopen`, method: 'POST',
        body: { case_id: 2, folder_key: '2020/003/0008', reason: 'Sai số hồ sơ' } });
    assert.match(text(overlay), /Dự án đã bàn giao/);
    assert.equal(reopenBtn.disabled, false);
    assert.deepEqual(toasts, [], 'Lỗi: không báo thành công');
    assert.equal(refreshCount, 0);
    routes[`POST ${API}/reopen`] = () => ({ status: 'ok', data: { state: 'not_finalized' } });
    await withTimeout(reopenBtn.listeners.click(), 'Mở lại');
    assert.deepEqual(toasts, ['Đã mở lại Hộp 3 / Hồ sơ 0008; bộ cần chốt lại.']);
    assert.equal(refreshCount, 1);
    assert.equal(requests.filter(r => r.method === 'GET').length, 1, 'Mở lại xong thì tải lại hộp thoại');
    routes = { [GET_0008]: () => summary({ can_finalize: false, state: 'passed', can_reopen: false,
        result: { round: 1, state: 'passed', passed: true, rate_percent: 1, threshold_percent: 5 } }) };
    ({ overlay } = await withTimeout(open('Hộp 3 / Hồ sơ 0008'), 'Không phải Admin'));
    assert.ok(!buttonOf(overlay, 'Mở lại bộ'), 'can_reopen=false: không có nút');

    // Giờ: chuỗi đã có múi giờ giữ nguyên nghĩa; không có formatVietnamDateTime vẫn ra giờ Việt Nam (index.html).
    assert.equal(sandbox._entryQcTime('2026-10-07T07:29:58+00:00'), '2026-10-07 14:29');
    assert.equal(sandbox._entryQcTime(null), '—');
    const bare = { Intl, Date };
    vm.runInNewContext(source, bare);
    assert.equal(typeof bare.formatVietnamDateTime, 'undefined');
    assert.equal(bare._entryQcTime('2026-10-07T17:30:00'), '2026-10-08 00:30');
    assert.equal(bare._entryQcTime('2026-10-07T17:30:00+00:00'), '2026-10-08 00:30');

    console.log("All tests passed");
}
runTest().catch(error => { console.error(error); process.exitCode = 1; });
