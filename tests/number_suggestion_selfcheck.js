// SN1 (người dùng 08/12/2026): mở tệp chưa nhập thì ô "Số của văn bản" đề xuất số của file gần nhất phía trước + 1;
// đề xuất thắng OCR, không đè số người nhập đã gõ, không chạy cho tệp đã nhập / danh sách kiểm / khi đang sửa bản lưu.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

let menus = [];
function makeInput(name = '') {
    const classes = new Set();
    const listeners = {};
    const attributes = {};
    return {
        listeners, attributes, name,
        insertAdjacentElement(where, element) { assert.equal(where, 'afterend'); element.owner = this; menus.push(element); },
        setAttribute(name, value) { attributes[name] = value; },
        value: '', disabled: false, readOnly: false, dataset: {}, title: '', events: [],
        classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) },
        addEventListener(type, handler) { listeners[type] = handler; },
        removeAttribute(name) { if (name === 'title') this.title = ''; delete attributes[name]; },
        dispatchEvent(event) { this.events.push(event.type); },
        type(text) { this.value = text; const handler = listeners.input; delete listeners.input; if (handler) handler(); },
    };
}

let input = makeInput('col_5');
let dateInput = makeInput('col_7');
let signerInput = makeInput('col_10');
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
            if (selector === '[data-entry-choice-menu]') return menus.slice();
            return [];
        },
        querySelector: selector => {
            const match = /^#dataForm \[name="(col_\d+)"\]$/.exec(selector);
            return match ? byName(match[1]) : null;
        },
        createElement: tag => ({
            tag, className: '', textContent: '', dataset: {}, children: [], listeners: {},
            appendChild(child) { this.children.push(child); return child; },
            addEventListener(type, handler) { this.listeners[type] = handler; },
            remove() { menus = menus.filter(item => item !== this); },
        }),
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
    // 1) SN3: số file trước + 1 chỉ là gợi ý khi bấm vào ô, không tự điền, không lưu nháp; gọi đúng API.
    const numberMenu = () => menus.filter(menu => menu.owner === input).map(menu => menu.children.map(option => option.textContent));
    assert.equal(await open(file()), true);
    assert.equal(requests.at(-1), '/api/files/u-2/number-suggestion');
    assert.equal(input.value, '', 'không tự điền số');
    assert.equal(drafts, 0, 'không tự lưu nháp');
    assert.deepEqual(input.events, []);
    assert.deepEqual(numberMenu(), [], 'chưa bấm thì chưa hiện');
    input.listeners.click({ currentTarget: input });
    assert.deepEqual(numberMenu(), [['232']], 'bấm ô Số thì hiện số file trước + 1');
    menus[0].children[0].listeners.click();
    assert.equal(input.value, '232', 'chọn gợi ý thì điền');
    assert.deepEqual(input.events, ['input', 'change']);
    assert.equal(menus.length, 0);

    // 2) Ô đã có số (người nhập gõ hoặc OCR điền): giữ nguyên giá trị, vẫn gợi ý được khi bấm.
    input = makeInput('col_5');
    Object.assign(input, { value: '231' });
    input.dataset.headerOcr = 'u-2';
    assert.equal(await open(file()), true);
    assert.equal(input.value, '231', 'không đè số đang có');
    input.listeners.click({ currentTarget: input });
    assert.deepEqual(numberMenu(), [['232']]);
    input.listeners.blur();

    // 4) Không chạy: tệp đã nhập, danh sách kiểm, đang sửa bản lưu, máy chủ không có đề xuất, tệp đã đổi.
    const before = requests.length;
    input = makeInput('col_5');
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

    // 5) SN2: Ngày ký, Người ký là <textarea> (không dùng được datalist): bấm hoặc chuyển tới ô thì hiện danh sách
    // nút ngay dưới ô, không tự điền; chọn thì điền; rời ô thì ẩn; đổi tệp thì xóa.
    input = makeInput('col_5');
    reply = { field: 'col_5', value: '232', from_file: '0000001.pdf',
              choices: { col_7: ['05/02/2005'], col_10: ['Lê Thị B', 'Trần Văn A'] } };
    assert.equal(await open(file()), true);
    assert.equal(dateInput.value, '', 'không tự điền ngày ký');
    assert.equal(menus.length, 0, 'chưa bấm thì chưa hiện');
    const labels = () => menus.map(menu => [menu.owner.name, menu.children.map(option => option.textContent)]);
    signerInput.listeners.click({ currentTarget: signerInput });
    assert.deepEqual(labels(), [['col_10', ['Lê Thị B', 'Trần Văn A']]], 'bấm ô Người ký thì hiện 2 người');
    dateInput.listeners.focus({ currentTarget: dateInput });
    assert.deepEqual(labels(), [['col_7', ['05/02/2005']]], 'chuyển sang ô Ngày ký thì chỉ còn danh sách ngày');
    let prevented = 0;
    menus[0].children[0].listeners.mousedown({ preventDefault() { prevented += 1; } });
    assert.equal(prevented, 1, 'nhấn chuột vào gợi ý không làm ô mất focus');
    dateInput.events = [];
    menus[0].children[0].listeners.click();
    assert.equal(dateInput.value, '05/02/2005', 'chọn gợi ý thì điền');
    assert.deepEqual(dateInput.events, ['input', 'change']);
    assert.equal(menus.length, 0, 'chọn xong thì đóng danh sách');
    signerInput.listeners.click({ currentTarget: signerInput });
    signerInput.listeners.blur();
    assert.equal(menus.length, 0, 'rời ô thì ẩn');
    reply = { field: 'col_5', value: null, from_file: null, choices: {} };
    input = makeInput('col_5');
    signerInput.listeners.click({ currentTarget: signerInput });
    await open(file({ uuid: 'u-3' }));
    assert.equal(menus.length, 0, 'sang tệp khác thì xóa danh sách đang mở');
    signerInput.listeners.click({ currentTarget: signerInput });
    assert.equal(menus.length, 0, 'không còn gợi ý thì không hiện');
    reply = { field: 'col_5', value: '232', from_file: '0000001.pdf', choices: { col_7: ['05/02/2005'] } };
    await open(file());
    await open(file({ completed: true }));
    dateInput.listeners.click({ currentTarget: dateInput });
    assert.equal(menus.length, 0, 'mở tệp đã nhập cũng xóa gợi ý');

    // 6) Chọn tệp chưa nhập trong hàng chờ có gọi đề xuất; mở bản đã lưu thì không.
    const source = fs.readFileSync('frontend/js/pdf_handler.js', 'utf8');
    assert.match(source, /if \(!opensSubmission\) void applyDocumentNumberSuggestion\(file\);/);
    for (const page of ['frontend/index.html', 'frontend/admin.html']) {
        assert.match(fs.readFileSync(page, 'utf8'), /js\/pdf_handler\.js\?v=101\.16/);
    }
    console.log('Number suggestion self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
