// U4: ô "Dự án đang nhập" chỉ liệt kê dự án còn nhập được (bỏ dự án đã khóa bàn giao) và mặc định mở
// dự án còn PDF chưa nhập. Trước đây nhân viên mở trang là vào ngay dự án đã bàn giao, không còn việc.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

function makePage(projects, stored, { canInput = true, cardHidden = true } = {}) {
    const cardClasses = new Set(cardHidden ? ['d-none'] : []);
    const select = {
        value: '', children: [],
        replaceChildren() { this.children = []; },
        appendChild(item) { this.children.push(item); return item; },
    };
    const summary = { className: '', textContent: '' };
    const store = stored ? { activeEmployeeProject_2: String(stored) } : {};
    const page = {
        console, Number, String, Array, Promise,
        currentUser: { id: 2, username: 'nva' },
        currentUserCanInput: () => canInput,
        document: {
            getElementById: id => ({
                employeeProjectCard: { classList: { add: c => cardClasses.add(c), remove: c => cardClasses.delete(c) } },
                employeeProjectSelect: select,
                employeeProjectSummary: summary,
            })[id] || null,
            createElement: () => ({ value: '', textContent: '' }),
        },
        localStorage: { getItem: key => store[key] ?? null, setItem: (key, value) => { store[key] = value; } },
        apiCall: async () => ({ data: projects }),
    };
    page.window = page;
    vm.createContext(page);
    vm.runInContext(fs.readFileSync('frontend/js/project_workspace.js', 'utf8'), page);
    page.loaded = [];
    page.cleared = [];
    vm.runInContext('loadEmployeeProjectWorkspace = async id => { loaded.push(Number(id)); return true; };'
        + 'clearEmployeeProjectQueue = message => { cleared.push(message); };', page);
    return { page, select, summary, cardClasses };
}

const project = (id, name, extra = {}) => ({
    id, name, template_name: 'Mau.xlsx', status: 'in_progress', input_user_ids: [2], handover_locked_at: null,
    metrics: { entered_reports: 0, required_reports: 2 }, ...extra,
});
const locked = project(1, 'DEMO – Đã bàn giao', { handover_locked_at: '2026-12-05T08:00:00Z', metrics: { entered_reports: 2, required_reports: 2 } });
const done = project(3, 'Đã nhập xong', { metrics: { entered_reports: 4, required_reports: 4 } });
const core = project(4, 'DEMO – Phần lõi');
const other = project(5, 'Dự án người khác', { input_user_ids: [9] });

(async () => {
    // 1. Dự án đã khóa bàn giao không còn trong danh sách; mặc định là dự án còn PDF chưa nhập, kể cả khi
    //    lần trước mở dự án đã bàn giao.
    let view = makePage([locked, done, core, other], 1);
    assert.equal(await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'mở trang'), true);
    assert.deepEqual(view.select.children.map(option => option.textContent), ['Đã nhập xong — Mau.xlsx', 'DEMO – Phần lõi — Mau.xlsx']);
    assert.equal(view.select.value, '4');
    assert.deepEqual(view.page.loaded, [4]);
    assert(!view.cardClasses.has('d-none'));

    // 2. Lần trước mở một dự án còn trong danh sách: giữ dự án đó.
    view = makePage([locked, done, core], 3);
    await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'mở lại dự án cũ');
    assert.deepEqual(view.page.loaded, [3]);

    // 3. Không dự án nào còn PDF chưa nhập: lấy dự án đầu danh sách.
    view = makePage([done, locked]);
    await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'không còn PDF chưa nhập');
    assert.deepEqual(view.page.loaded, [3]);

    // 4. Chỉ còn dự án đã bàn giao: nói rõ, không mở dự án nào, không rơi về hàng đợi cũ.
    view = makePage([locked]);
    assert.equal(await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'chỉ còn dự án đã bàn giao'), true);
    assert.deepEqual(view.page.loaded, []);
    assert.deepEqual(view.select.children.map(option => option.textContent), ['Không còn dự án cần nhập: các dự án của bạn đã bàn giao.']);
    assert.deepEqual(view.page.cleared, ['Không còn dự án cần nhập: các dự án của bạn đã bàn giao.']);
    assert.equal(view.summary.textContent, 'Không còn dự án cần nhập: các dự án của bạn đã bàn giao.');
    assert(!view.cardClasses.has('d-none'));

    // 5. Không là người nhập của dự án nào: như cũ (ẩn ô, trả false để trang dùng hàng đợi cũ).
    view = makePage([other]);
    assert.equal(await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'không có dự án'), false);
    assert(view.cardClasses.has('d-none'));

    // 6. Người chỉ có quyền kiểm (màn kiểm check_id): ẩn ô đang hiện, không gọi máy chủ, không để chữ "Đang tải…".
    view = makePage([core], null, { canInput: false, cardHidden: false });
    let called = false;
    view.page.apiCall = async () => { called = true; return { data: [core] }; };
    assert.equal(await withTimeout(view.page.initializeEmployeeProjectWorkspace(), 'chỉ kiểm tra'), false);
    assert(view.cardClasses.has('d-none'), 'ô dự án phải ẩn với người không nhập liệu');
    assert.equal(called, false);
    console.log('Employee project choice self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
