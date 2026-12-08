// SN1 (người dùng 08/12/2026): mở tệp chưa nhập thì ô "Số của văn bản" đề xuất số của file gần nhất phía trước + 1;
// đề xuất thắng OCR, không đè số người nhập đã gõ, không chạy cho tệp đã nhập / danh sách kiểm / khi đang sửa bản lưu.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

function makeInput() {
    const classes = new Set();
    const listeners = {};
    const attributes = {};
    return {
        listeners, attributes,
        setAttribute(name, value) { attributes[name] = value; },
        value: '', disabled: false, readOnly: false, dataset: {}, title: '', events: [],
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) },
        addEventListener(type, handler) { listeners[type] = handler; },
        removeAttribute(name) { if (name === 'title') this.title = ''; delete attributes[name]; },
        dispatchEvent(event) { this.events.push(event.type); },
        type(text) { this.value = text; const handler = listeners.input; delete listeners.input; if (handler) handler(); },
    };
}

let input = makeInput();
let dateInput = makeInput();
let signerInput = makeInput();
let lists = [];
const byName = name => ({ col_5: input, col_7: dateInput, col_10: signerInput })[name] || null;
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
        querySelectorAll: selector => {
            if (selector === '#dataForm [data-entry-choices]') return [input, dateInput, signerInput].filter(item => item.dataset.entryChoices);
            if (selector === 'datalist[data-entry-choices]') return lists.slice();
            return [];
        },
        querySelector: selector => {
            const match = /^#dataForm \[name="(col_\d+)"\]$/.exec(selector);
            return match ? byName(match[1]) : null;
        },
        createElement: tag => ({
            tag, id: '', value: '', dataset: {}, children: [],
            appendChild(child) { this.children.push(child); return child; },
            remove() { lists = lists.filter(item => item !== this); },
        }),
        body: { appendChild(child) { lists.push(child); return child; } },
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

    // 5) SN2: Ngày ký, Người ký có danh sách chọn (datalist), không tự điền; bấm vào ô thì mở danh sách; đổi tệp thì xóa.
    input = makeInput();
    reply = { field: 'col_5', value: '232', from_file: '0000001.pdf',
              choices: { col_7: ['05/02/2005'], col_10: ['Lê Thị B', 'Trần Văn A'] } };
    let picked = 0;
    signerInput.showPicker = () => { picked += 1; };
    assert.equal(await open(file()), true);
    assert.equal(dateInput.value, '', 'không tự điền ngày ký');
    assert.equal(dateInput.attributes.list, 'entryChoices_col_7');
    assert.equal(signerInput.attributes.list, 'entryChoices_col_10');
    assert.deepEqual(lists.map(list => [list.id, list.children.map(option => option.value)]), [
        ['entryChoices_col_7', ['05/02/2005']], ['entryChoices_col_10', ['Lê Thị B', 'Trần Văn A']],
    ]);
    signerInput.listeners.click({ currentTarget: signerInput });
    assert.equal(picked, 1, 'bấm vào ô Người ký thì mở danh sách');
    reply = { field: 'col_5', value: null, from_file: null, choices: {} };
    input = makeInput();
    await open(file({ uuid: 'u-3' }));
    assert.equal(lists.length, 0, 'sang tệp khác thì xóa danh sách cũ');
    assert.equal(dateInput.attributes.list, undefined);
    signerInput.listeners.click({ currentTarget: signerInput });
    assert.equal(picked, 1, 'không còn gợi ý thì không mở');
    reply = { field: 'col_5', value: '232', from_file: '0000001.pdf', choices: { col_7: ['05/02/2005'] } };
    await open(file());
    assert.equal(lists.length, 1);
    await open(file({ completed: true }));
    assert.equal(lists.length, 0, 'mở tệp đã nhập cũng xóa danh sách');

    // 6) Chọn tệp chưa nhập trong hàng chờ có gọi đề xuất; mở bản đã lưu thì không.
    const source = fs.readFileSync('frontend/js/pdf_handler.js', 'utf8');
    assert.match(source, /if \(!opensSubmission\) void applyDocumentNumberSuggestion\(file\);/);
    for (const page of ['frontend/index.html', 'frontend/admin.html']) {
        assert.match(fs.readFileSync(page, 'utf8'), /js\/pdf_handler\.js\?v=101\.13/);
    }
    console.log('Number suggestion self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
