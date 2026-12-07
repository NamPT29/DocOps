// XH11: cập nhật PDF từ folder gốc; PDF không còn trong folder sẽ bị xóa hẳn. Admin xem tóm tắt và đồng ý trước;
// Hủy thì không tải, không xóa gì; đồng ý thì gửi confirm_removal khi hoàn tất.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const html = fs.readFileSync('frontend/admin.html', 'utf8');
assert.match(html, /js\/project_upload\.js\?v=1\.11"/);

function element(id) {
    return { id, textContent: '', value: '', className: '', classList: { add() {}, remove() {}, toggle() {}, contains: () => false } };
}

const els = {};
const confirms = [];
const calls = [];
const statuses = [];
let confirmAnswer = true;
let sessionRemoval = null;
const context = {
    console, Number, String, Math, Array, Set, Object, JSON, Promise, Boolean,
    document: { getElementById: id => (els[id] ||= element(id)), querySelectorAll: () => [] },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    crypto: { randomUUID: () => 'uuid-1' },
    alert() {},
    confirm: msg => { confirms.push(msg); return confirmAnswer; },
    apiCall: async (url, options = {}) => {
        calls.push({ url, body: options.body ? JSON.parse(options.body) : null });
        if (url.endsWith('/upload-sessions')) {
            return { session: { id: 's1', total_files: 3, requested_files: 0, files: [], removal: sessionRemoval } };
        }
        if (url.endsWith('/finalize')) {
            return { session: { total_files: 3, requested_files: 0, imported_files: 0, reused_files: 0, removed_pdfs: 2 } };
        }
        return {};
    },
    projectManagementProjects: [{ id: 7, name: 'Bộ Y tế', root_folder_name: 'BYT' }],
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('frontend/js/project_upload.js', 'utf8'), context);
vm.runInContext(`
    selectedProjectFileRows = [{ relativePath: '1997/001/01/0000001.pdf', file: {} }];
    selectedProjectRootName = 'BYT';
    projectUpdateTargetId = 7;
    buildProjectManifest = async () => [];
    uploadProjectSessionFiles = async () => { globalThis.__uploaded = (globalThis.__uploaded || 0) + 1; };
    setProjectUploadStatus = (text) => { globalThis.__status = text; };
    setProjectUploadProgress = () => {};
    finishProjectFolderUpdate = (message) => { globalThis.__done = message; };
`, context);

const removal = {
    pdf_count: 12, pdf_with_entries: 2, submission_count: 3, box_count: 1, boxes: ['1997 / Hộp 1'],
    emptied_dossier_count: 25, emptied_dossiers: ['1997 / Hộp 1 / Hồ sơ 01', '1997 / Hộp 1 / Hồ sơ 02'],
    partial_dossier_count: 1, partial_dossiers: ['1998 / Hộp 2 / Hồ sơ 05'],
};

(async () => {
    // 1. Câu hỏi đồng ý nói rõ số PDF, bản nhập bị xóa nhưng giữ công, hộp / bộ bị ảnh hưởng.
    const text = context.projectRemovalConfirmText(removal);
    assert.match(text, /^12 PDF có trong dự án nhưng không còn trong folder sẽ bị XÓA HẲN khỏi dự án\./);
    assert.match(text, /Trong đó 2 PDF đã có 3 bản nhập: bản nhập bị xóa theo, công của người nhập \/ người kiểm vẫn giữ ở Thống kê\./);
    assert.match(text, /Hộp không còn PDF: 1997 \/ Hộp 1\./);
    assert.match(text, /Bộ hồ sơ không còn PDF \(người đang giữ bị thu hồi\): 1997 \/ Hộp 1 \/ Hồ sơ 01, 1997 \/ Hộp 1 \/ Hồ sơ 02 … \(thêm 23\)\./);
    assert.match(text, /Bộ hồ sơ bớt PDF \(người đang giữ giữ nguyên\): 1998 \/ Hộp 2 \/ Hồ sơ 05\./);
    assert.match(text, /Không khôi phục được\. Đồng ý xóa và cập nhật\?/);
    const noEntries = context.projectRemovalConfirmText({ ...removal, pdf_with_entries: 0, box_count: 0, partial_dossier_count: 0 });
    assert.doesNotMatch(noEntries, /bản nhập|Hộp không còn PDF|bớt PDF/);

    // 2. Bấm Hủy: không tải, không hoàn tất (không xóa gì).
    sessionRemoval = removal;
    confirmAnswer = false;
    await withTimeout(context.createAndUploadProject(), 'hủy xóa');
    assert.equal(confirms.length, 1);
    assert.equal(context.__uploaded || 0, 0);
    assert(!calls.some(call => call.url.endsWith('/finalize')), 'Hủy thì không gọi hoàn tất');
    assert.equal(context.__status, 'Đã hủy cập nhật: chưa tải và chưa xóa PDF nào.');

    // 3. Đồng ý: tải rồi hoàn tất với confirm_removal=true; câu báo kết quả có số PDF đã xóa.
    confirmAnswer = true;
    await withTimeout(context.createAndUploadProject(), 'đồng ý xóa');
    assert.equal(confirms.length, 2);
    assert.equal(context.__uploaded, 1);
    const finalize = calls.filter(call => call.url.endsWith('/finalize'));
    assert.deepEqual(finalize.map(call => call.body), [{ confirm_removal: true }]);
    assert.match(context.__done, /Đã xóa 2 PDF không còn trong folder\./);

    // 4. Folder đủ (không có gì để xóa): không hỏi thêm, hoàn tất với confirm_removal=false.
    sessionRemoval = null;
    await withTimeout(context.createAndUploadProject(), 'không có gì để xóa');
    assert.equal(confirms.length, 2);
    assert.deepEqual(calls.filter(call => call.url.endsWith('/finalize')).map(call => call.body),
        [{ confirm_removal: true }, { confirm_removal: false }]);

    console.log('Project folder removal self-check: OK');
})().catch(error => { console.error(error); process.exit(1); });
