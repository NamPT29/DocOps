const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function createClassList() {
    const values = new Set();
    return {
        add(...names) { names.forEach(name => values.add(name)); },
        contains(name) { return values.has(name); },
        toggle(name, force) {
            if (force) values.add(name);
            else values.delete(name);
        },
    };
}

const tableBody = {
    innerHTML: '',
    children: [],
    appendChild(child) { this.children.push(child); },
};

const urls = [];
const submissions = [
    {
        id: 71,
        serial_number: 1,
        created_at: '2026-08-31 08:00:00',
        creator_name: 'nhan-vien',
        reviewer_name: 'nguoi-kiem',
        template: 'UBND',
        pdf_relative_path: '001/report-71.pdf',
        status: 'draft',
        quality: {},
    },
    {
        id: 72,
        serial_number: 2,
        created_at: '2026-08-31 08:01:00',
        creator_name: 'nhan-vien',
        reviewer_name: 'nguoi-kiem',
        template: 'UBND',
        pdf_relative_path: '001/report-72.pdf',
        status: 'pending_review',
        quality: {},
    },
];

const sandbox = {
    URL,
    currentUser: { id: 19, role: 'user' },
    window: {
        activeTemplateId: 1,
        location: { origin: 'http://localhost', pathname: '/index.html' },
    },
    document: {
        getElementById(id) {
            if (id === 'submissionsTableBody') return tableBody;
            return null;
        },
        querySelectorAll() { return []; },
        createElement(tagName) {
            return {
                tagName,
                innerHTML: '',
                textContent: '',
                className: '',
                children: [],
                dataset: {},
                attributes: {},
                classList: createClassList(),
                appendChild(child) { this.children.push(child); return child; },
                setAttribute(name, value) { this.attributes[name] = String(value); },
            };
        },
    },
    async apiCall(url) {
        urls.push(String(url));
        return {
            data: submissions,
            pagination: { page: 1, page_size: 20, total: 2, total_pages: 1, from: 1, to: 2 },
        };
    },
    escapeHTML: value => String(value ?? ''),
    console,
};

const source = fs.readFileSync('frontend/js/admin_panel.js', 'utf8');
vm.createContext(sandbox);
vm.runInContext(source, sandbox, {
    filename: 'frontend/js/admin_panel.js',
});

(async () => {
    await sandbox.fetchSubmissions();

    // Trang nhân viên: dòng tiêu đề folder "001" rồi tới 2 hồ sơ của folder đó.
    assert.equal(tableBody.children.length, 3, 'Bảng hồ sơ đã nhập phải render dữ liệu API kèm dòng folder');
    assert.equal(tableBody.children[0].className, 'submission-folder-row');
    assert(tableBody.children[1].innerHTML.includes('Lưu nháp'));
    assert(tableBody.children[2].innerHTML.includes('Chờ duyệt'));
    assert(!tableBody.children[2].innerHTML.includes('Lưu nháp'));
    assert.equal(new URL(urls[0]).searchParams.get('page_size'), '100', 'trang nhân viên lấy 100 bản mỗi trang');
    // Ô chọn số bản/trang hiển thị đúng 100 và đổi được.
    const pagingOptions = sandbox.submissionsPaginationOptions();
    assert.equal(pagingOptions.pageSize, 100);
    assert.deepEqual([...pagingOptions.pageSizes], [20, 50, 100]);
    pagingOptions.onPageSizeChange(50);
    urls.length = 0;
    tableBody.children = [];
    await sandbox.fetchSubmissions();
    assert.equal(new URL(urls[0]).searchParams.get('page_size'), '50');
    sandbox.submissionsPaginationOptions().onPageSizeChange(100);

    // Nhiều folder: xếp theo folder (số tự nhiên), trong folder theo tên tệp; không liên kết PDF xếp cuối.
    const row = (id, path, status = 'draft') => ({
        id, serial_number: id, created_at: '2026-12-02', creator_name: 'hc1', reviewer_name: 'hc2',
        template: 'Mau', pdf_relative_path: path, status, quality: {},
    });
    submissions.splice(0, submissions.length,
        row(1, '001/0010/0000300.pdf'),
        row(2, '001/0002/0000290.pdf', 'pending_review'),
        row(3, ''),
        row(4, '001/0002/0000289.pdf'),
        row(5, '001/0010/0000299.pdf'),
    );
    tableBody.children = [];
    await sandbox.fetchSubmissions();
    const folderRows = tableBody.children.filter(child => child.className === 'submission-folder-row');
    const titleOf = folderRow => folderRow.children[1].children.map(child => child.textContent).join('|');
    assert.deepEqual(folderRows.map(titleOf), [
        '||001 / 0002|2 bản nhập · 1 bản nháp chưa nộp',
        '||001 / 0010|2 bản nhập · 2 bản nháp chưa nộp',
        '||Không liên kết PDF|1 bản nhập · 1 bản nháp chưa nộp',
    ]);
    // Mặc định thu gọn: chỉ thấy dòng folder, các bản nhập bị ẩn; mũi tên chỉ sang phải.
    const fileRows = () => tableBody.children.filter(child => child.className !== 'submission-folder-row');
    const hidden = child => child.classList.contains('d-none');
    assert.equal(fileRows().every(hidden), true, 'mặc định chỉ hiện dòng folder');
    const chevronOf = folderRow => folderRow.children[1].children[0].className;
    assert.match(chevronOf(folderRows[0]), /fa-chevron-right/);
    assert.equal(folderRows[0].attributes['aria-expanded'], 'false');
    // Bấm tên folder (ô thứ hai, không phải ô chọn) mở đúng các bản của folder đó.
    const toggleCell = folderRows[0].children[1];
    assert.equal(toggleCell.dataset.adminGeneratedAction, 'toggle-submission-folder-open');
    assert.equal(toggleCell.dataset.folder, '001/0002');
    sandbox.toggleSubmissionFolderOpen('001/0002');
    const visibleIds = () => fileRows().filter(child => !hidden(child))
        .map(child => Number(/data-submission-id="(\d+)"/.exec(child.innerHTML)[1]));
    assert.deepEqual(visibleIds(), [4, 2]);
    assert.match(chevronOf(folderRows[0]), /fa-chevron-down/);
    assert.equal(folderRows[0].attributes['aria-expanded'], 'true');
    // Bảng tải lại (sau khi lưu, nộp, xóa) vẫn giữ folder đang mở.
    tableBody.children = [];
    await sandbox.fetchSubmissions();
    assert.deepEqual(visibleIds(), [4, 2]);
    // Bấm lần nữa thì thu gọn.
    sandbox.toggleSubmissionFolderOpen('001/0002');
    assert.deepEqual(visibleIds(), []);
    const order = tableBody.children
        .filter(child => child.className !== 'submission-folder-row')
        .map(child => Number(/data-submission-id="(\d+)"/.exec(child.innerHTML)[1]));
    assert.deepEqual(order, [4, 2, 5, 1, 3]);
    // Folder không có số 0 đứng đầu: xếp số tự nhiên (2 trước 10), tệp cũng vậy.
    const natural = sandbox.sortSubmissionsByFolder([
        row(7, 'hop/10/1.pdf'), row(8, 'hop/2/10.pdf'), row(9, 'hop/2/9.pdf'),
    ]).map(sub => sub.id);
    assert.deepEqual(natural, [9, 8, 7]);
    // Ô chọn cả folder chỉ gồm bản nháp; chọn/bỏ chọn cập nhật danh sách đã chọn.
    const folder2Box = folderRows[0].children[0].children[0];
    assert.equal(folder2Box.dataset.adminGeneratedChange, 'toggle-submission-folder');
    assert.equal(folder2Box.dataset.submissionIds, '4');
    const folder10Box = folderRows[1].children[0].children[0];
    assert.equal(folder10Box.dataset.submissionIds, '5,1');
    sandbox.toggleSubmissionFolderSelection([5, 1], true);
    assert.deepEqual([...vm.runInContext('selectedSubmissionIds', sandbox)].sort(), [1, 5]);
    sandbox.toggleSubmissionFolderSelection([2], true);
    assert.equal(vm.runInContext('selectedSubmissionIds', sandbox).has(2), false, 'bản đã nộp không được chọn');
    sandbox.toggleSubmissionFolderSelection([5, 1], false);
    assert.equal(vm.runInContext('selectedSubmissionIds', sandbox).size, 0);

    // Chỉ nộp cả hồ sơ: không có ô chọn từng bản ở trang nhân viên; form từng bản không có nút Nộp duyệt.
    assert.equal(tableBody.children.some(child => String(child.innerHTML || '').includes('submission-select-checkbox')), false);
    assert(source.includes('    const canSubmitFromEnteredReport = false;'));

    // Nộp hồ sơ còn tệp chưa nhập: hỏi lại, liệt kê tệp chưa nhập theo hồ sơ (so với hàng chờ màn nhập).
    vm.runInContext(`var uploadedFilesQueue = [
        { relative_path: '001/0002/0000289.pdf', completed: true },
        { relative_path: '001/0002/0000291.pdf', completed: false },
        { relative_path: '001/0002/0000290.pdf', completed: false },
        { relative_path: '001/0010/0000301.pdf', completed: false },
        { relative_path: '001/0003/0000400.pdf', completed: false },
        { relative_path: '001/0002/tam.pdf', completed: false, temporary_view: true },
    ];`, sandbox);
    const warn = sandbox.bulkSubmitConfirmMessage([4]);
    assert.match(warn, /^CẢNH BÁO: còn 2 tệp chưa nhập trong hồ sơ sắp nộp:\n• 001 \/ 0002: 0000290\.pdf, 0000291\.pdf\n/);
    assert.doesNotMatch(warn, /0000400|0000301|tam\.pdf|0000289/, 'chỉ tệp chưa nhập của hồ sơ đang nộp');
    assert.match(warn, /Nộp duyệt 1 bản nhập đã chọn\?$/);
    const two = sandbox.bulkSubmitConfirmMessage([4, 5]);
    assert.match(two, /còn 3 tệp chưa nhập/);
    assert.match(two, /• 001 \/ 0002: 0000290\.pdf, 0000291\.pdf\n• 001 \/ 0010: 0000301\.pdf/);
    vm.runInContext('uploadedFilesQueue.forEach(file => { file.completed = true; });', sandbox);
    assert.equal(sandbox.bulkSubmitConfirmMessage([4, 5]), 'Nộp duyệt 2 bản nhập đã chọn?', 'nhập đủ thì hỏi bình thường');
    // Nút Nộp duyệt dùng đúng câu hỏi cảnh báo trên.
    vm.runInContext('uploadedFilesQueue[1].completed = false;', sandbox);
    const asked = [];
    sandbox.confirm = message => { asked.push(message); return false; };
    sandbox.toggleSubmissionFolderSelection([4], true);
    await sandbox.bulkSubmitSelectedSubmissions();
    assert.equal(asked.length, 1);
    assert.match(asked[0], /^CẢNH BÁO: còn 1 tệp chưa nhập/);
    assert.equal(urls.some(url => url.includes('bulk-action')), false, 'Cancel thì không nộp');
    sandbox.toggleSubmissionFolderSelection([4], false);

    // Trang admin giữ bảng phẳng như cũ.
    sandbox.window.location.pathname = '/admin.html';
    tableBody.children = [];
    urls.length = 0;
    await sandbox.fetchSubmissions();
    assert.equal(tableBody.children.some(child => child.className === 'submission-folder-row'), false);
    assert.equal(tableBody.children.some(child => String(child.innerHTML || '').includes('submission-select-checkbox')), true,
        'trang admin vẫn có ô chọn từng bản');
    assert.equal(new URL(urls[0]).searchParams.get('page_size'), '20');
    assert.equal(Object.keys(sandbox.submissionsPaginationOptions()).length, 0, 'trang admin giữ ô 5–20 bản/trang');

    console.log('Submission list render self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
