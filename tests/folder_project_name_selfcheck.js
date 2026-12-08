// V1: cây "Hồ sơ cần kiểm tra" hiện tên dự án thay cho "project › 3"; "Hồ sơ đã nhập" tách theo dự án.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const sandbox = {
    URL, console,
    window: { location: { origin: 'http://localhost', pathname: '/index.html' } },
    document: { getElementById: () => null, querySelectorAll: () => [] },
    escapeHTML: value => String(value ?? ''),
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/admin_panel.js', 'utf8'), sandbox, { filename: 'admin_panel.js' });

// 1. Cây thư mục: cấp đầu là tên dự án, không còn chữ "project" và số mã dự án.
const tree = sandbox.buildFolderTreeNodes([
    { folder_path: 'project/3/2021/002', project_name: 'Số hóa phông Sở Nội vụ 2021' },
    { folder_path: 'project/3/2021/001', project_name: 'Số hóa phông Sở Nội vụ 2021' },
    { folder_path: 'project/10/2020/003', project_name: 'DEMO – Phần lõi' },
    { folder_path: 'project/2/2020/003', project_name: 'DEMO – Đã bàn giao' },
]);
const plain = value => JSON.parse(JSON.stringify(value));
const shape = plain(tree).map(node => `${'  '.repeat(node.depth)}${node.name}${node.folder ? ' *' : ''}`);
assert.deepEqual(shape, [
    'DEMO – Đã bàn giao',
    '  2020',
    '    003 *',
    'DEMO – Phần lõi',
    '  2020',
    '    003 *',
    'Số hóa phông Sở Nội vụ 2021',
    '  2021',
    '    001 *',
    '    002 *',
]);
assert(!shape.some(line => line.includes('project')), 'không hiện chữ project');
// Hai dự án cùng đường dẫn 2020/003 là hai nút khác nhau, mỗi nút giữ đúng thư mục của dự án mình.
const leaves = plain(tree).filter(node => node.folder).map(node => node.folder.folder_path);
assert.deepEqual(leaves, ['project/2/2020/003', 'project/10/2020/003', 'project/3/2021/001', 'project/3/2021/002']);
assert.equal(sandbox.folderDisplayPath({ folder_path: 'project/3/2021/001', project_name: 'Số hóa A' }), 'Số hóa A › 2021 › 001');
// Không có tên dự án (dữ liệu cũ) thì giữ nguyên đường dẫn; thư mục đặc biệt giữ nhãn cũ.
assert.equal(sandbox.folderDisplayPath({ folder_path: '2019/1' }), '2019 › 1');
assert.equal(sandbox.folderDisplayPath({ folder_path: '__ROOT__' }), 'Thư mục gốc');
// Số tự nhiên: 2 trước 10.
const natural = plain(sandbox.buildFolderTreeNodes([
    { folder_path: 'project/1/2020/10', project_name: 'A' }, { folder_path: 'project/1/2020/2', project_name: 'A' },
])).filter(node => node.folder).map(node => node.name);
assert.deepEqual(natural, ['2', '10']);

// 2. "Hồ sơ đã nhập": cùng đường dẫn ở hai dự án là hai nhóm, nhãn có tên dự án.
const sub = (id, projectId, projectName, path) => ({ id, project_id: projectId, project_name: projectName, pdf_relative_path: path });
const a = sub(1, 10, 'DEMO – Phần lõi', '2020/001/01/01.pdf');
const b = sub(2, 3, 'Số hóa 2021', '2020/001/01/01.pdf');
assert.notEqual(sandbox.submissionGroupOf(a), sandbox.submissionGroupOf(b));
assert.equal(sandbox.submissionGroupLabel(a), 'DEMO – Phần lõi › 2020 / 001 / 01');
assert.equal(sandbox.submissionGroupLabel({ pdf_relative_path: '' }), 'Không liên kết PDF');
assert.deepEqual(plain(sandbox.sortSubmissionsByFolder([b, a]).map(item => item.id)), [1, 2], 'xếp theo tên dự án trước');

// 3. Cảnh báo "còn tệp chưa nhập" chỉ so bản nhập của dự án đang mở ở màn nhập.
vm.runInContext(`
    submissionPdfPathById.set(1, '2020/001/01/01.pdf'); submissionProjectById.set(1, 10);
    submissionPdfPathById.set(2, '2020/001/01/01.pdf'); submissionProjectById.set(2, 3);
    var uploadedFilesQueue = [{ relative_path: '2020/001/01/02.pdf', completed: false }];
`, sandbox);
sandbox.window.activeProjectId = 10;
assert.deepEqual(JSON.parse(JSON.stringify(sandbox.unenteredFilesBySubmissionFolder([1]))), { '2020/001/01': ['02.pdf'] });
assert.deepEqual(JSON.parse(JSON.stringify(sandbox.unenteredFilesBySubmissionFolder([2]))), {}, 'bản nhập của dự án khác không đem so');

// 4. Máy chủ trả tên dự án cho cây và danh sách bản nhập.
const router = fs.readFileSync('server/routers/submissions.py', 'utf8');
assert.equal((router.match(/[:(] _with_project_names\(db, /g) || []).length, 3, 'review-folders (2 nhánh) và completed-folders');
const html = fs.readFileSync('frontend/index.html', 'utf8');
assert(html.includes('js/admin_panel.js?v=203.16'));
console.log('Folder project name self-check: OK');
