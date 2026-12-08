// "Làm mới" ở màn nhập (người dùng 08/12/2026): không mở form trống "Lưu nháp" trên tệp đã nhập.
// Mở tệp chưa nhập đầu tiên; mọi tệp đã nhập thì chọn tệp đầu, không tự mở bản đã lưu (form bị khóa ở pdf_handler.js,
// xem queue_open_entered_selfcheck.js).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const selected = [];
const sandbox = {
    console,
    window: {},
    localStorage: { getItem: () => null, setItem() {} },
    document: { getElementById: () => null },
    saveQueueState() {},
    renderFileQueue() {},
    showEmptyPdfQueueState(message) { selected.push(['empty', message]); },
    selectFileFromQueue(index, options) { selected.push([index, options.allowSubmissionNavigation]); },
};
vm.createContext(sandbox);
vm.runInContext('var uploadedFilesQueue = []; var iframeCurrentIndex = -1; var activeQueueFolderKey = null;', sandbox);
vm.runInContext(fs.readFileSync('frontend/js/project_workspace.js', 'utf8'), sandbox);

const project = { id: 5, name: 'BoYTe', template_id: 3, template_name: 'Mau.xlsx' };
const file = (name, entered, submissionId) => ({ name, url: `/api/files/${name}`, entered, submission_id: submissionId });

// 1) Tệp đầu đã nhập, tệp sau chưa: mở tệp chưa nhập, không điều hướng sang bản đã lưu.
sandbox.applyEmployeeProjectQueue({ project, files: [file('01.pdf', true, 11), file('02.pdf', false, null)] });
assert.deepEqual(selected.at(-1), [1, false]);

// 2) Mọi tệp đã nhập: chọn tệp đầu, không tự điều hướng.
sandbox.applyEmployeeProjectQueue({ project, files: [file('01.pdf', true, 11), file('BIA.pdf', true, 12)] });
assert.deepEqual(selected.at(-1), [0, false]);

// 3) Chưa tệp nào nhập: mở tệp đầu để nhập.
sandbox.applyEmployeeProjectQueue({ project, files: [file('01.pdf', false, null)] });
assert.deepEqual(selected.at(-1), [0, false]);

// 4) Hàng chờ trống: báo trống.
sandbox.applyEmployeeProjectQueue({ project, files: [] });
assert.equal(selected.at(-1)[0], 'empty');

console.log('Queue refresh open self-check: OK');
