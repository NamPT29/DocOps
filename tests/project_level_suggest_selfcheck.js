// U1: Thêm dự án tự nhận cấp Hộp từ cây thư mục (trước đây mặc định Cấp 1: thư mục <Năm>/<Hộp>/<Hồ sơ>
// thành cả năm là một hộp), mặc định "Mỗi PDF là một báo cáo"; 3 ô khó nằm trong "Tùy chọn nâng cao".
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function select(id) {
    return {
        id, value: '', children: [], options: [], disabled: false,
        replaceChildren() { this.children = []; this.options = []; },
        appendChild(item) { this.children.push(item); this.options.push(item); return item; },
    };
}
const groupClasses = new Set();
const els = {
    projectFolderPicker: { files: [] },
    projectFolderSummary: { textContent: '' },
    projectNameInput: { value: '' },
    projectRootFolderInput: { value: '' },
    projectCaseLevel: select('projectCaseLevel'),
    projectReportLevel: select('projectReportLevel'),
    projectReportMode: { value: 'folder_level' },
    projectAdvancedOptions: { open: false },
    projectReportLevelGroup: { classList: { toggle: (c, on) => (on ? groupClasses.add(c) : groupClasses.delete(c)) } },
};
const context = {
    console, Number, String, Math, Array, Set, Object, JSON,
    document: { getElementById: id => els[id] || null, createElement: () => ({ value: '', textContent: '' }) },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    alert() {}, confirm: () => false,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('frontend/js/project_upload.js', 'utf8'), context);
const rows = paths => paths.map(path => context.projectRelativeFileRow({ name: path.split('/').pop(), webkitRelativePath: path }));
const choose = paths => {
    els.projectFolderPicker.files = paths.map(path => ({ name: path.split('/').pop(), webkitRelativePath: path }));
    context.handleProjectFolderSelection();
};
const kit = ['PHONG_DEMO/2021/1/1/1.pdf', 'PHONG_DEMO/2021/1/1/2.pdf', 'PHONG_DEMO/2021/1/2/1.pdf', 'PHONG_DEMO/2021/2/3/1.pdf'];

// 1. Gợi ý thuần: Hộp là thư mục ngay trên thư mục hồ sơ.
const qc16 = context.suggestProjectLevels(rows(kit));
assert.deepEqual({ ...qc16 }, { caseLevel: 2, regular: true, boxes: 2, dossiers: 3, depth: 3 });
assert.equal(context.suggestProjectLevels(rows(['Goc/H1/HS1/a.pdf', 'Goc/H2/HS2/b.pdf'])).caseLevel, 1);
assert.equal(context.suggestProjectLevels(rows(['Goc/H1/a.pdf'])).caseLevel, 1);
assert.equal(context.suggestProjectLevels(rows(['Goc/2021/1/1/a.pdf', 'Goc/2021/1/b.pdf'])).regular, false);

// 2. Chọn folder <Năm>/<Hộp>/<Hồ sơ>: tự chọn cấp 2 dù trước đó đang là cấp 1, mỗi PDF một báo cáo, câu tóm tắt dễ hiểu.
els.projectCaseLevel.value = '1';
choose(kit);
assert.equal(els.projectCaseLevel.value, '2');
assert.deepEqual(els.projectCaseLevel.children.map(option => option.value), ['1', '2', '3']);
assert.equal(els.projectReportMode.value, 'pdf');
assert(groupClasses.has('d-none'), 'Mỗi PDF một báo cáo thì ẩn ô Cấp báo cáo');
assert.equal(els.projectFolderSummary.textContent, '4 PDF trong 2 hộp, 3 hồ sơ (Năm › Hộp › Hồ sơ). Mỗi PDF là một văn bản.');
assert.equal(els.projectAdvancedOptions.open, false);
assert.equal(els.projectNameInput.value, 'PHONG_DEMO');

// 3. Người dùng tự đổi cấp trong Tùy chọn nâng cao: giữ lựa chọn của họ.
els.projectCaseLevel.value = '3';
context.updateProjectLevelOptions();
assert.equal(els.projectCaseLevel.value, '3');

// 4. Chọn lại folder: gợi ý mới thắng lựa chọn cũ.
choose(['Goc/H1/HS1/a.pdf', 'Goc/H2/HS2/b.pdf']);
assert.equal(els.projectCaseLevel.value, '1');
assert.equal(els.projectFolderSummary.textContent, '2 PDF trong 2 hộp, 2 hồ sơ. Mỗi PDF là một văn bản.');

// 5. PDF ở các cấp khác nhau: cảnh báo và mở sẵn Tùy chọn nâng cao.
choose(['Goc/2021/1/1/a.pdf', 'Goc/2021/1/b.pdf']);
assert.match(els.projectFolderSummary.textContent, /các cấp thư mục khác nhau: kiểm tra mục Tùy chọn nâng cao/);
assert.equal(els.projectAdvancedOptions.open, true);

// 6. Dự án chưa có PDF (gõ tên folder gốc): mặc định cấp Hộp của <Năm>/<Hộp>/<Hồ sơ> là cấp 2.
els.projectFolderPicker.files = [];
context.handleProjectFolderSelection();
els.projectCaseLevel.value = '';
els.projectRootFolderInput.value = 'Phong01';
context.updateProjectLevelOptions();
assert.equal(els.projectCaseLevel.value, '2');

// HTML: 3 ô khó nằm trong <details> đóng sẵn, "Mỗi PDF là một báo cáo" là lựa chọn mặc định.
const html = fs.readFileSync('frontend/admin.html', 'utf8');
const details = html.match(/<details[^>]*id="projectAdvancedOptions"[^>]*>([\s\S]*?)<\/details>/);
assert(details, 'có khối Tùy chọn nâng cao');
assert.doesNotMatch(details[0].split('\n')[0], /\bopen\b/);
for (const id of ['projectCaseLevel', 'projectReportMode', 'projectReportLevel']) assert.match(details[1], new RegExp(`id="${id}"`));
assert.match(details[1], /<select id="projectReportMode"[^>]*>\s*<option value="pdf" selected>Mỗi PDF là một báo cáo<\/option>/);
console.log('Project level suggest self-check: OK');
