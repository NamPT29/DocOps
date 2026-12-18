// TG19: tab "Thống kê" (frontend/js/analytics_dashboard.js) — hàm tính, nạp dữ liệu, vẽ, sắp xếp, xuất CSV.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'frontend', 'js', 'analytics_dashboard.js'), 'utf8');
const html = fs.readFileSync(path.join(root, 'frontend', 'admin.html'), 'utf8');

// ----------------------------------------------------------------- trang admin nạp đúng file
assert.match(html, /src="js\/analytics_dashboard\.js\?v=1\.04"/);
assert.match(html, /href="css\/analytics\.css\?v=1\.01"/);
assert.match(html, /id="analytics-tab"[^>]*data-bs-target="#analytics-pane"[^>]*data-admin-action="fetch-analytics"/);
assert.ok(html.indexOf('js/analytics_dashboard.js') < html.indexOf('admin-page.js'), 'nạp trước admin-page.js');
for (const id of ['analyticsPreset', 'analyticsStart', 'analyticsEnd', 'analyticsProject', 'analyticsKpis',
    'analyticsDailyChart', 'analyticsDailyTable', 'analyticsStages', 'analyticsProjectRows', 'analyticsStaffHead',
    'analyticsStaffRows', 'analyticsMessage', 'analyticsMeta']) {
    assert.match(html, new RegExp(`id="${id}"`), `admin.html thiếu #${id}`);
}
assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|outerHTML/, 'chỉ dùng textContent (CSP, chống chèn mã)');

// ----------------------------------------------------------------- DOM giả
class FakeNode {
    constructor(tag, ns) {
        this.tagName = String(tag).toUpperCase();
        this.namespaceURI = ns || null;
        this.children = [];
        this.parent = null;
        this.attributes = {};
        this.dataset = {};
        this.style = {};
        this.listeners = {};
        this.hidden = false;
        this.value = '';
        this.className = '';
        this._text = '';
        const classes = new Set();
        this.classList = {
            toggle: (name, force) => { if (force ?? !classes.has(name)) classes.add(name); else classes.delete(name); },
            contains: name => classes.has(name),
        };
    }
    get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
    set textContent(value) { this.children = []; this._text = String(value); }
    setAttribute(name, value) { this.attributes[name] = String(value); }
    getAttribute(name) { return this.attributes[name]; }
    appendChild(child) { child.parent = this; this.children.push(child); return child; }
    replaceChildren(...nodes) { this.children = []; this._text = ''; nodes.forEach(node => this.appendChild(node)); }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(node => node !== this); }
    addEventListener(type, handler) { this.listeners[type] = handler; }
    click() { this.clicked = true; }
    closest(selector) {
        const attr = /\[data-([a-z-]+)\]/.exec(selector);
        const key = attr ? attr[1].replace(/-([a-z])/g, (_, c) => c.toUpperCase()) : null;
        for (let node = this; node; node = node.parent) if (key && node.dataset[key] !== undefined) return node;
        return null;
    }
    getBoundingClientRect() { return { left: 0, width: Number(this.attributes.width) || 720 }; }
    findAll(predicate, out = []) {
        if (predicate(this)) out.push(this);
        this.children.forEach(child => child.findAll(predicate, out));
        return out;
    }
}

const elements = {};
const ids = ['analytics-pane', 'analyticsPreset', 'analyticsStart', 'analyticsEnd', 'analyticsProject', 'analyticsKpis',
    'analyticsDailyChart', 'analyticsDailyTable', 'analyticsDailyTableToggle', 'analyticsStages', 'analyticsProjectRows',
    'analyticsStaffHead', 'analyticsStaffRows', 'analyticsMessage', 'analyticsMeta'];
ids.forEach(id => { elements[id] = new FakeNode('div'); elements[id].id = id; });
elements.analyticsDailyChart.clientWidth = 720;
const docListeners = {};
const body = new FakeNode('body');
const document = {
    createElement: tag => new FakeNode(tag),
    createElementNS: (ns, tag) => new FakeNode(tag, ns),
    getElementById: id => elements[id] || null,
    addEventListener: (type, handler) => { docListeners[type] = handler; },
    body,
};

const requests = [];
let respond = null;
const downloads = [];
const sandbox = {
    console, document, URLSearchParams, Promise, Math, Number, String, Date, Object, Array, Set,
    setTimeout: fn => fn(),
    window: {},
    authFetch: url => { requests.push(url); return respond(url); },
    formatApiErrorDetail: detail => `[${detail}]`,
    Blob: class { constructor(parts, options) { this.text = parts.join(''); this.type = options.type; } },
    URL: { createObjectURL: blob => { downloads.push(blob); return 'blob:x'; }, revokeObjectURL: () => {} },
};
vm.createContext(sandbox);
vm.runInContext(source, sandbox, { filename: 'frontend/js/analytics_dashboard.js' });
const api = sandbox.window.DocOpsAnalytics;
assert.equal(typeof sandbox.window.loadAnalyticsDashboard, 'function', 'admin-page.js gọi loadAnalyticsDashboard()');

const plain = value => JSON.parse(JSON.stringify(value));
const textOf = node => node.textContent;
const vi = (value, digits = 0) => Number(value).toLocaleString('vi-VN', { maximumFractionDigits: digits });

// ----------------------------------------------------------------- hàm thuần
const today = new Date(2026, 11, 2);
assert.deepEqual(plain(api.computeRange('7d', today)), { start: '2026-11-26', end: '2026-12-02' });
assert.deepEqual(plain(api.computeRange('30d', today)), { start: '2026-11-03', end: '2026-12-02' });
assert.deepEqual(plain(api.computeRange('90d', today)), { start: '2026-09-04', end: '2026-12-02' });
assert.deepEqual(plain(api.computeRange('this_month', today)), { start: '2026-12-01', end: '2026-12-02' });
assert.deepEqual(plain(api.computeRange('last_month', today)), { start: '2026-11-01', end: '2026-11-30' });
assert.deepEqual(plain(api.computeRange('last_month', new Date(2026, 0, 15))), { start: '2025-12-01', end: '2025-12-31' });
assert.deepEqual(plain(api.computeRange('last_month', new Date(2028, 2, 31))), { start: '2028-02-01', end: '2028-02-29' });

// Ngày "hôm nay" theo giờ Việt Nam: 17:30 UTC ngày 02/12 đã là 03/12 ở Việt Nam.
assert.equal(api.computeRange('7d', api.vietnamToday(new Date(Date.UTC(2026, 11, 2, 17, 30)))).end, '2026-12-03');
assert.equal(api.computeRange('7d', api.vietnamToday(new Date(Date.UTC(2026, 11, 2, 16, 59)))).end, '2026-12-02');

assert.deepEqual(plain(api.previousRange('2026-11-09', '2026-11-15')), { start: '2026-11-02', end: '2026-11-08' });
assert.deepEqual(plain(api.previousRange('2026-12-01', '2026-12-31')), { start: '2026-10-31', end: '2026-11-30' });
assert.equal(api.previousRange('', '2026-12-01'), null);

assert.deepEqual(plain(api.computeDelta(12, 10)), { direction: 'up', percent: 20 });
assert.deepEqual(plain(api.computeDelta(5, 10)), { direction: 'down', percent: -50 });
assert.deepEqual(plain(api.computeDelta(7, 7)), { direction: 'flat', percent: 0 });
assert.deepEqual(plain(api.computeDelta(3, 0)), { direction: 'up', percent: null });
assert.equal(api.computeDelta(0, 0), null);

const eta = api.forecastCompletion({ pdf_total: 100, entered_total: 40, entered_in_range: 30 }, 10, today);
assert.deepEqual(plain(eta), { status: 'eta', remaining: 60, perDay: 3, days: 20, date: '2026-12-22' });
assert.equal(api.forecastCompletion({ pdf_total: 7, entered_total: 7, entered_in_range: 0 }, 30, today).status, 'done');
assert.equal(api.forecastCompletion({ pdf_total: 7, entered_total: 2, entered_in_range: 0 }, 30, today).status, 'stalled');
assert.equal(api.forecastCompletion({ pdf_total: 0, entered_total: 0, entered_in_range: 0 }, 30, today).status, 'empty');

assert.deepEqual(plain(api.niceAxis(0)), { max: 4, step: 1, ticks: [0, 1, 2, 3, 4] });
assert.deepEqual(plain(api.niceAxis(7)), { max: 8, step: 2, ticks: [0, 2, 4, 6, 8] });
assert.deepEqual(plain(api.niceAxis(103)).ticks, [0, 50, 100, 150]);
assert.deepEqual(plain(api.niceAxis(3)).ticks, [0, 1, 2, 3]);

assert.equal(api.errorStatus(2, 5).key, 'ok');
assert.equal(api.errorStatus(5, 5).key, 'bad', 'bằng ngưỡng là không đạt, như cổng Check nhập liệu');
assert.equal(api.errorStatus(4.99, 5).key, 'ok');
assert.equal(api.errorStatus(5.01, 5).key, 'bad');
assert.equal(api.errorStatus(null, 5).key, 'none');

const staffRows = [
    { name: 'Bình', username: 'b', entered: 5, reviewed: 1, error_rate_percent: null, account_type: 'staff' },
    { name: 'An', username: 'a', entered: 9, reviewed: 0, error_rate_percent: 4.5, account_type: 'ctv' },
    { name: 'Chi', username: 'c', entered: 5, reviewed: 7, error_rate_percent: 1, account_type: 'staff' },
];
assert.deepEqual(plain(api.sortStaff(staffRows, 'entered', 'desc').map(r => r.name)), ['An', 'Bình', 'Chi']);
assert.deepEqual(plain(api.sortStaff(staffRows, 'entered', 'asc').map(r => r.name)), ['Bình', 'Chi', 'An']);
assert.deepEqual(plain(api.sortStaff(staffRows, 'reviewed', 'desc').map(r => r.name)), ['Chi', 'Bình', 'An']);
assert.deepEqual(plain(api.sortStaff(staffRows, 'error_rate_percent', 'desc').map(r => r.name)), ['An', 'Chi', 'Bình']);
assert.deepEqual(plain(api.sortStaff(staffRows, 'error_rate_percent', 'asc').map(r => r.name)), ['Chi', 'An', 'Bình'],
    'chưa có dữ liệu lỗi luôn đứng cuối');
assert.deepEqual(plain(api.sortStaff(staffRows, 'name', 'asc').map(r => r.name)), ['An', 'Bình', 'Chi']);
assert.deepEqual(staffRows.map(r => r.name), ['Bình', 'An', 'Chi'], 'không đổi mảng gốc');

assert.equal(api.csvCell('a,b'), '"a,b"');
assert.equal(api.csvCell('Nói "có"'), '"Nói ""có"""');
assert.equal(api.csvCell(null), '');
const csv = api.buildStaffCsv([{ name: 'Lê, Văn "A"', username: 'la', account_type: 'ctv', entered: 3, error_rate_percent: null,
    open_dossiers: 4, overdue_dossiers: 2 }],
    { start: '2026-11-01', end: '2026-11-30' });
assert.ok(csv.startsWith('﻿'), 'BOM để Excel đọc đúng tiếng Việt');
const csvLines = csv.slice(1).trim().split('\r\n');
assert.equal(csvLines.length, 3);
assert.match(csvLines[1], /^Nhân viên,Tài khoản,Loại,Bản nhập,/);
assert.ok(csvLines[2].startsWith('"Lê, Văn ""A""",la,Cộng tác viên,3,'));
// XH9: hai cột cuối theo bộ hồ sơ.
assert.match(csvLines[1], /,Bộ đang giữ,Bộ quá hạn$/);
assert.ok(csvLines[2].endsWith(',4,2'), csvLines[2]);

assert.equal(api.buildUrl('2026-11-01', '2026-11-30', 7), '/api/analytics/dashboard?start=2026-11-01&end=2026-11-30&project_id=7');
assert.equal(api.buildUrl('2026-11-01', '2026-11-30', null), '/api/analytics/dashboard?start=2026-11-01&end=2026-11-30');

// ----------------------------------------------------------------- nạp và vẽ
function sample(overrides = {}) {
    return {
        range: { start: '2026-11-09', end: '2026-11-15', days: 7 },
        project_id: null,
        projects: [{ id: 1, name: 'Dự án A' }, { id: 2, name: 'Dự án B' }],
        generated_at: '2026-11-15T00:00:00+00:00',
        kpi: {
            pdf_total: 6, entered_total: 4, entered_percent: 66.67, completed_total: 1, boxes_total: 3, boxes_completed: 1,
            entered_in_range: 3, reviewed_in_range: 1, error_rate_percent: 10, error_threshold_percent: 3,
            pending_review: 1, awaiting_input_confirmation: 1, overdue_dossiers: 1, active_staff: 3,
        },
        daily: ['09', '10', '11', '12', '13', '14', '15'].map((d, i) => ({
            date: `2026-11-${d}`, entered: [1, 0, 2, 0, 0, 0, 0][i], reviewed: [0, 0, 0, 1, 0, 0, 0][i],
        })),
        stages: [
            { key: 'data_entry', label: 'Nhập liệu', counts: { done: 1, in_progress: 1, pending: 2, rejected: 0 }, backlog: 3 },
            { key: 'entry_qc', label: 'Check nhập liệu', counts: { done: 0, in_progress: 1, pending: 2, rejected: 1 }, backlog: 2 },
        ],
        bottleneck: 'Nhập liệu',
        project_rows: [
            { id: 1, name: 'Dự án A', handed_over: false, boxes_total: 2, boxes_completed: 1, pdf_total: 5, entered: 4, completed: 1,
              entered_percent: 80, completed_percent: 20, error_rate_percent: 10, error_threshold_percent: 3, bottleneck: 'Nhập liệu' },
            { id: 2, name: 'Dự án B', handed_over: true, boxes_total: 1, boxes_completed: 0, pdf_total: 1, entered: 0, completed: 0,
              entered_percent: 0, completed_percent: 0, error_rate_percent: null, error_threshold_percent: 5, bottleneck: null },
        ],
        staff: [
            { user_id: 2, name: 'Người nhập 1', username: 'hc1', account_type: 'staff', entered: 3, reviewed: 0,
              assessed_entries: 1, error_entries: 1, error_rate_percent: 10, active_days: 2, entered_per_day: 1.5,
              open_dossiers: 2, overdue_dossiers: 1 },
            { user_id: 3, name: 'Người kiểm 2', username: 'hc2', account_type: 'staff', entered: 0, reviewed: 1,
              assessed_entries: 0, error_entries: 0, error_rate_percent: null, active_days: 1, entered_per_day: 0,
              open_dossiers: 0, overdue_dossiers: 0 },
            { user_id: 4, name: 'Người thời vụ 3', username: 'ctv3', account_type: 'ctv', entered: 0, reviewed: 0,
              assessed_entries: 0, error_entries: 0, error_rate_percent: null, active_days: 3, entered_per_day: 0,
              open_dossiers: 0, overdue_dossiers: 0 },
        ],
        ...overrides,
    };
}
const okResponse = data => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ status: 'ok', data }) });

(async () => {
    // Lần nạp đầu: mặc định 30 ngày gần nhất, đồng thời lấy kỳ liền trước để so sánh.
    respond = url => okResponse(sample({ kpi: { ...sample().kpi, entered_in_range: url.includes('2026') ? 3 : 2 } }));
    await withTimeout(sandbox.window.loadAnalyticsDashboard(), 'nạp lần đầu bị treo');
    assert.equal(elements.analyticsPreset.value, '30d');
    assert.equal(elements.analyticsPreset.children.length, 6);
    assert.equal(requests.length, 2, 'kỳ đang xem + kỳ liền trước');
    const expected = api.computeRange('30d', api.vietnamToday());
    assert.equal(requests[0], api.buildUrl(expected.start, expected.end, null));
    const prev = api.previousRange(expected.start, expected.end);
    assert.equal(requests[1], api.buildUrl(prev.start, prev.end, null));

    // Bộ lọc tự chọn: đổi ngày chuyển sang "Tự chọn" và nạp đúng khoảng; kỳ trước cùng độ dài.
    requests.length = 0;
    let previousKpi = { ...sample().kpi, entered_in_range: 2, reviewed_in_range: 1 };
    respond = url => okResponse(url.includes('start=2026-11-09') ? sample() : sample({ kpi: previousKpi }));
    elements.analyticsStart.value = '2026-11-09';
    elements.analyticsEnd.value = '2026-11-15';
    elements.analyticsStart.dataset.analyticsChange = 'date';
    await withTimeout(Promise.resolve(docListeners.change({ target: elements.analyticsStart })), 'đổi ngày bị treo');
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'chờ nạp');
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'chờ nạp');
    assert.equal(elements.analyticsPreset.value, 'custom');
    assert.deepEqual(requests, [
        '/api/analytics/dashboard?start=2026-11-09&end=2026-11-15',
        '/api/analytics/dashboard?start=2026-11-02&end=2026-11-08',
    ]);

    // Ô chỉ số.
    const tiles = elements.analyticsKpis.children;
    assert.equal(tiles.length, 7);
    // Lát T6: bỏ ô "Trang scan trong kỳ" (bước Scan đã bỏ).
    assert.ok(!tiles.some(tile => /scan/i.test(textOf(tile))), 'không còn ô chỉ số scan');
    const tileText = label => textOf(tiles.find(tile => tile.children[0].textContent === label));
    assert.ok(tileText('Tiến độ nhập liệu').includes(`${vi(66.67, 2)}%`));
    assert.ok(tileText('Tiến độ nhập liệu').includes('4 / 6 PDF'));
    const progressFill = tiles[0].findAll(node => node.className === 'analytics-meter-fill')[0];
    assert.equal(progressFill.style.width, '66.67%');
    assert.ok(tileText('Hộp hoàn thành quy trình').includes('1 / 3'));
    assert.ok(tileText('Bản nhập trong kỳ').includes(`▲ ${vi(50, 1)}% so với 7 ngày trước đó`), tileText('Bản nhập trong kỳ'));
    assert.ok(tileText('Bản kiểm duyệt trong kỳ').includes('Không đổi so với 7 ngày trước đó'));
    const errorTile = tiles.find(tile => tile.children[0].textContent === 'Tỉ lệ lỗi nhập liệu');
    assert.ok(errorTile.className.includes('analytics-kpi-critical'));
    assert.ok(textOf(errorTile).includes('Vượt ngưỡng'));
    assert.ok(textOf(errorTile).includes(`Ngưỡng ${vi(3, 2)}%`));
    // XH9: quá hạn đếm theo bộ hồ sơ (người nhập chưa nộp xong, người kiểm chưa chốt), không còn theo hộp.
    assert.ok(tileText('Bộ hồ sơ quá hạn').includes('Cần xử lý'));
    const overdueTile = tiles.find(tile => tile.children[0].textContent === 'Bộ hồ sơ quá hạn');
    assert.equal(overdueTile.children[1].textContent, '1', 'giá trị lấy từ kpi.overdue_dossiers');
    assert.ok(!tiles.some(tile => /Hộp nhập quá hạn/.test(textOf(tile))));
    assert.ok(tileText('Dự báo nhập xong').includes('Còn 2 PDF'));

    // Biểu đồ theo ngày: 2 đường, chú giải, chú thích khi rê chuột.
    const chart = elements.analyticsDailyChart;
    const lines = chart.findAll(node => node.tagName === 'POLYLINE');
    assert.equal(lines.length, 2);
    assert.deepEqual(lines.map(line => line.attributes.stroke), ['#257de0', '#f47230']);
    assert.equal(lines[0].attributes.points.split(' ').length, 7);
    const ys = lines[0].attributes.points.split(' ').map(point => Number(point.split(',')[1]));
    assert.ok(ys[2] < ys[0] && ys[0] < ys[1], 'ngày 11/11 (2 bản) cao hơn 09/11 (1 bản), cao hơn 10/11 (0)');
    assert.ok(textOf(chart).includes('Bản nhập') && textOf(chart).includes('Bản đã kiểm duyệt'), 'có chú giải');
    const overlay = chart.findAll(node => node.tagName === 'RECT')[0];
    const tooltip = chart.findAll(node => node.className === 'analytics-tooltip')[0];
    assert.equal(tooltip.hidden, true);
    const svgNode = chart.findAll(node => node.tagName === 'SVG')[0];
    const xOf = index => 44 + (index * (720 - 60)) / 6;
    overlay.listeners.mousemove({ clientX: xOf(2) + 3 });
    assert.equal(tooltip.hidden, false);
    assert.ok(textOf(tooltip).includes('11/11/2026'), textOf(tooltip));
    assert.ok(textOf(tooltip).includes('Bản nhập: 2'));
    overlay.listeners.mousemove({ clientX: xOf(1) });
    assert.ok(!textOf(tooltip).includes('scan'), 'chú thích không còn Trang scan');
    overlay.listeners.mouseleave();
    assert.equal(tooltip.hidden, true);
    assert.equal(svgNode.attributes.role, 'img');

    // Bảng số liệu thay cho biểu đồ.
    assert.equal(elements.analyticsDailyTable.hidden, true);
    const toggle = new FakeNode('button');
    toggle.dataset.analyticsAction = 'toggle-daily-table';
    docListeners.click({ target: toggle });
    assert.equal(elements.analyticsDailyTable.hidden, false);
    assert.equal(elements.analyticsDailyTableToggle.textContent, 'Ẩn bảng số liệu');
    assert.equal(elements.analyticsDailyTable.findAll(node => node.tagName === 'TR').length, 8);
    assert.deepEqual(elements.analyticsDailyTable.findAll(node => node.tagName === 'TH').map(node => node.textContent),
        ['Ngày', 'Bản nhập', 'Bản kiểm duyệt']);

    // Bước quy trình: thanh xếp chồng, tỉ lệ đúng, đánh dấu điểm nghẽn.
    const stageRows = elements.analyticsStages.children.filter(node => node.className === 'analytics-stage-row');
    assert.equal(stageRows.length, 2);
    const segments = stageRows[0].findAll(node => String(node.className).startsWith('analytics-stage-seg'));
    assert.deepEqual(segments.map(seg => seg.style.width), ['25%', '25%', '50%']);
    assert.deepEqual(segments.map(seg => seg.style.backgroundColor), ['#1757ac', '#338ced', '#84b9f3']);
    assert.ok(textOf(stageRows[0]).includes('Điểm nghẽn'));
    assert.ok(!textOf(stageRows[1]).includes('Điểm nghẽn'));
    const rejected = stageRows[1].findAll(node => String(node.className).includes('analytics-seg-rejected'))[0];
    assert.equal(rejected.style.backgroundColor, '#dc3c3d');
    assert.equal(rejected.title, `Bị trả lại: 1 hộp (${vi(25, 1)}%)`);
    assert.ok(textOf(stageRows[0]).includes('Tồn 3'));

    // Bảng dự án.
    const projectRows = elements.analyticsProjectRows.children;
    assert.equal(projectRows.length, 2);
    assert.ok(textOf(projectRows[0]).includes(`${vi(10, 2)}%`));
    assert.ok(textOf(projectRows[0]).includes(`${vi(80, 2)}%`) && textOf(projectRows[0]).includes('4 bản nhập'));
    assert.ok(textOf(projectRows[0]).includes('1 / 2'));
    assert.ok(textOf(projectRows[1]).includes('Đã bàn giao'));
    assert.ok(textOf(projectRows[1]).includes('Chưa có dữ liệu kiểm'));
    assert.ok(textOf(projectRows[1]).includes('Không có'));
    const badBadge = projectRows[0].findAll(node => String(node.className).includes('analytics-status-bad'));
    assert.equal(badBadge.length, 1, 'dự án A vượt ngưỡng 3%');
    assert.equal(elements.analyticsProject.children.length, 3);

    // Bảng nhân viên: mặc định nhiều bản nhập nhất lên đầu; bấm tiêu đề để đổi chiều/cột.
    const staffNames = () => elements.analyticsStaffRows.children.map(row => row.children[0].children[0].textContent);
    assert.deepEqual(staffNames(), ['Người nhập 1', 'Người kiểm 2', 'Người thời vụ 3']);
    const header = elements.analyticsStaffHead.children[0].children;
    assert.equal(header.length, 9, 'bỏ 2 cột Trang scan, Hộp scan');
    assert.ok(!textOf(elements.analyticsStaffHead).includes('scan'));
    assert.deepEqual([header[7], header[8]].map(textOf).map(text => text.trim()), ['Bộ đang giữ', 'Quá hạn']);
    const firstRow = elements.analyticsStaffRows.children[0].children;
    assert.deepEqual([firstRow[7].textContent, firstRow[8].textContent], ['2', '1'], 'Bộ đang giữ, quá hạn của Người nhập 1');
    assert.equal(header[2].attributes['aria-sort'], 'descending');
    const sortBy = key => {
        const button = new FakeNode('button');
        button.dataset.analyticsAction = 'sort-staff';
        button.dataset.sortKey = key;
        docListeners.click({ target: button });
    };
    sortBy('active_days');
    assert.equal(staffNames()[0], 'Người thời vụ 3');
    sortBy('active_days');
    assert.equal(staffNames()[2], 'Người thời vụ 3', 'bấm lần hai đổi chiều');
    sortBy('name');
    assert.deepEqual(staffNames(), ['Người kiểm 2', 'Người nhập 1', 'Người thời vụ 3'], 'cột chữ sắp tăng dần trước');
    assert.ok(textOf(elements.analyticsStaffRows.children[2]).includes('Cộng tác viên'));
    const overdueCell = elements.analyticsStaffRows.children[1].children[8];
    assert.ok(overdueCell.className.includes('analytics-critical-text'));

    // Xuất CSV theo đúng thứ tự đang sắp.
    const exportButton = new FakeNode('button');
    exportButton.dataset.analyticsAction = 'export-staff';
    docListeners.click({ target: exportButton });
    assert.equal(downloads.length, 1);
    const exported = downloads[0].text.slice(1).trim().split('\r\n');
    assert.ok(exported[2].startsWith('Người kiểm 2,hc2,'));
    assert.ok(!exported[1].includes('scan'), 'CSV không còn cột scan');
    assert.equal(exported[1].split(',').length, 12);
    assert.equal(body.children.length, 0, 'thẻ tải xuống được gỡ sau khi bấm');

    // Bấm tên dự án: lọc theo dự án đó.
    requests.length = 0;
    respond = () => okResponse(sample({ project_id: 2 }));
    const drill = projectRows[1].findAll(node => node.dataset.analyticsAction === 'drill-project')[0];
    assert.equal(drill.dataset.projectId, '2');
    await withTimeout(Promise.resolve(docListeners.click({ target: drill })), 'lọc dự án bị treo');
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'chờ nạp');
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'chờ nạp');
    assert.ok(requests[0].endsWith('&project_id=2'), requests[0]);
    assert.ok(requests[1].endsWith('&project_id=2'), 'kỳ trước cũng lọc dự án');
    assert.equal(elements.analyticsProject.value, '2');
    assert.ok(elements.analyticsMeta.textContent.includes('Dự án B'));

    // Phản hồi cũ về sau phản hồi mới thì bị bỏ qua.
    let releaseSlow;
    const slow = new Promise(resolve => { releaseSlow = resolve; });
    respond = () => slow.then(() => okResponse(sample({ bottleneck: 'CŨ' })));
    const first = sandbox.window.loadAnalyticsDashboard();
    respond = () => okResponse(sample({ bottleneck: null }));
    await withTimeout(sandbox.window.loadAnalyticsDashboard(), 'lần nạp mới bị treo');
    releaseSlow();
    await withTimeout(first, 'lần nạp cũ bị treo');
    assert.equal(api.state.data.bottleneck, null, 'giữ số liệu của lần nạp mới nhất');
    assert.ok(!textOf(elements.analyticsStages).includes('Điểm nghẽn'));

    // Lỗi máy chủ: báo ngay trên trang, giữ số liệu cũ.
    respond = () => Promise.resolve({ ok: false, status: 400, json: () => Promise.resolve({ detail: 'Khoảng thống kê tối đa 366 ngày.' }) });
    await withTimeout(sandbox.window.loadAnalyticsDashboard(), 'lỗi bị treo');
    assert.equal(elements.analyticsMessage.hidden, false);
    assert.equal(elements.analyticsMessage.textContent, 'Không tải được thống kê: [Khoảng thống kê tối đa 366 ngày.]');
    assert.equal(api.state.data.bottleneck, null);
    assert.equal(elements['analytics-pane'].classList.contains('analytics-loading'), false);

    // Chọn "Tự chọn" chỉ mở ô ngày, không nạp; chọn mốc có sẵn thì điền ngày và nạp.
    requests.length = 0;
    respond = () => okResponse(sample());
    elements.analyticsPreset.dataset.analyticsChange = 'preset';
    elements.analyticsPreset.value = 'custom';
    docListeners.change({ target: elements.analyticsPreset });
    assert.equal(requests.length, 0);
    elements.analyticsPreset.value = 'last_month';
    await withTimeout(Promise.resolve(docListeners.change({ target: elements.analyticsPreset })), 'đổi mốc bị treo');
    await withTimeout(new Promise(resolve => setImmediate(resolve)), 'chờ nạp');
    const lastMonth = api.computeRange('last_month', api.vietnamToday());
    assert.equal(elements.analyticsStart.value, lastMonth.start);
    assert.equal(elements.analyticsEnd.value, lastMonth.end);
    assert.ok(requests[0].startsWith(`/api/analytics/dashboard?start=${lastMonth.start}&end=${lastMonth.end}`));
    assert.equal(elements.analyticsMessage.hidden, true, 'nạp được thì ẩn thông báo lỗi');

    // Không có số liệu: hiện lời nhắn thay cho biểu đồ trống.
    api.state.data = sample({ daily: sample().daily.map(row => ({ ...row, entered: 0, reviewed: 0 })), stages: [], staff: [], project_rows: [] });
    api.render();
    assert.ok(textOf(elements.analyticsDailyChart).includes('Chưa có bản nhập hay kiểm duyệt nào'));
    assert.ok(textOf(elements.analyticsStages).includes('chưa bật bước quy trình'));
    assert.ok(textOf(elements.analyticsStaffRows).includes('Chưa có sản lượng'));

    // Thẻ "Bộ hồ sơ quá hạn" bấm được: mở "Hồ sơ cần xử lý" chỉ với việc quá hạn, theo dự án đang xem.
    const findOverdueTile = () => elements.analyticsKpis.children.find(tile => tile.children[0].textContent === 'Bộ hồ sơ quá hạn');
    api.state.data = sample({ project_id: 2 });
    api.render();
    let overdue = findOverdueTile();
    assert.equal(overdue.dataset.analyticsAction, 'open-overdue');
    assert.equal(overdue.getAttribute('role'), 'button');
    assert.equal(overdue.getAttribute('tabindex'), '0');
    assert.ok(overdue.className.includes('analytics-kpi-action'));
    assert.ok(textOf(overdue).includes('Bấm để xem bộ nào quá hạn'));
    const opened = [];
    sandbox.window.openActionNeededDossiers = (...args) => { opened.push(plain(args)); return Promise.resolve(); };
    await withTimeout(Promise.resolve(docListeners.click({ target: overdue.children[1] })), 'bấm thẻ quá hạn bị treo');
    assert.deepEqual(opened, [[2, { overdueOnly: true }]], 'bấm vào số trong thẻ cũng mở, đúng dự án, chỉ quá hạn');
    let prevented = false;
    await withTimeout(Promise.resolve(docListeners.keydown({ key: 'Enter', target: overdue, preventDefault: () => { prevented = true; } })),
        'Enter trên thẻ bị treo');
    assert.equal(opened.length, 2, 'Enter mở như bấm chuột');
    assert.ok(prevented);
    docListeners.keydown({ key: 'a', target: overdue, preventDefault: () => {} });
    assert.equal(opened.length, 2, 'phím khác không mở');
    api.state.data = sample();
    api.render();
    api.handleAction(findOverdueTile());
    assert.deepEqual(opened[2], [null, { overdueOnly: true }], 'tất cả dự án');
    delete sandbox.window.openActionNeededDossiers;
    assert.equal(api.handleAction(findOverdueTile()), undefined, 'thiếu project_management.js thì không lỗi');
    // Không có bộ quá hạn: thẻ thường, không bấm được.
    api.state.data = sample({ kpi: { ...sample().kpi, overdue_dossiers: 0 } });
    api.render();
    overdue = findOverdueTile();
    assert.equal(overdue.dataset.analyticsAction, undefined);
    assert.equal(overdue.getAttribute('role'), undefined);
    assert.ok(!textOf(overdue).includes('Bấm để xem'));

    console.log('Analytics dashboard self-check OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
