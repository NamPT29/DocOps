// U2: menu "Thao tác" của mỗi dự án gọn từ 17 xuống 14 mục, xếp theo thứ tự công việc; "Hồ sơ hoàn chỉnh"
// và "Kiểm duyệt" gộp thành "Xem hồ sơ đã nhập", chuyển chế độ bằng hai nút trong hộp thoại.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function withTimeout(promise, message, ms = 1500) {
    let timer;
    return Promise.race([
        promise,
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`Treo: ${message}`)), ms); }),
    ]).finally(() => clearTimeout(timer));
}

// 1. Thứ tự mục menu (mục khóa/mở khóa bàn giao là một ô, đổi chữ theo trạng thái).
const management = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const start = management.indexOf("'Thao tác',");
const end = management.indexOf('actionCell.append(projectActions)', start);
assert(start > 0 && end > start, 'tìm thấy menu Thao tác');
const menu = management.slice(start, end);
const labels = [...menu.matchAll(/label: '([^']+)'/g)].map(match => match[1]);
assert.deepEqual(labels, [
    'Thêm / cập nhật PDF', 'Mục lục hồ sơ', 'Người tham gia',
    'Quy trình số hóa', 'Xem hồ sơ đã nhập',
    'Xuất toàn bộ', 'Chỉ xuất hồ sơ đã kiểm duyệt',
    'Kế hoạch chuẩn hóa (Excel)', 'Đóng gói bàn giao', 'Tải biên bản bàn giao', 'Mở khóa bàn giao', 'Khóa bàn giao',
    'Cài đặt dự án', 'Quản lý / xóa PDF',
    'Xóa dự án',
]);
assert.equal(labels.length - 1, 14, '14 mục hiện ra (khóa/mở khóa là một mục)');
assert.equal((menu.match(/\{divider: true\}/g) || []).length, 5, '6 nhóm');
for (const gone of ['Hộp cần xử lý', 'Bảng tiến độ', 'Kiểm duyệt', 'Hồ sơ hoàn chỉnh', 'Quản lý nhân sự', 'Chính sách dự án', 'Mục lục chỉnh lý']) {
    assert(!labels.includes(gone), `không còn mục "${gone}"`);
}
assert.match(menu, /label: 'Xem hồ sơ đã nhập',\s*icon: '[^']+',\s*handler: \(\) => openProjectReports\(project\.id, 'review'\)/);
// "Hộp cần xử lý" vẫn mở được từ nút trên đầu trang Dự án.
const html = fs.readFileSync('frontend/admin.html', 'utf8');
assert.match(html, /data-admin-action="open-action-needed-cases"/);

// 2. Hộp thoại Xem hồ sơ đã nhập: tiêu đề chung, nút lọc đánh dấu đúng chế độ, gợi ý khi không có hồ sơ chờ duyệt.
const node = () => {
    const classes = new Set();
    return {
        textContent: '', innerHTML: '', className: '', attrs: {}, children: [],
        classList: { toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)), contains: c => classes.has(c) },
        setAttribute(key, value) { this.attrs[key] = value; },
        replaceChildren() { this.children = []; },
        appendChild(child) { this.children.push(child); return child; },
    };
};
const els = {};
const page = {
    console, Number, String, Array, URLSearchParams,
    projectManagementProjects: [{ id: 7, name: 'DEMO – Phần lõi' }],
    document: { getElementById: id => (els[id] ||= node()), createElement: () => node() },
    bootstrap: { Modal: { getOrCreateInstance: () => ({ show() {} }) } },
    alert: message => { throw new Error(message); },
    apiCall: async () => ({ data: { folders: [] } }),
};
vm.createContext(page);
vm.runInContext(fs.readFileSync('frontend/js/project_reports.js', 'utf8'), page);
vm.runInContext('setProjectReportsTableMessage = message => { globalThis.__table = message; };'
    + 'renderProjectReportPagination = () => {}; updateProjectReportsUrl = () => {};', page);

(async () => {
    await withTimeout(page.openProjectReports(7, 'review'), 'mở hộp thoại');
    assert.equal(els.projectReportsViewTitle.textContent, 'Xem hồ sơ đã nhập');
    assert.equal(els.projectReportsProjectTitle.textContent, 'DEMO – Phần lõi');
    assert(els.projectReportsViewReview.classList.contains('active'));
    assert(!els.projectReportsViewCompleted.classList.contains('active'));
    assert.equal(els.projectReportsViewReview.attrs['aria-pressed'], 'true');
    assert.match(page.__table, /không có hồ sơ chờ kiểm duyệt\. Bấm “Đã hoàn chỉnh” để xem hồ sơ đã duyệt\./);

    // Bấm "Đã hoàn chỉnh": mở lại đúng dự án ở chế độ hoàn chỉnh.
    await withTimeout(page.switchProjectReportsView('completed'), 'chuyển sang hoàn chỉnh');
    assert.equal(vm.runInContext('activeProjectReportsView', page), 'completed');
    assert.equal(vm.runInContext('activeProjectReportsProjectId', page), 7);
    assert(els.projectReportsViewCompleted.classList.contains('active'));
    assert(!els.projectReportsViewReview.classList.contains('active'));
    assert.equal(els.projectReportsViewCompleted.attrs['aria-pressed'], 'true');
    assert.equal(page.__table, 'Dự án chưa có hồ sơ hoàn chỉnh.');

    // Bấm lại nút đang chọn: không tải lại.
    let opened = 0;
    vm.runInContext('const __open = openProjectReports; openProjectReports = (...args) => { globalThis.__opened = (globalThis.__opened || 0) + 1; return __open(...args); };', page);
    assert.equal(page.switchProjectReportsView('completed'), undefined);
    opened = page.__opened || 0;
    assert.equal(opened, 0);
    await withTimeout(page.switchProjectReportsView('review'), 'chuyển về chờ duyệt');
    assert.equal(page.__opened, 1);
    assert.equal(vm.runInContext('activeProjectReportsView', page), 'review');

    // HTML: hai nút lọc gọi hành động khai báo (CSP), nằm trong hộp thoại.
    const modal = html.slice(html.indexOf('id="projectReportsModal"'), html.indexOf('id="projectReportsFolderTree"'));
    assert.match(modal, /id="projectReportsViewReview" data-admin-action="project-reports-review"[^>]*>Chờ kiểm duyệt</);
    assert.match(modal, /id="projectReportsViewCompleted" data-admin-action="project-reports-completed"[^>]*>Đã hoàn chỉnh</);
    const adminPage = fs.readFileSync('frontend/admin-page.js', 'utf8');
    assert.match(adminPage, /'project-reports-review': \(\) => switchProjectReportsView\('review'\)/);
    assert.match(adminPage, /'project-reports-completed': \(\) => switchProjectReportsView\('completed'\)/);
    console.log('Project menu self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
