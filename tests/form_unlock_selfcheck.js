// TG14: thoát bản "Chờ người nhập xác nhận"/kiểm duyệt (các ô bị khóa) thì form nhập phải gõ được lại.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function classList(initial = []) {
    const set = new Set(initial);
    return {
        add: (...names) => names.forEach(name => set.add(name)),
        remove: (...names) => names.forEach(name => set.delete(name)),
        contains: name => set.has(name),
        toggle: (name, force) => ((force ?? !set.has(name)) ? set.add(name) : set.delete(name)),
    };
}
const field = name => ({ name, id: name, value: 'x', disabled: true, nextElementSibling: null });
const inputs = [field('col_0'), field('col_4'), field('col_5')];
const clearButtons = [{ classList: classList(['d-none']) }, { classList: classList(['d-none']) }];
const elements = {
    pdfLinkBtn: { classList: classList(['d-none']) },
    cancelEditBtn: { classList: classList() },
    actionButtonsRow: { classList: classList() },
    readonlyNotice: { style: {} },
    clearFormBtn: { classList: classList() },
    adminCheckArea: { classList: classList() },
};
const sandbox = {
    console,
    window: { inputCorrectionMode: true, inputCorrectionFields: ['col_5'], pdfLinkState: { isLinked: () => false } },
    currentEditingId: 12,
    isEditingFromList: true,
    document: {
        getElementById: id => elements[id] || null,
        querySelectorAll(selector) {
            if (selector === '.clear-category-btn') return clearButtons;
            if (selector.startsWith('#dataForm')) return inputs;
            return [];
        },
    },
    resizeDynamicFormInputs() {},
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/submission.js', 'utf8'), sandbox);

vm.runInContext('cancelEdit()', sandbox);
assert.deepEqual(inputs.map(input => input.disabled), [false, false, false], 'mọi ô gõ được lại');
assert.equal(clearButtons.every(button => !button.classList.contains('d-none')), true, 'hiện lại nút Xóa sạch từng nhóm');
assert.equal(elements.pdfLinkBtn.classList.contains('d-none'), false, 'hiện lại nút liên kết PDF');
assert.equal(sandbox.window.inputCorrectionMode, false);
assert.equal(sandbox.window.inputCorrectionFields.length, 0);

// Mở bản khác (Xem/Sửa, bấm tệp đã nhập): mở khóa trước khi áp quy tắc của bản đó.
const adminPanel = fs.readFileSync('frontend/js/admin_panel.js', 'utf8');
const unlock = adminPanel.indexOf("if (typeof restoreEditableForm === 'function') restoreEditableForm();");
assert(unlock > 0, 'editSubmission phải mở khóa form');
assert(unlock > adminPanel.indexOf('    currentEditingId = id;\n    isEditingFromList = true;'));
assert(unlock < adminPanel.indexOf('            input.disabled = !reviewEditMode;'), 'mở khóa trước khi khóa theo chế độ kiểm duyệt');

console.log('Form unlock self-check: OK');
