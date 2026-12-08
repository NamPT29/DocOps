// SN5: "Hồ sơ đã nhập" (trang nhân viên) xin máy chủ chia trang theo thư mục; dòng thư mục ghi tổng số thật
// của cả thư mục (folder_totals) và ô chọn của dòng chọn mọi bản nháp của thư mục.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

function makeElement(tag) {
    const classes = new Set();
    return {
        tagName: tag.toUpperCase(), children: [], dataset: {}, attributes: {}, textContent: '', className: '',
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
                     toggle(c, force) { if (force) classes.add(c); else classes.delete(c); } },
        appendChild(child) { this.children.push(child); return child; },
        setAttribute(name, value) { this.attributes[name] = String(value); },
    };
}

let requestedUrl = null;
const tbody = makeElement('tbody');
const sandbox = {
    URL, console,
    window: { location: { origin: 'http://localhost', pathname: '/index.html' } },
    document: {
        createElement: makeElement,
        getElementById: id => (id === 'submissionsTableBody' ? tbody : null),
        querySelectorAll: () => [],
    },
    escapeHTML: value => String(value ?? ''),
    async apiCall(url) {
        requestedUrl = url;
        return { data: [], pagination: { page: 1, total: 0, total_pages: 1 } };
    },
    renderSubmissionsPagination() {},
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'), sandbox, { filename: 'admin_panel.js' });

const countText = row => row.children[1].children[3].textContent;
const checkbox = row => row.children[0].children[0];
const subs = [
    { id: 5, status: 'draft' }, { id: 4, status: 'pending_review' }, { id: 3, status: 'draft' },
];

(async () => {
    // 1) Có tổng của máy chủ: ghi số tệp, số bản nhập, số bản nháp của cả thư mục; ô chọn chọn mọi bản nháp.
    const withTotals = sandbox.buildSubmissionFolderRow('1::2020/001/01', subs, {
        submissions: 121, documents: 112, drafts: 4, draft_ids: [9, 8, 5, 3],
    });
    assert.equal(countText(withTotals), '112 tệp · 121 bản nhập · 4 bản nháp chưa nộp');
    assert.equal(checkbox(withTotals).dataset.submissionIds, '9,8,5,3');

    // 2) Không có tổng (trang admin, dữ liệu cũ): đếm các dòng như trước.
    const withoutTotals = sandbox.buildSubmissionFolderRow('2020/001/01', subs);
    assert.equal(countText(withoutTotals), '3 bản nhập · 2 bản nháp chưa nộp');
    assert.equal(checkbox(withoutTotals).dataset.submissionIds, '5,3');

    // 3) Trang nhân viên xin chia trang theo thư mục; trang admin thì không.
    await withTimeout(sandbox.fetchSubmissions(1), 'tải Hồ sơ đã nhập');
    assert.equal(new URL(requestedUrl).searchParams.get('group_by_folder'), 'true');
    assert.equal(new URL(requestedUrl).searchParams.get('mine'), 'true');
    sandbox.window.location.pathname = '/admin.html';
    await withTimeout(sandbox.fetchSubmissions(1), 'tải danh sách admin');
    assert.equal(new URL(requestedUrl).searchParams.get('group_by_folder'), null);

    // 4) Dòng thư mục dùng đúng tổng của thư mục đó trong phản hồi.
    assert.match(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'),
        /res\.folder_totals \? res\.folder_totals\[currentFolder\] \|\| null : null/);
    for (const page of ['frontend/index.html', 'frontend/admin.html']) {
        assert(fs.readFileSync(page, 'utf8').includes('js/admin_panel.js?v=203.16'), page);
    }
    console.log('Submission folder totals self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
