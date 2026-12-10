// OCR đầu trang (nhánh test_ocr, lát OCR1): nút "Gợi ý thông tin văn bản" và "Gợi ý lại từ ảnh".
// Chỉ điền ô trống có nhãn khớp; không ghi đè chữ người đã nhập; bỏ kết quả khi đã đổi PDF.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const source = fs.readFileSync('frontend/js/employee_ocr.js', 'utf8');
const renderer = fs.readFileSync('frontend/js/form_renderer.js', 'utf8');
assert.match(html, /id="ocrHeaderButton"/);
assert.match(html, /id="ocrHeaderImageButton"/);
assert.match(html, /id="ocrHeaderStatus"[^>]*role="status"/);
assert.match(html, /js\/employee_ocr\.js\?v=6"/);
assert.match(renderer, /input\.dataset\.fieldLabel = field\.label;/);
assert.doesNotMatch(source, /innerHTML/);

function element(id) {
    return {
        id,
        hidden: false,
        disabled: false,
        textContent: '',
        className: '',
        classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
        listeners: {},
        addEventListener(type, listener) { this.listeners[type] = listener; },
    };
}

function field(label, value = '', extra = {}) {
    const classes = new Set();
    return Object.assign({
        dataset: { fieldLabel: label },
        value,
        readOnly: false,
        disabled: false,
        title: '',
        classes,
        classList: { add: name => classes.add(name), remove: name => classes.delete(name) },
        listeners: {},
        addEventListener(type, listener) { this.listeners[type] = listener; },
        dispatchEvent() { return true; },
        removeAttribute(name) { this[name] = ''; },
        closest() { return null; },
        scrollIntoView() {},
    }, extra);
}

const inputs = {
    type: field('1. Tên loại văn bản'),
    code: field('Số và ký hiệu văn bản', 'Người nhập gõ'),
    date: field('Ngày ban hành'),
    organ: field('Cơ quan ban hành'),
    subject: field('Trích yếu nội dung', '', { readOnly: true }),
    note: field('Ghi chú'),
    signer: field('Người ký'),
};
const form = {
    querySelector: () => inputs.type,
    querySelectorAll: () => Object.values(inputs),
};
const elements = new Map();
const getElement = id => {
    if (id === 'dataForm') return form;
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
};

const requests = [];
let respond = null;
let drafts = 0;
const file = { uuid: 'u-1.pdf' };
const sandbox = {
    console,
    URLSearchParams,
    Promise,
    Event: class { constructor(type) { this.type = type; } },
    navigator: { onLine: true },
    currentUser: { username: 'nv1' },
    currentUserCanInput: () => true,
    uploadedFilesQueue: [file],
    iframeCurrentIndex: 0,
    fetch: async () => ({ ok: true }),
    async authFetch(url, options) {
        requests.push({ url, method: options && options.method });
        return respond();
    },
    formatApiErrorDetail: detail => String(detail || ''),
    saveFormDraft() { drafts += 1; },
    document: { readyState: 'complete', getElementById: getElement, addEventListener() {} },
    window: {
        location: { search: '' },
        addEventListener() {},
        setInterval() { return 0; },
        setTimeout,
        clearTimeout,
    },
};
sandbox.window.window = sandbox.window;
sandbox.window.activeTemplateConfig = { name: 'Biểu mẫu văn bản' };
vm.createContext(sandbox);
vm.runInContext(source, sandbox, { filename: 'employee_ocr.js' });

const button = getElement('ocrHeaderButton');
const imageButton = getElement('ocrHeaderImageButton');
const status = getElement('ocrHeaderStatus');

function ok(fields, method = 'tesseract', scores = {}) {
    return { ok: true, json: async () => ({ status: 'ok', data: { method, fields, field_confidence: scores } }) };
}

async function settle() {
    for (let i = 0; i < 50 && button.disabled; i += 1) await new Promise(resolve => setTimeout(resolve, 0));
    await new Promise(resolve => setTimeout(resolve, 0));
}

const FIELDS = {
    typeName: 'Quyết định', code: '125/QĐ-UBND', issuedDate: '15/03/2021',
    organName: 'ỦY BAN NHÂN DÂN TỈNH MẪU', subject: 'Về việc phê duyệt kế hoạch', signer: 'Trần Chí Liêm',
};

withTimeout((async () => {
    assert.equal(button.hidden, false, 'người nhập thấy nút');
    assert.equal(typeof button.listeners.click, 'function');

    // 1. Gợi ý lần đầu: chỉ điền ô trống, không ghi đè ô người đã gõ, bỏ qua ô chỉ đọc.
    respond = () => ok(FIELDS, 'tesseract', { typeName: 88 });
    button.listeners.click();
    await settle();
    assert.deepEqual(requests[0], { url: '/api/files/u-1.pdf/ocr?from_image=false', method: 'POST' });
    assert.equal(inputs.type.value, 'Quyết định');
    assert.equal(inputs.date.value, '15/03/2021');
    assert.equal(inputs.organ.value, 'ỦY BAN NHÂN DÂN TỈNH MẪU');
    assert.equal(inputs.code.value, 'Người nhập gõ', 'không ghi đè chữ người đã nhập');
    assert.equal(inputs.subject.value, '', 'ô chỉ đọc không bị điền');
    assert.equal(inputs.note.value, '', 'ô không khớp nhãn không bị điền');
    assert.equal(inputs.signer.value, 'Trần Chí Liêm', 'OB8: ô Người ký được điền');
    assert.ok(inputs.type.classes.has('border-warning'));
    assert.match(inputs.type.title, /Điểm OCR 88\/100/);
    assert.match(inputs.date.title, /Cần xác nhận/);
    assert.equal(drafts, 1);
    assert.match(status.textContent, /Đã điền 4 ô từ Tesseract tiếng Việt/);
    assert.equal(button.disabled, false);

    // 2. Người nhập sửa ô cơ quan; "Gợi ý lại từ ảnh" chỉ cập nhật ô do OCR vừa điền.
    inputs.organ.value = 'UBND tỉnh Mẫu (đã sửa tay)';
    inputs.organ.listeners.input();
    respond = () => ok({ ...FIELDS, typeName: 'Báo cáo', organName: 'SAI' }, 'tesseract+vietocr');
    imageButton.listeners.click();
    await settle();
    assert.equal(requests[1].url, '/api/files/u-1.pdf/ocr?from_image=true');
    assert.equal(inputs.type.value, 'Báo cáo', 'ô OCR vừa điền được gợi ý lại');
    assert.equal(inputs.organ.value, 'UBND tỉnh Mẫu (đã sửa tay)', 'ô đã sửa tay được giữ');
    assert.equal(inputs.code.value, 'Người nhập gõ');
    assert.match(status.textContent, /từ Tesseract \+ VietOCR/, 'ghi đúng bộ đọc kết hợp');

    // 3. Đổi PDF trong lúc chờ máy chủ: bỏ kết quả, không điền.
    inputs.date.value = '';
    let release;
    respond = () => new Promise(resolve => { release = () => resolve(ok({ ...FIELDS, issuedDate: '01/01/1999' })); });
    button.listeners.click();
    await new Promise(resolve => setTimeout(resolve, 0));
    sandbox.window.EmployeeOcr.selectionStarted(file);
    release();
    await settle();
    assert.equal(inputs.date.value, '', 'kết quả của PDF cũ không được điền');
    assert.match(status.textContent, /PDF đang mở đã thay đổi/);

    // 4. Máy chủ chưa cài OCR: báo lỗi, mở lại nút.
    respond = () => ({ ok: false, json: async () => ({ detail: 'Máy chủ chưa cài bộ nhận dạng OCR' }) });
    button.listeners.click();
    await settle();
    assert.equal(status.textContent, 'Máy chủ chưa cài bộ nhận dạng OCR');
    assert.equal(status.className, 'small text-danger');
    assert.equal(button.disabled, false);
    assert.equal(imageButton.disabled, false);

    // 5. Chưa mở PDF được giao: không gọi máy chủ.
    const before = requests.length;
    sandbox.uploadedFilesQueue = [];
    button.listeners.click();
    await settle();
    assert.equal(requests.length, before);
    assert.match(status.textContent, /Chọn PDF được giao/);

    console.log('Employee OCR header self-check: OK');
})(), 'employee OCR header self-check', 10000).catch(error => {
    console.error(error);
    process.exitCode = 1;
});
