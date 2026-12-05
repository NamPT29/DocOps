// F3: "Thêm / cập nhật PDF" mở sẵn khung cập nhật, ẩn ô chỉ dùng khi tạo dự án,
// chọn folder xong hỏi xác nhận rồi tự tải (trước đây khung bị thu gọn, không thấy nút tải).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function element(id) {
    const classes = new Set();
    return {
        id, textContent: '', value: '', className: '', files: [], clicked: 0, scrolled: 0,
        classList: {
            add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
            toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); },
        },
        listeners: {},
        addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); },
        fire(type) { const fns = this.listeners[type] || []; this.listeners[type] = []; fns.forEach(fn => fn()); },
        click() { this.clicked += 1; },
        scrollIntoView() { this.scrolled += 1; },
    };
}

const ids = ['projectCreatePanelTitle', 'projectCreatePanel', 'projectFolderPicker', 'projectFolderSummary', 'projectUpdateTargetBanner',
    'projectUpdateTargetName', 'createProjectButtonText', 'projectUploadStatus', 'projectNameInput',
    'projectFolderPickerLabel', 'projectCaseLevel', 'projectReportLevel', 'projectRootFolderInput'];
const els = Object.fromEntries(ids.map(id => [id, element(id)]));
els.projectUpdateTargetBanner.classList.add('d-none');
const shown = [];
const confirms = [];
const alerts = [];
let uploads = 0;
let confirmAnswer = true;
const store = {};
const context = {
    console, Number, String, Math, Array, Set, Object, JSON, Promise,
    document: { getElementById: id => els[id] || null },
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => { delete store[k]; } },
    alert: msg => { alerts.push(msg); },
    confirm: msg => { confirms.push(msg); return confirmAnswer; },
    bootstrap: { Collapse: { getOrCreateInstance: panel => ({
        show: () => { shown.push(panel.id); panel.classList.add('show'); },
        hide: () => { shown.push(`-${panel.id}`); panel.classList.remove('show'); },
    }) } },
    projectManagementProjects: [{ id: 7, name: 'DEMO – Phần lõi', root_folder_name: 'DEMO_LOI' }],
};
vm.createContext(context);
vm.runInContext(fs.readFileSync('frontend/js/project_upload.js', 'utf8'), context);
vm.runInContext('updateProjectLevelOptions = () => {}; createAndUploadProject = () => { globalThis.__uploads = (globalThis.__uploads || 0) + 1; };', context);
const uploadCount = () => context.__uploads || 0;

// 1. Bấm "Thêm / cập nhật PDF": khung mở, chế độ cập nhật, mở hộp chọn folder.
context.prepareProjectFolderUpdate(7);
const panel = els.projectCreatePanel;
assert.deepEqual(shown, ['projectCreatePanel']);
assert(panel.classList.contains('project-update-mode'));
assert.equal(els.projectFolderPicker.clicked, 1);
assert(!els.projectUpdateTargetBanner.classList.contains('d-none'));
assert.equal(els.projectUpdateTargetName.textContent, 'DEMO – Phần lõi');
assert.match(els.projectUploadStatus.textContent, /DEMO_LOI/);
assert.equal(els.projectCreatePanelTitle.textContent, 'Thêm / cập nhật PDF');

// 2. Chọn đúng folder: hỏi xác nhận rồi tự tải, không cần bấm thêm nút.
els.projectFolderPicker.files = [
    { name: '1.pdf', webkitRelativePath: 'DEMO_LOI/2020/1/1/1.pdf' },
    { name: '1.pdf', webkitRelativePath: 'DEMO_LOI/2020/1/2/1.pdf' },
    { name: 'ghi_chu.txt', webkitRelativePath: 'DEMO_LOI/ghi_chu.txt' },
];
context.handleProjectFolderSelection();
assert.equal(confirms.length, 1);
assert.match(confirms[0], /Tải 2 PDF trong folder “DEMO_LOI” vào dự án “DEMO – Phần lõi”/);
assert.equal(uploadCount(), 1);

// 3. Bấm Hủy ở hộp xác nhận: không tải.
confirmAnswer = false;
context.handleProjectFolderSelection();
assert.equal(uploadCount(), 1);

// 4. Hủy cập nhật: trả lại khung tạo dự án; chọn folder khi tạo dự án mới không tự tải.
context.cancelProjectFolderUpdate();
assert(!panel.classList.contains('project-update-mode'));
assert.equal(els.projectFolderPickerLabel.textContent, '1. Chọn folder trên máy admin');
confirmAnswer = true;
context.handleProjectFolderSelection();
assert.equal(confirms.length, 2);
assert.equal(uploadCount(), 1);

// 5. Tải xong (finishProjectFolderUpdate): báo kết quả, xóa folder đã chọn, đóng khung, về chế độ tạo dự án.
context.prepareProjectFolderUpdate(7);
els.projectFolderPicker.value = 'C:\\fakepath\\DEMO_LOI';
els.projectNameInput.value = 'DEMO_LOI';
context.finishProjectFolderUpdate('Đã cập nhật PDF cho dự án “DEMO – Phần lõi”. Hoàn tất: 2 PDF mới, 0 PDF đã có.');
assert.deepEqual(alerts, ['Đã cập nhật PDF cho dự án “DEMO – Phần lõi”. Hoàn tất: 2 PDF mới, 0 PDF đã có.']);
assert.equal(shown[shown.length - 1], '-projectCreatePanel');
assert(!panel.classList.contains('show'));
assert(!panel.classList.contains('project-update-mode'));
assert.equal(els.projectFolderPicker.value, '');
assert.equal(els.projectNameInput.value, '');
assert.equal(els.projectCreatePanelTitle.textContent, 'Thêm dự án');
assert(els.projectUpdateTargetBanner.classList.contains('d-none'));
const uploadSource = fs.readFileSync('frontend/js/project_upload.js', 'utf8');
assert.match(uploadSource, /if \(updateProject\) finishProjectFolderUpdate\(/);

// 6. Câu báo kết quả dễ hiểu: file không đổi được tính là "đã có sẵn".
assert.equal(context.projectUploadDoneText({ total_files: 7, requested_files: 0, imported_files: 0, reused_files: 0 }),
    'Hoàn tất: không có PDF mới, 7 PDF đã có sẵn.');
assert.equal(context.projectUploadDoneText({ total_files: 7, requested_files: 6, imported_files: 5, reused_files: 1 }),
    'Hoàn tất: 5 PDF mới, 2 PDF đã có sẵn.');
assert.match(uploadSource, /const doneText = projectUploadDoneText\(finalized\.session\);/);

// 7. Tải xong khi khung còn đang mở dần (Bootstrap "collapsing" bỏ qua hide): đóng sau khi mở xong.
context.prepareProjectFolderUpdate(7);
panel.classList.add('collapsing');
const before = shown.length;
context.finishProjectFolderUpdate('Đã cập nhật PDF cho dự án “DEMO – Phần lõi”. Hoàn tất: 3 PDF mới, 0 PDF đã có sẵn.');
assert.equal(shown.length, before, 'chưa gọi hide khi khung đang mở dần');
panel.classList.remove('collapsing');
panel.fire('shown.bs.collapse');
assert.equal(shown[shown.length - 1], '-projectCreatePanel');
assert(!panel.classList.contains('show'));

// HTML: ô chỉ dùng khi tạo dự án được đánh dấu, CSS ẩn chúng trong chế độ cập nhật.
const html = fs.readFileSync('frontend/admin.html', 'utf8');
const css = fs.readFileSync('frontend/css/windows-ui.css', 'utf8');
const createOnly = [
    /data-project-create-only>\s*<label for="projectTemplateSelect"/,
    /data-project-create-only>\s*<div class="col-md-6">\s*<label for="projectCaseLevel"/,
    /data-project-create-only>\s*<div class="col-md-6">\s*<label for="projectStartDate"/,
    /data-project-create-only>\s*<label class="form-label fw-semibold">4\. Người nhập/,
    /data-project-create-only>\s*<label class="form-label fw-semibold">5\. Người kiểm tra/,
];
for (const pattern of createOnly) assert.match(html, pattern);
assert(css.includes('.project-update-mode [data-project-create-only]'));
console.log('Project folder update self-check: OK');
