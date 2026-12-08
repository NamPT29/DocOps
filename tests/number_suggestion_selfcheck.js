// SN1 (người dùng 08/12/2026): mở tệp chưa nhập thì ô "Số của văn bản" đề xuất số của file gần nhất phía trước + 1;
// đề xuất thắng OCR, không đè số người nhập đã gõ, không chạy cho tệp đã nhập / danh sách kiểm / khi đang sửa bản lưu.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

function makeInput() {
    const classes = new Set();
    const listeners = {};
    return {
        value: '', disabled: false, readOnly: false, dataset: {}, title: '', events: [],
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) },
        addEventListener(type, handler) { listeners[type] = handler; },
        removeAttribute(name) { if (name === 'title') this.title = ''; },
        dispatchEvent(event) { this.events.push(event.type); },
        type(text) { this.value = text; const handler = listeners.input; delete listeners.input; if (handler) handler(); },
    };
}

let input = makeInput();
const requests = [];
let reply = { field: 'col_5', value: '232', from_file: '0000001.pdf' };
let drafts = 0;
const sandbox = {
    console,
    Event: class { constructor(type) { this.type = type; } },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    window: { pdfLinkState: { setLinked() {}, isLinked: () => true } },
    document: {
        getElementById: () => null,
        querySelectorAll: () => [],
        querySelector: selector => (selector === '#dataForm [name="col_5"]' ? input : null),
    },
    async authFetch(url) {
        requests.push(url);
        return { ok: true, async json() { return { data: reply }; } };
    },
    saveFormDraft() { drafts += 1; },
};
vm.createContext(sandbox);
vm.runInContext('var currentEditingId = null;', sandbox);
vm.runInContext(fs.readFileSync('frontend/js/pdf_handler.js', 'utf8'), sandbox);
const file = (extra = {}) => ({ uuid: 'u-2', name: '0000002.pdf', completed: false, ...extra });
const open = (item, index = 0) => {
    vm.runInContext(`uploadedFilesQueue = [${JSON.stringify(item)}]; iframeCurrentIndex = ${index};`, sandbox);
    return withTimeout(vm.runInContext('applyDocumentNumberSuggestion(uploadedFilesQueue[0])', sandbox), 'đề xuất số');
};

(async () => {
    // 1) Ô trống: điền 232, viền xanh, lưu nháp, gọi đúng API.
    assert.equal(await open(file()), true);
    assert.equal(input.value, '232');
    assert.equal(requests.at(-1), '/api/files/u-2/number-suggestion');
    assert.ok(input.classList.contains('border-info'));
    assert.match(input.title, /^Đề xuất: số của 0000001\.pdf \+ 1/);
    assert.deepEqual(input.events, ['change']);
    assert.equal(drafts, 1);
    input.type('237');
    assert.ok(!input.classList.contains('border-info'), 'gõ tay thì bỏ viền đề xuất');

    // 2) Ô người nhập đã gõ: không đè.
    assert.equal(await open(file()), false);
    assert.equal(input.value, '237');

    // 3) Ô OCR vừa điền: đề xuất +1 thắng OCR và bỏ dấu OCR (OCR "Gợi ý lại" không đè lại).
    input = makeInput();
    Object.assign(input, { value: '231' });
    input.dataset.headerOcr = 'u-2';
    input.classList.add('border-warning');
    assert.equal(await open(file()), true);
    assert.equal(input.value, '232');
    assert.equal(input.dataset.headerOcr, undefined);
    assert.ok(!input.classList.contains('border-warning'));
    input = makeInput();
    Object.assign(input, { value: '231' });
    input.dataset.ocrProposed = 'true';
    assert.equal(await open(file()), true);
    assert.equal(input.value, '232');

    // 4) Không chạy: tệp đã nhập, danh sách kiểm, đang sửa bản lưu, máy chủ không có đề xuất, tệp đã đổi.
    const before = requests.length;
    input = makeInput();
    assert.equal(await open(file({ completed: true })), false);
    assert.equal(await open(file({ review_status: 'pending_review' })), false);
    vm.runInContext('currentEditingId = 9;', sandbox);
    assert.equal(await open(file()), false);
    vm.runInContext('currentEditingId = null;', sandbox);
    assert.equal(requests.length, before, 'không gọi máy chủ khi không cần');
    reply = { field: 'col_5', value: null, from_file: null };
    assert.equal(await open(file()), false);
    reply = { field: 'col_5', value: '232', from_file: '0000001.pdf' };
    assert.equal(await open(file(), 5), false, 'người dùng đã sang tệp khác thì bỏ kết quả');
    assert.equal(input.value, '');

    // 5) Chọn tệp chưa nhập trong hàng chờ có gọi đề xuất; mở bản đã lưu thì không.
    const source = fs.readFileSync('frontend/js/pdf_handler.js', 'utf8');
    assert.match(source, /if \(!opensSubmission\) void applyDocumentNumberSuggestion\(file\);/);
    for (const page of ['frontend/index.html', 'frontend/admin.html']) {
        assert.match(fs.readFileSync(page, 'utf8'), /js\/pdf_handler\.js\?v=101\.12/);
    }
    console.log('Number suggestion self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
