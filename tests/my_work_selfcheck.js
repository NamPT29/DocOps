// C3b: tab "Việc của tôi" (frontend/js/my_work.js) trên index.html.
// Chạy bằng node thuần, không cần thư viện ngoài (gate chạy ở máy sạch).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const source = fs.readFileSync('frontend/js/my_work.js', 'utf8');
const html = fs.readFileSync('frontend/index.html', 'utf8');

// --- kiểm tĩnh index.html: không dán trùng trang, không nạp script của trang Admin ---
assert.equal((html.match(/<\/html>/g) || []).length, 1, 'index.html chỉ có một </html>');
assert.match(html.trimEnd(), /<\/html>$/, 'Không có nội dung sau </html>');
const scripts = Array.from(html.matchAll(/<script src="([^"]+)"/g), match => match[1].split('?')[0]);
assert.equal(new Set(scripts).size, scripts.length, `Script bị nạp hai lần: ${scripts}`);
for (const adminOnly of ['admin-page.js', 'js/project_management.js', 'js/project_workflow.js']) {
    assert.ok(!scripts.includes(adminOnly), `index.html không được nạp ${adminOnly}`);
}
const authIndex = scripts.indexOf('auth.js');
const entryQcIndex = scripts.indexOf('js/project_entry_qc.js');
const myWorkIndex = scripts.indexOf('js/my_work.js');
assert.ok(authIndex >= 0 && entryQcIndex > authIndex && myWorkIndex > entryQcIndex,
          'Thứ tự: auth.js, project_entry_qc.js, my_work.js');
// Lát T2: bỏ Nộp S và Check scan; trang nhân viên không còn script hay hộp thoại của chúng.
assert.ok(!scripts.includes('js/project_scan_submit.js'), 'index.html không còn nạp project_scan_submit.js');
assert.doesNotMatch(html, /id="scanSubmitModal"/, 'index.html không còn hộp thoại Nộp S');
assert.doesNotMatch(source, /openScanSubmit|openScanMatch/, 'my_work.js không còn gọi hộp thoại Nộp S/Check scan');
// Lát T4: bỏ bước Chỉnh lý; tab này không còn tự chuyển bước (chỉ mở hộp thoại Check nhập).
assert.doesNotMatch(source, /\/stages\/|transitionStage/, 'my_work.js không còn gọi API chuyển bước');
for (const id of ['myWorkTabItem', 'myWorkProjectSelect', 'myWorkTable', 'btnRefreshMyWork']) {
    assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `Có đúng một #${id}`);
}
assert.match(html, /<li[^>]*class="[^"]*\bd-none\b[^"]*"[^>]*id="myWorkTabItem"|<li[^>]*id="myWorkTabItem"[^>]*class="[^"]*\bd-none\b/, 'Tab ẩn sẵn');
assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|document\.write/, 'Hiển thị bằng textContent');
const authSource = fs.readFileSync('frontend/auth.js', 'utf8');
const capabilityUi = authSource.slice(authSource.indexOf('function configureCapabilityUI'), authSource.indexOf('async function refreshCurrentUserProfile'));
assert.match(capabilityUi, /typeof applyMyWorkVisibility === 'function'\) applyMyWorkVisibility\(\)/,
             'configureCapabilityUI phải gọi applyMyWorkVisibility (nó ẩn cả thanh tab với người chỉ làm quy trình)');

// --- DOM giả tối thiểu ---
function element(tag) {
    const classes = new Set();
    return {
        tagName: String(tag).toUpperCase(),
        className: '',
        textContent: '',
        children: [],
        listeners: {},
        value: '',
        classList: {
            add: (...names) => names.forEach(name => classes.add(name)),
            remove: (...names) => names.forEach(name => classes.delete(name)),
            contains: name => classes.has(name),
            toggle: (name, force) => {
                const on = force === undefined ? !classes.has(name) : Boolean(force);
                if (on) classes.add(name); else classes.delete(name);
                return on;
            },
        },
        appendChild(child) { this.children.push(child); return child; },
        replaceChildren(...nodes) { this.children = nodes; },
        addEventListener(type, handler) { this.listeners[type] = handler; },
    };
}

function select() {
    const node = element('select');
    Object.defineProperty(node, 'value', {
        get() { return node.children.length ? node.children[0].value : ''; },
    });
    return node;
}

function setup() {
    const nodes = {
        myWorkTabItem: element('li'),
        myWorkProjectSelect: select(),
        btnRefreshMyWork: element('button'),
        tbody: element('tbody'),
        employeeTabs: element('ul'),
        noAssignmentNotice: element('div'),
        inputTabItem: element('li'),
        dataTabItem: element('li'),
        reviewTabItem: element('li'),
        'my-work-pane': element('div'),
        'my-work-tab': element('button'),
        'form-pane': element('div'),
        'form-tab': element('button'),
        reviewRequestPanel: element('div'),
        reviewRequestStatus: element('span'),
        requestReviewDossierButton: element('button'),
    };
    nodes.reviewRequestPanel.classList.add('d-none');
    nodes.myWorkTabItem.classList.add('d-none');
    // Mặc định: người chỉ làm quy trình -> auth.js đã ẩn thanh tab và các tab nhập/kiểm tra.
    for (const id of ['employeeTabs', 'inputTabItem', 'dataTabItem', 'reviewTabItem']) nodes[id].classList.add('d-none');
    const panes = [nodes['my-work-pane'], nodes['form-pane']];
    const links = [nodes['my-work-tab'], nodes['form-tab']];
    const requests = [];
    const routes = {};
    const calls = { alert: [], openEntryQc: [], toast: [] };
    const answers = { confirm: true, prompt: null };
    const context = {
        console,
        document: {
            getElementById: id => nodes[id] || null,
            querySelector: selector => (selector === '#myWorkTable tbody' ? nodes.tbody : null),
            querySelectorAll: selector => ({
                '#appTabsContent > .tab-pane': panes,
                '#employeeTabs .nav-link': links,
            }[selector] || []),
            createElement: tag => element(tag),
            addEventListener: () => {},
        },
        localStorage: { getItem: () => null },
        showSuccessToast: message => calls.toast.push(message),
        authFetch: async (url, options = {}) => {
            const method = options.method || 'GET';
            const body = options.body ? JSON.parse(options.body) : undefined;
            requests.push({ method, url, body });
            const handler = routes[`${method} ${url}`];
            const reply = handler ? handler(body) : { status: 200, json: { status: 'ok', data: [] } };
            return {
                ok: reply.status >= 200 && reply.status < 300,
                status: reply.status,
                json: async () => reply.json,
            };
        },
        alert: message => calls.alert.push(message),
        confirm: () => answers.confirm,
        prompt: () => answers.prompt,
        openEntryQc: (caseId, folderKey, name) => calls.openEntryQc.push([caseId, folderKey, name, context.projectWorkflowProjectId]),
    };
    vm.createContext(context);
    vm.runInContext(source, context);
    const run = code => vm.runInContext(code, context);
    return { nodes, requests, routes, calls, answers, context, run };
}

function rows(tbody) {
    return tbody.children.map(tr => ({
        cells: tr.children.map(td => td.textContent),
        buttons: tr.children[3] ? tr.children[3].children : [],
    }));
}

function button(row, text) {
    const found = row.buttons.find(node => node.textContent === text);
    assert.ok(found, `Thiếu nút "${text}" (có: ${row.buttons.map(node => node.textContent)})`);
    return found;
}

const PROJECTS = [{ project_id: 7, name: 'Dự án A', stages: ['normalization'], is_reviewer: true },
                  { project_id: 9, name: 'Dự án B', stages: [], is_reviewer: true }];
// Lát T1: quy trình còn 4 bước; tab này chỉ có nút Check nhập, bước khác (vd. Chuẩn hóa) chỉ hiện tên.
const ITEMS = [
    { case_id: 1, case_key: '0001', display_name: 'Hộp 1', stage_key: 'normalization', status: 'pending' },
    // XH5: việc Check nhập là bộ hồ sơ người kiểm đang giữ (kèm tiến độ duyệt PDF).
    { case_id: 8, case_key: '2020/008', folder_key: '2020/008/0003', display_name: '2020 / Hộp 8 / Hồ sơ 0003',
      stage_key: 'entry_qc', gate_code: 'entry_qc_ready', documents_approved: 2, documents_total: 2 },
    { case_id: 8, case_key: '2020/008', folder_key: '2020/008/0004', display_name: '2020 / Hộp 8 / Hồ sơ 0004',
      stage_key: 'entry_qc', gate_code: 'entry_qc_waiting_review', documents_approved: 1, documents_total: 3 },
];
const EXPECTED_BUTTONS = [
    [],
    ['Check nhập'],
    ['Check nhập'],
];

async function loaded() {
    const page = setup();
    page.routes['GET /api/workflow/my-projects'] = () => ({ status: 200, json: { status: 'ok', data: PROJECTS } });
    page.routes['GET /api/projects/7/workflow/my-work'] = () => ({ status: 200, json: { status: 'ok', data: ITEMS } });
    await page.run('fetchMyProjects()');
    return page;
}

async function runTests() {
    // a) Không có dự án -> tab vẫn ẩn, không tải việc.
    {
        const page = setup();
        page.routes['GET /api/workflow/my-projects'] = () => ({ status: 200, json: { status: 'ok', data: [] } });
        await page.run('fetchMyProjects()');
        assert.ok(page.nodes.myWorkTabItem.classList.contains('d-none'));
        assert.deepEqual(page.requests.map(r => r.url), ['/api/workflow/my-projects']);
    }
    // a) Có dự án -> tab hiện, đủ dự án trong ô chọn, tải việc của dự án đầu tiên.
    {
        const page = await loaded();
        assert.ok(!page.nodes.myWorkTabItem.classList.contains('d-none'));
        assert.deepEqual(page.nodes.myWorkProjectSelect.children.map(o => [Number(o.value), o.textContent]),
                         [[7, 'Dự án A'], [9, 'Dự án B']]);
        assert.deepEqual(page.requests.slice(1).map(r => r.url),
                         ['/api/projects/7/dossiers/request-review', '/api/projects/7/workflow/my-work'],
                         'XH7: tải cả trạng thái xin bộ để kiểm');

        // b) nút theo bước/trạng thái; f) dòng entry_qc có nhãn cổng và nút Check nhập (C3c).
        const table = rows(page.nodes.tbody);
        assert.deepEqual(table.map(row => row.buttons.map(node => node.textContent)), EXPECTED_BUTTONS);
        assert.deepEqual(table[0].cells.slice(0, 3), ['Hộp 1', 'Chuẩn hóa', 'Chờ']);
        assert.deepEqual(table[1].cells.slice(0, 3),
                         ['2020 / Hộp 8 / Hồ sơ 0003', 'Check nhập', 'Duyệt xong, chờ chốt Check nhập (đã duyệt 2/2 PDF)']);
        assert.deepEqual(table[2].cells.slice(0, 3),
                         ['2020 / Hộp 8 / Hồ sơ 0004', 'Check nhập', 'Chưa duyệt xong PDF (đã duyệt 1/3 PDF)']);
        assert.doesNotMatch(source, /chờ Admin duyệt/, 'Bỏ Admin duyệt kèm lý do (D4)');
        assert.match(html, /<th>Bộ hồ sơ<\/th>/, 'Cột đầu là Bộ hồ sơ');
        assert.doesNotMatch(source, /arrangement|scan_qc|"Scan"/, 'my_work.js không còn nhãn 3 bước đã bỏ');
    }
    // Người chỉ làm quy trình: hiện lại thanh tab, ẩn thông báo "chưa phân công", mở luôn tab này;
    // auth.js ẩn lại thanh tab sau đó thì applyMyWorkVisibility hiện lại.
    {
        const page = await loaded();
        assert.ok(!page.nodes.employeeTabs.classList.contains('d-none'), 'Hiện thanh tab');
        assert.ok(page.nodes.noAssignmentNotice.classList.contains('d-none'), 'Ẩn thông báo chưa phân công');
        assert.ok(page.nodes['my-work-pane'].classList.contains('active') && page.nodes['my-work-pane'].classList.contains('show'));
        assert.ok(page.nodes['my-work-tab'].classList.contains('active'));
        page.nodes.employeeTabs.classList.add('d-none');
        page.run('applyMyWorkVisibility()');
        assert.ok(!page.nodes.employeeTabs.classList.contains('d-none'), 'Gọi lại sau configureCapabilityUI vẫn hiện');
    }
    // Người vừa nhập liệu vừa làm quy trình: không giành tab đang mở.
    {
        const page = setup();
        page.nodes.inputTabItem.classList.remove('d-none');
        page.nodes.employeeTabs.classList.remove('d-none');
        page.nodes['form-pane'].classList.add('show', 'active');
        page.routes['GET /api/workflow/my-projects'] = () => ({ status: 200, json: { status: 'ok', data: PROJECTS } });
        await page.run('fetchMyProjects()');
        assert.ok(!page.nodes.myWorkTabItem.classList.contains('d-none'));
        assert.ok(page.nodes['form-pane'].classList.contains('active'), 'Giữ tab Nhập hồ sơ');
        assert.ok(!page.nodes['my-work-pane'].classList.contains('active'));
    }
    // e) Check nhập: gán dự án đang chọn trước khi mở hộp thoại dùng chung.
    {
        const page = await loaded();
        page.run('projectWorkflowProjectId = null');
        button(rows(page.nodes.tbody)[2], 'Check nhập').listeners.click();
        assert.deepEqual(page.calls.openEntryQc.map(([id, folderKey, name, pid]) => [id, folderKey, name, Number(pid)]),
                         [[8, '2020/008/0004', '2020 / Hộp 8 / Hồ sơ 0004', 7]]);
        // project_entry_qc.js gọi refreshProjectWorkflow() sau khi chốt: phải tải lại bảng.
        const before = page.requests.length;
        await page.run('refreshProjectWorkflow()');
        assert.deepEqual(page.requests.slice(before).map(r => r.url),
                         ['/api/projects/7/dossiers/request-review', '/api/projects/7/workflow/my-work']);
    }
    // Lỗi tải việc -> dòng báo lỗi hiển thị bằng textContent.
    {
        const page = await loaded();
        page.routes['GET /api/projects/7/workflow/my-work'] = () => ({ status: 500, json: {} });
        await page.run('fetchMyWork()');
        assert.match(rows(page.nodes.tbody)[0].cells[0], /^Lỗi: /);
    }
    // XH7: nút "Xin hồ sơ để kiểm" theo trạng thái máy chủ; xin được thì tải lại bảng và báo đã nhận.
    assert.equal((html.match(/id="requestReviewDossierButton"/g) || []).length, 1);
    assert.match(html, /id="reviewRequestPanel" class="[^"]*\bd-none\b/, 'Khung xin bộ ẩn sẵn');
    assert.doesNotMatch(html, /id="requestReviewDossierButton"[^>]*onclick/i, 'CSP: không gắn sự kiện trong HTML');
    {
        const page = setup();
        const BLOCKED = { can_request: false, available_count: 3, pending: [{ folder_key: '2020/008/0003' }],
            blocked_reason: 'Chốt Check nhập liệu xong 1 bộ hồ sơ đang kiểm rồi mới xin bộ mới: Hộp 8 / Hồ sơ 0003.' };
        let status = { can_request: true, blocked_reason: null, available_count: 3, pending: [] };
        page.routes['GET /api/workflow/my-projects'] = () => ({ status: 200, json: { status: 'ok', data: PROJECTS } });
        page.routes['GET /api/projects/7/workflow/my-work'] = () => ({ status: 200, json: { status: 'ok', data: [] } });
        page.routes['GET /api/projects/7/dossiers/request-review'] = () => ({ status: 200, json: { status: 'ok', data: status } });
        await withTimeout(page.run('fetchMyProjects()'), 'Tải việc bị treo');
        await withTimeout(page.run('loadReviewRequestStatus(7)'), 'Tải trạng thái xin bộ bị treo');
        const { reviewRequestPanel: panel, reviewRequestStatus: text, requestReviewDossierButton: btn } = page.nodes;
        assert.ok(!panel.classList.contains('d-none'), 'Người kiểm thấy khung xin bộ');
        assert.equal(text.textContent, 'Còn 3 bộ hồ sơ đã nhập xong chờ kiểm.');
        assert.equal(btn.disabled, false);

        // Xin được: POST đúng dự án, tải lại bảng + trạng thái, báo đã nhận.
        page.routes['POST /api/projects/7/dossiers/request-review'] = () => ({ status: 200,
            json: { status: 'ok', label: '2020 / Hộp 8 / Hồ sơ 0005', pdf_count: 4 } });
        status = BLOCKED;
        let before = page.requests.length;
        await withTimeout(page.run('requestReviewDossier()'), 'Xin bộ bị treo');
        assert.deepEqual(page.requests.slice(before).map(r => `${r.method} ${r.url}`), [
            'POST /api/projects/7/dossiers/request-review',
            'GET /api/projects/7/dossiers/request-review',
            'GET /api/projects/7/workflow/my-work',
        ]);
        await withTimeout(page.run('loadReviewRequestStatus(7)'), 'Tải lại trạng thái bị treo');
        assert.deepEqual(page.calls.toast, ['Đã nhận 2020 / Hộp 8 / Hồ sơ 0005 để kiểm (4 PDF).']);
        assert.equal(btn.disabled, true, 'Đang giữ bộ chưa chốt: khóa nút');
        assert.equal(btn.title, BLOCKED.blocked_reason);
        assert.equal(text.textContent, BLOCKED.blocked_reason);

        // Máy chủ từ chối: không báo thành công, hiện lời từ chối, nút theo trạng thái máy chủ.
        page.routes['POST /api/projects/7/dossiers/request-review'] = () => ({ status: 409,
            json: { status: 'error', detail: 'Chưa có bộ hồ sơ nào nhập xong đang chờ người kiểm tra.' } });
        await withTimeout(page.run('requestReviewDossier()'), 'Xin bộ bị từ chối bị treo');
        assert.equal(page.calls.toast.length, 1, 'Bị từ chối: không báo thành công');
        assert.equal(text.textContent, 'Chưa có bộ hồ sơ nào nhập xong đang chờ người kiểm tra.');
        assert.equal(btn.disabled, true);

        // Không phải người kiểm của dự án (403): ẩn khung.
        page.routes['GET /api/projects/7/dossiers/request-review'] = () => ({ status: 403, json: { detail: 'x' } });
        await withTimeout(page.run('loadReviewRequestStatus(7)'), 'Tải trạng thái 403 bị treo');
        assert.ok(panel.classList.contains('d-none'));
    }
    console.log('My work self-check: OK');
}

runTests().catch(error => { console.error(error); process.exitCode = 1; });
