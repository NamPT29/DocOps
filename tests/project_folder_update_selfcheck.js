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

const ids = ['projectStartDate', 'projectEndDate', 'projectCreatePanelTitle', 'projectCreatePanel', 'projectFolderPicker', 'projectFolderSummary', 'projectUpdateTargetBanner',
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
const userBoxes = [{ checked: true }, { checked: true }];
const context = {
    console, Number, String, Math, Array, Set, Object, JSON, Promise,
    document: {
        getElementById: id => els[id] || null,
        querySelectorAll: sel => (sel === '.project-input-user, .project-reviewer-user' ? userBoxes : []),
    },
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

// 8. V1: tạo dự án mới xong cũng xóa form (folder, tên, ngày, folder chưa có PDF, người tham gia) và đóng khung.
context.cancelProjectFolderUpdate();
panel.classList.add('show');
els.projectFolderPicker.value = 'C:\\fakepath\\PHONG_SO_NOI_VU';
els.projectNameInput.value = 'Số hóa phông Sở Nội vụ';
els.projectStartDate.value = '2026-12-01';
els.projectEndDate.value = '2026-12-31';
els.projectRootFolderInput.value = 'Phong01';
els.projectUploadStatus.textContent = 'Hoàn tất: 5 PDF mới, 0 PDF đã có sẵn.';
const alertsBefore = alerts.length;
context.finishProjectCreate('Số hóa phông Sở Nội vụ', 'Hoàn tất: 5 PDF mới, 0 PDF đã có sẵn.');
assert.equal(shown[shown.length - 1], '-projectCreatePanel');
assert(!panel.classList.contains('show'));
for (const id of ['projectFolderPicker', 'projectNameInput', 'projectStartDate', 'projectEndDate', 'projectRootFolderInput']) {
    assert.equal(els[id].value, '', `${id} phải được xóa`);
}
assert.equal(els.projectFolderSummary.textContent, 'Chưa chọn folder.');
assert.equal(els.projectUploadStatus.textContent, '');
assert(userBoxes.every(box => !box.checked), 'bỏ tick người tham gia');
assert.equal(alerts.length, alertsBefore + 1);
assert.match(alerts[alerts.length - 1], /^Đã tạo dự án “Số hóa phông Sở Nội vụ”\. Hoàn tất: 5 PDF mới/);
assert.match(alerts[alerts.length - 1], /Việc tiếp theo: .*Cài đặt dự án .*Quy trình số hóa/);
// MG1 bỏ việc "Mục lục hồ sơ": lời nhắc không được chỉ tới mục không còn (demo 09/12/2026).
assert.doesNotMatch(alerts[alerts.length - 1], /Mục lục/);
assert.match(uploadSource, /else finishProjectCreate\(createdProjectName, doneText\);/);
assert.match(uploadSource, /finishProjectCreate\(\s*createdName,/);

// HTML: ô chỉ dùng khi tạo dự án được đánh dấu, CSS ẩn chúng trong chế độ cập nhật.
const html = fs.readFileSync('frontend/admin.html', 'utf8');
const css = fs.readFileSync('frontend/css/windows-ui.css', 'utf8');
const createOnly = [
    /data-project-create-only>\s*<label for="projectTemplateSelect"/,
    /<details[^>]*id="projectAdvancedOptions"[^>]*data-project-create-only>/,
    /data-project-create-only>\s*<div class="col-md-6">\s*<label for="projectStartDate"/,
    /data-project-create-only>\s*<label class="form-label fw-semibold">3\. Người nhập/,
    /data-project-create-only>\s*<label class="form-label fw-semibold">4\. Người kiểm tra/,
];
for (const pattern of createOnly) assert.match(html, pattern);
assert(css.includes('.project-update-mode [data-project-create-only]'));
console.log('Project folder update self-check: OK');
