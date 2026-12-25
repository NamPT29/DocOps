// V2 (người dùng duyệt 05/12/2026): bấm vào dòng dự án mở khung việc ngay dưới dòng, 4 nhóm theo thứ tự làm;
// bỏ cột Thao tác; gộp "PDF của dự án", "Cài đặt dự án" (có Người tham gia), "Xuất Excel" (hỏi phạm vi).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

function el(tag) {
    const classes = new Set();
    const node = {
        tagName: String(tag).toUpperCase(), children: [], dataset: {}, attrs: {}, listeners: {}, textContent: '',
        innerHTML: '', value: '', checked: false, parent: null,
        get className() { return [...classes].join(' '); },
        set className(value) { classes.clear(); String(value).split(/\s+/).filter(Boolean).forEach(c => classes.add(c)); },
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
            toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
        appendChild(child) { child.parent = this; this.children.push(child); return child; },
        append(...nodes) { nodes.forEach(n => this.appendChild(n)); },
        replaceChildren(...nodes) { this.children = []; nodes.forEach(n => this.appendChild(n)); },
        addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
        setAttribute(key, value) { this.attrs[key] = String(value); },
        querySelector(selector) {
            const cls = selector.replace(/^\./, '');
            return walk(this).find(n => n !== this && n.classList.contains(cls)) || null;
        },
        get nextElementSibling() { const list = this.parent?.children || []; return list[list.indexOf(this) + 1] || null; },
        fire(type, event = {}) { (this.listeners[type] || []).forEach(fn => fn({ target: this, preventDefault() {}, stopPropagation() {}, ...event })); },
    };
    return node;
}
const walk = (node, out = []) => { out.push(node); node.children.forEach(child => walk(child, out)); return out; };

const listBody = el('tbody');
const ids = {};
const byId = id => (ids[id] ||= el('div'));
ids.projectListBody = listBody;
const calls = [];
const modals = [];
const sandbox = {
    console, setTimeout, clearTimeout, Number, String, JSON, Array, Object,
    document: { getElementById: byId, createElement: el, querySelectorAll: () => [] },
    bootstrap: { Modal: {
        getOrCreateInstance: modal => ({ show() { modals.push(`show:${modal.id || ''}`); } }),
        getInstance: modal => ({ hide() { modals.push(`hide:${modal.id || ''}`); } }),
    } },
    alert: () => {}, confirm: () => true,
    async apiCall() { return { data: projects }; },
};
let projects = [
    { id: 1, name: 'Dự án A', template_name: 'Mẫu', status: 'ongoing', metrics: {} },
    { id: 2, name: 'Dự án B', template_name: 'Mẫu', status: 'ongoing', metrics: {}, handover_locked_at: '2026-12-01' },
];
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/project_reports.js', 'utf8'), sandbox);
vm.runInContext(fs.readFileSync('frontend/js/project_management.js', 'utf8'), sandbox);
['projectExportModal', 'projectAssetsModal'].forEach(id => { byId(id).id = id; });
// Ghi lại hàm được gọi thay cho hộp thoại thật.
for (const name of ['openProjectAssets', 'openProjectPolicy', 'openArrangementCatalog', 'openProjectWorkflow',
    'openProjectReports', 'downloadNormalizationPlan', 'startHandoverPackage', 'downloadHandoverReport',
    'lockProjectHandover', 'unlockProjectHandover', 'deleteProject', 'prepareProjectFolderUpdate', 'exportProjectReports',
    'refreshProjectTemplate', 'startProjectOcrScan']) {
    sandbox[name] = (...args) => { calls.push([name, ...args.map(a => (a && a.id) || a)]); };
}

const rows = () => listBody.children.filter(row => row.classList.contains('admin-project-row'));
const detailOf = row => row.nextElementSibling;
const isOpen = row => !detailOf(row).classList.contains('d-none');
const groupsOf = row => walk(detailOf(row)).filter(n => n.tagName === 'SECTION').map(section => [
    section.children[0].textContent,
    ...section.children.slice(1).map(button => button.children[1].children[0].textContent),
]);
const button = (row, label) => walk(detailOf(row)).find(n => n.tagName === 'BUTTON'
    && n.children[1]?.children[0]?.textContent === label);

(async () => {
    await withTimeout(sandbox.loadProjectList(), 'nạp danh sách');
    // Mỗi dự án: một dòng (4 cột, không còn cột Thao tác) + một dòng việc ẩn ngay dưới.
    assert.equal(listBody.children.length, 4);
    const [a, b] = rows();
    assert.equal(a.children.length, 4, 'dòng dự án còn 4 cột');
    assert.equal(detailOf(a).children[0].colSpan, 4);
    assert(!isOpen(a) && !isOpen(b), 'mặc định thu gọn');
    assert.equal(a.attrs['aria-expanded'], 'false');

    // 4 nhóm theo thứ tự làm, 12 mục (DEMO-OCR: + Quét OCR cả dự án; MB2: + Cập nhật biểu mẫu; MG1: bỏ Mục lục hồ sơ); dự án đã khóa hiện "Mở khóa bàn giao".
    assert.deepEqual(JSON.parse(JSON.stringify(groupsOf(a))), [
        ['1. Chuẩn bị', 'PDF của dự án', 'Quét OCR cả dự án', 'Cài đặt dự án', 'Cập nhật biểu mẫu'],
        ['2. Làm việc', 'Quy trình số hóa', 'Xem hồ sơ đã nhập'],
        ['3. Bàn giao', 'Xem trước đóng gói (Excel)', 'Đóng gói bàn giao', 'Tải biên bản bàn giao', 'Khóa bàn giao'],
        ['Khác', 'Xuất Excel', 'Xóa dự án'],
    ]);
    assert(groupsOf(b)[2].includes('Mở khóa bàn giao') && !groupsOf(b)[2].includes('Khóa bàn giao'));
    const all = groupsOf(a).flatMap(group => group.slice(1));
    for (const gone of ['Mục lục hồ sơ', 'Thêm / cập nhật PDF', 'Quản lý / xóa PDF', 'Người tham gia', 'Xuất toàn bộ', 'Chỉ xuất hồ sơ đã kiểm duyệt']) {
        assert(!all.includes(gone), `đã gộp "${gone}"`);
    }

    // Bấm dòng: mở; bấm dòng khác: dòng trước thu gọn; bấm lại: thu gọn. Enter cũng mở.
    a.fire('click');
    assert(isOpen(a) && !isOpen(b));
    assert.equal(a.attrs['aria-expanded'], 'true');
    assert.match(a.querySelector('.admin-project-chevron').className, /fa-chevron-down/);
    b.fire('click');
    assert(!isOpen(a) && isOpen(b));
    b.fire('click');
    assert(!isOpen(b));
    a.fire('keydown', { key: 'Enter' });
    assert(isOpen(a));
    // Ô Trạng thái trong dòng không làm mở/thu gọn.
    const status = walk(a).find(n => n.tagName === 'SELECT');
    let stopped = false;
    status.listeners.click.forEach(fn => fn({ stopPropagation() { stopped = true; } }));
    assert(stopped, 'bấm ô trạng thái không lan lên dòng');

    // Danh sách tải lại (sau khi lưu...) vẫn giữ dự án đang mở.
    await withTimeout(sandbox.loadProjectList(), 'nạp lại');
    assert(isOpen(rows()[0]) && !isOpen(rows()[1]));

    // Mỗi nút gọi đúng việc của đúng dự án.
    const [a2] = rows();
    const expected = {
        'PDF của dự án': ['openProjectAssets', 1], 'Cài đặt dự án': ['openProjectPolicy', 1],
        'Cập nhật biểu mẫu': ['refreshProjectTemplate', 1],
        'Quét OCR cả dự án': ['startProjectOcrScan', 1],
        'Quy trình số hóa': ['openProjectWorkflow', 1],
        'Xem hồ sơ đã nhập': ['openProjectReports', 1, 'review'], 'Xem trước đóng gói (Excel)': ['downloadNormalizationPlan', 1],
        'Đóng gói bàn giao': ['startHandoverPackage', 1], 'Tải biên bản bàn giao': ['downloadHandoverReport', 1],
        'Khóa bàn giao': ['lockProjectHandover', 1], 'Xóa dự án': ['deleteProject', 1],
    };
    for (const [label, call] of Object.entries(expected)) {
        calls.length = 0;
        button(a2, label).fire('click');
        assert.deepEqual(JSON.parse(JSON.stringify(calls)), [call], label);
    }
    assert.equal(button(a2, 'Xuất Excel').dataset.projectExportId, '1', 'nút xuất bị khóa khi đang xuất');

    // Xuất Excel: mở hộp thoại chọn phạm vi, mặc định chỉ hồ sơ đã kiểm duyệt.
    modals.length = 0; calls.length = 0;
    byId('projectExportAll').checked = true;
    button(a2, 'Xuất Excel').fire('click');
    assert.deepEqual(modals, ['show:projectExportModal']);
    assert.equal(byId('projectExportModalTitle').textContent, 'Dự án A');
    assert.equal(byId('projectExportApproved').checked, true);
    assert.equal(byId('projectExportAll').checked, false);
    sandbox.runProjectExport();
    assert.deepEqual(JSON.parse(JSON.stringify(calls)), [['exportProjectReports', 1, false, { confirmed: true }]]);
    assert.equal(modals[1], 'hide:projectExportModal');
    calls.length = 0;
    byId('projectExportAll').checked = true;
    sandbox.runProjectExport();
    assert.deepEqual(JSON.parse(JSON.stringify(calls)), [['exportProjectReports', 1, true, { confirmed: true }]]);

    // PDF của dự án: nút "Tải thêm / cập nhật PDF" đóng hộp thoại rồi mở chọn folder của đúng dự án.
    modals.length = 0; calls.length = 0;
    byId('projectAssetsProjectId').value = '2';
    sandbox.startProjectAssetsUpload();
    assert.deepEqual(modals, ['hide:projectAssetsModal']);
    assert.deepEqual(JSON.parse(JSON.stringify(calls)), [['prepareProjectFolderUpdate', 2]]);

    // Người tham gia nằm trong Cài đặt dự án (tab Người tham gia, project_policy_selfcheck kiểm); R2 bỏ hàm bí danh không ai gọi.
    assert.equal(typeof sandbox.openProjectMembers, 'undefined');

    // HTML: không còn cột Thao tác, không còn hộp thoại Người tham gia riêng; có hộp thoại Xuất Excel; nút mới khai báo CSP.
    const html = fs.readFileSync('frontend/admin.html', 'utf8');
    const table = html.slice(html.indexOf('Danh sách dự án'), html.indexOf('id="projectListBody"'));
    assert(!table.includes('<th>Thao tác</th>'));
    assert(table.includes('Bấm vào một dự án để mở các việc của dự án.'));
    assert(!html.includes('id="projectMembersModal"'));
    const settings = html.slice(html.indexOf('id="projectPolicyModal"'), html.indexOf('id="arrangementCatalogModal"'));
    assert(settings.includes('id="project-settings-members-pane"') && settings.includes('id="projectMembersInputList"'));
    assert(settings.includes('data-admin-action="save-project-members"'));
    assert.match(html, /id="projectExportModal"[\s\S]*id="projectExportApproved"[^>]*checked[\s\S]*data-admin-action="run-project-export"/);
    assert.match(html, /id="projectAssetsModal"[\s\S]*data-admin-action="project-assets-upload"/);
    const adminPage = fs.readFileSync('frontend/admin-page.js', 'utf8');
    assert.match(adminPage, /'project-assets-upload': \(\) => startProjectAssetsUpload\(\)/);
    assert.match(adminPage, /'run-project-export': \(\) => runProjectExport\(\)/);
    for (const asset of ['js/project_management.js?v=2.36', 'js/project_reports.js?v=1.10', 'js/project_policy.js?v=1.08',
        'admin-page.js?v=18', 'css/windows-ui.css?v=17']) {
        assert(html.includes(asset), `admin.html nạp ${asset}`);
    }
    console.log('Project detail panel self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
