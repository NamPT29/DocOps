// C3b: tab "Việc của tôi" (frontend/js/my_work.js) trên index.html.
// Chạy bằng node thuần, không cần thư viện ngoài (gate chạy ở máy sạch).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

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
    };
    nodes.myWorkTabItem.classList.add('d-none');
    // Mặc định: người chỉ làm quy trình -> auth.js đã ẩn thanh tab và các tab nhập/kiểm tra.
    for (const id of ['employeeTabs', 'inputTabItem', 'dataTabItem', 'reviewTabItem']) nodes[id].classList.add('d-none');
    const panes = [nodes['my-work-pane'], nodes['form-pane']];
    const links = [nodes['my-work-tab'], nodes['form-tab']];
    const requests = [];
    const routes = {};
    const calls = { alert: [], openEntryQc: [] };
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
        openEntryQc: (caseId, name) => calls.openEntryQc.push([caseId, name, context.projectWorkflowProjectId]),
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

const PROJECTS = [{ project_id: 7, name: 'Dự án A', stages: ['arrangement'], is_reviewer: true },
                  { project_id: 9, name: 'Dự án B', stages: ['arrangement'], is_reviewer: false }];
// Hộp 3, 4 là việc Scan/Check scan còn sót trong dữ liệu cũ: lát T2 đã bỏ nút Nộp S, Xem so khớp, Duyệt.
const ITEMS = [
    { case_id: 1, case_key: '0001', display_name: 'Hộp 1', stage_key: 'arrangement', status: 'pending' },
    { case_id: 2, case_key: '0002', display_name: 'Hộp 2', stage_key: 'arrangement', status: 'in_progress' },
    { case_id: 3, case_key: '0003', display_name: 'Hộp 3', stage_key: 'scan', status: 'in_progress' },
    { case_id: 4, case_key: '0004', display_name: 'Hộp 4', stage_key: 'scan_qc', status: 'in_progress' },
    { case_id: 8, case_key: '0008', display_name: 'Hộp 8', stage_key: 'entry_qc', status: 'in_progress',
      gate_code: 'entry_qc_not_finalized' },
];
const EXPECTED_BUTTONS = [
    ['Bắt đầu'],
    ['Hoàn tất'],
    [],
    [],
    ['Check nhập'],
];
const TRANSITION = (caseId, stage) => `POST /api/projects/7/workflow/cases/${caseId}/stages/${stage}/transition`;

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
        assert.equal(page.requests.at(-1).url, '/api/projects/7/workflow/my-work');

        // b) nút theo bước/trạng thái; f) dòng entry_qc có nhãn cổng và nút Check nhập (C3c).
        const table = rows(page.nodes.tbody);
        assert.deepEqual(table.map(row => row.buttons.map(node => node.textContent)), EXPECTED_BUTTONS);
        assert.deepEqual(table[0].cells.slice(0, 3), ['Hộp 1', 'Chỉnh lý', 'Chờ']);
        assert.deepEqual(table[4].cells.slice(0, 3), ['Hộp 8', 'Check nhập', 'Chưa chốt Check nhập']);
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
    // d) Hoàn tất: lỗi 409 -> báo đúng message; thành công -> tải lại; Bắt đầu gửi đúng hành động.
    {
        const page = await loaded();
        const complete = button(rows(page.nodes.tbody)[1], 'Hoàn tất');
        page.routes[TRANSITION(2, 'arrangement')] = () => ({
            status: 409,
            json: { detail: { code: 'catalog_required', message: 'Hộp chưa có mục lục chỉnh lý.' } },
        });
        await complete.listeners.click();
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(page.calls.alert, ['Hộp chưa có mục lục chỉnh lý.']);
        assert.deepEqual(page.requests.at(-1).body, { action: 'complete' });

        page.routes[TRANSITION(2, 'arrangement')] = () => ({ status: 200, json: { status: 'ok' } });
        await complete.listeners.click();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(page.requests.at(-1).url, '/api/projects/7/workflow/my-work', 'Tải lại bảng sau khi hoàn tất');
        assert.equal(page.calls.alert.length, 1);

        await button(rows(page.nodes.tbody)[0], 'Bắt đầu').listeners.click();
        await new Promise(resolve => setImmediate(resolve));
        assert.ok(page.requests.some(r => `${r.method} ${r.url}` === TRANSITION(1, 'arrangement') && r.body.action === 'start'));
    }
    // e) Check nhập: gán dự án đang chọn trước khi mở hộp thoại dùng chung.
    {
        const page = await loaded();
        page.run('projectWorkflowProjectId = null');
        button(rows(page.nodes.tbody)[4], 'Check nhập').listeners.click();
        assert.deepEqual(page.calls.openEntryQc.map(([id, name, pid]) => [id, name, Number(pid)]), [[8, 'Hộp 8', 7]]);
        // project_entry_qc.js gọi refreshProjectWorkflow() sau khi chốt: phải tải lại bảng.
        const before = page.requests.length;
        await page.run('refreshProjectWorkflow()');
        assert.deepEqual(page.requests.slice(before).map(r => r.url), ['/api/projects/7/workflow/my-work']);
    }
    // Lỗi tải việc -> dòng báo lỗi hiển thị bằng textContent.
    {
        const page = await loaded();
        page.routes['GET /api/projects/7/workflow/my-work'] = () => ({ status: 500, json: {} });
        await page.run('fetchMyWork()');
        assert.match(rows(page.nodes.tbody)[0].cells[0], /^Lỗi: /);
    }
    console.log('My work self-check: OK');
}

runTests().catch(error => { console.error(error); process.exitCode = 1; });
