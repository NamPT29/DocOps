// "Gợi ý cả hồ sơ" (lát OCR-HS, người dùng chọn cách A 06/12/2026): một lần bấm quét trước mọi PDF chưa nhập
// trong thư mục hồ sơ đang mở, mỗi lần một PDF; kết quả nằm chờ trong hàng chờ (localStorage) và chỉ điền
// ô trống, viền vàng khi PDF đó được mở; không tự lưu nháp thay người nhập, không ghi đè chữ người đã gõ.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const source = fs.readFileSync('frontend/js/employee_ocr.js', 'utf8');
assert.match(html, /id="ocrHeaderButton"[^\n]*\n[^\n]*id="ocrDossierButton"[^>]*>Gợi ý cả hồ sơ</, 'nút nằm ngay dưới "Gợi ý thông tin văn bản"');
assert.match(html, /js\/employee_ocr\.js\?v=7"/);
assert.doesNotMatch(source, /innerHTML/);

function element(id) {
    return {
        id, hidden: false, disabled: false, textContent: '', className: '', title: '', children: [],
        classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
        listeners: {},
        addEventListener(type, listener) { this.listeners[type] = listener; },
        appendChild(child) { this.children.push(child); },
        setAttribute(name, value) { this[name] = value; },
    };
}

function field(label, value = '') {
    const classes = new Set();
    return {
        dataset: { fieldLabel: label }, value, readOnly: false, disabled: false, title: '', classes,
        classList: { add: name => classes.add(name), remove: name => classes.delete(name) },
        listeners: {},
        addEventListener(type, listener) { this.listeners[type] = listener; },
        dispatchEvent() { return true; },
        removeAttribute(name) { this[name] = ''; },
        closest() { return null; },
        scrollIntoView() {},
    };
}

let inputs;
function newForm(values = {}) {
    inputs = {
        organ: field('Tên cơ quan, tổ chức ban hành văn bản', values.organ || ''),
        number: field('Số của văn bản', values.number || ''),
        type: field('Thể loại văn bản', values.type || ''),
        signer: field('Người ký', values.signer || ''),
    };
}
newForm();
const form = { querySelector: () => inputs.organ, querySelectorAll: () => Object.values(inputs) };
const elements = new Map();
const getElement = id => {
    if (id === 'dataForm') return form;
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
};

const store = new Map();
const requests = [];
let active = 0;
let maxActive = 0;
let respond = null;
let drafts = 0;
let queueSaves = 0;
const sandbox = {
    console, URLSearchParams, Promise,
    Event: class { constructor(type) { this.type = type; } },
    navigator: { onLine: true },
    currentUser: { username: 'nv1' },
    currentUserCanInput: () => true,
    uploadedFilesQueue: [],
    iframeCurrentIndex: 0,
    activeQueueFolderKey: null,
    getQueueFolderKey: file => file.folder || null,
    isQueueFileCompleted: file => file.completed === true,
    getQueueDocumentName: file => file.name,
    renderFileQueue() {},
    saveQueueState() {
        queueSaves += 1;
        store.set('pdfQueue_nv1', JSON.stringify(sandbox.uploadedFilesQueue));
    },
    localStorage: { getItem: key => (store.has(key) ? store.get(key) : null), setItem: (key, value) => store.set(key, value) },
    fetch: async () => ({ ok: true }),
    async authFetch(url, options) {
        requests.push({ url, method: options && options.method });
        active += 1;
        maxActive = Math.max(maxActive, active);
        try { return await respond(url); } finally { active -= 1; }
    },
    formatApiErrorDetail: detail => String(detail || ''),
    saveFormDraft() { drafts += 1; },
    document: {
        readyState: 'complete', getElementById: getElement, addEventListener() {},
        createElement: tag => element(tag),
    },
    window: { location: { search: '' }, addEventListener() {}, setInterval() { return 0; }, setTimeout, clearTimeout },
};
sandbox.window.window = sandbox.window;
sandbox.window.activeTemplateConfig = { name: 'Biểu mẫu văn bản' };
vm.createContext(sandbox);
vm.runInContext(source, sandbox, { filename: 'employee_ocr.js' });
const ocr = sandbox.window.EmployeeOcr;

const dossier = getElement('ocrDossierButton');
const single = getElement('ocrHeaderButton');
const status = getElement('ocrHeaderStatus');
const FIELDS = name => ({ organName: 'SỞ NỘI VỤ', codeNumber: name, typeName: 'Kế hoạch', code: '', issuedDate: '', subject: '' });
const ok = (fields, method = 'tesseract') => ({ ok: true, status: 200, json: async () => ({ status: 'ok', data: { method, fields, field_confidence: { organName: 90 } } }) });
const fail = (code, detail) => ({ ok: false, status: code, json: async () => ({ detail }) });
const uuidOf = url => decodeURIComponent(url.split('/')[3]);
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
async function settle() {
    for (let i = 0; i < 200 && ocr.state.dossierRunning; i += 1) await tick();
    await tick();
}
function queue(files, selected = 0) {
    sandbox.uploadedFilesQueue = files;
    sandbox.iframeCurrentIndex = selected;
    requests.length = 0;
    store.clear();
}

withTimeout((async () => {
    assert.equal(dossier.hidden, false, 'người nhập thấy nút');
    assert.equal(typeof dossier.listeners.click, 'function');

    // 1. Quét đúng PDF chưa nhập của thư mục hồ sơ đang mở, lần lượt từng PDF.
    const a1 = { uuid: 'a1.pdf', name: '01.pdf', folder: 'HS-07' };
    const a2 = { uuid: 'a2.pdf', name: '02.pdf', folder: 'HS-07' };
    const a3 = { uuid: 'a3.pdf', name: '03.pdf', folder: 'HS-07', completed: true };
    const b1 = { uuid: 'b1.pdf', name: '01.pdf', folder: 'HS-08' };
    queue([a1, a2, a3, b1]);
    respond = async url => { await tick(); return ok(FIELDS(uuidOf(url).slice(0, 2))); };
    dossier.listeners.click();
    await tick();
    assert.equal(dossier.textContent, 'Dừng quét', 'đang quét thì nút thành Dừng quét');
    assert.equal(single.disabled, true, 'khóa nút gợi ý từng PDF trong lúc quét');
    await settle();
    assert.deepEqual(requests.map(r => [r.url, r.method]), [
        ['/api/files/a1.pdf/ocr?from_image=false', 'POST'],
        ['/api/files/a2.pdf/ocr?from_image=false', 'POST'],
    ], 'bỏ PDF đã nhập và PDF của hồ sơ khác');
    assert.equal(maxActive, 1, 'mỗi lần chỉ một yêu cầu OCR');
    assert.equal(dossier.textContent, 'Gợi ý cả hồ sơ');
    assert.equal(single.disabled, false);
    assert.match(status.textContent, /^Đã quét 2\/2 PDF\. Mở từng PDF \(có bóng đèn\)/);
    assert.equal(status.className, 'small text-success');

    // 2. PDF đang mở được điền ngay (ô trống, viền vàng); PDF khác chờ tới khi mở. Không ô nào ngoài 6 ô OCR.
    assert.equal(inputs.organ.value, 'SỞ NỘI VỤ');
    assert.equal(inputs.number.value, 'a1');
    assert.ok(inputs.organ.classes.has('border-warning'));
    assert.match(inputs.organ.title, /Điểm OCR 90\/100/);
    assert.equal(inputs.signer.value, '', 'Người ký không có trong OCR đầu trang');
    assert.equal(a1.header_ocr.applied, true);
    assert.equal(a2.header_ocr.applied, false);
    assert.equal(a2.header_ocr.uuid, 'a2.pdf');
    assert.equal(a3.header_ocr, undefined);
    assert.equal(drafts, 1, 'chỉ lưu nháp cục bộ của PDF đang mở (như gợi ý từng PDF), không gửi lên máy chủ');
    assert.ok(queueSaves >= 2, 'kết quả quét được ghi vào hàng chờ');

    // 3. Danh sách tệp: bóng đèn "Có gợi ý" cho PDF đã quét mà chưa mở; không có cho PDF đã điền hoặc đã nhập.
    const rowA2 = element('button');
    ocr.appendStatus(rowA2, a2);
    assert.deepEqual(rowA2.children.map(c => [c.className, c['aria-label']]), [['fas fa-lightbulb text-warning ms-2', 'Có gợi ý']]);
    assert.match(rowA2.children[0].title, /Có gợi ý: mở PDF/);
    const rowA1 = element('button');
    ocr.appendStatus(rowA1, a1);
    assert.equal(rowA1.children.length, 0);

    // 4. Tải lại trang: hàng chờ mới từ máy chủ không có kết quả quét; lấy lại từ localStorage, mở PDF thì điền,
    //    giữ chữ người đã gõ; mở lại lần nữa không điền lại ô người nhập đã xóa.
    const freshA2 = { uuid: 'a2.pdf', name: '02.pdf', folder: 'HS-07' };
    sandbox.uploadedFilesQueue = [a1, freshA2, a3, b1];
    sandbox.iframeCurrentIndex = 1;
    newForm({ type: 'Người nhập gõ' });
    await ocr.selected(freshA2);
    assert.equal(freshA2.header_ocr.uuid, 'a2.pdf', 'kết quả quét qua được lần tải lại');
    assert.equal(inputs.number.value, 'a2');
    assert.equal(inputs.type.value, 'Người nhập gõ', 'không ghi đè chữ người đã gõ');
    assert.match(status.textContent, /Đã điền 2 ô từ gợi ý cả hồ sơ \(Tesseract tiếng Việt\)/);
    assert.equal(freshA2.header_ocr.applied, true);
    inputs.number.value = '';
    ocr.formReady();
    await ocr.selected(freshA2);
    assert.equal(inputs.number.value, '', 'gợi ý chỉ điền một lần');

    // 5. Bấm lại khi mọi PDF đã có gợi ý hoặc đã nhập: không gọi máy chủ.
    requests.length = 0;
    dossier.listeners.click();
    await settle();
    assert.equal(requests.length, 0);
    assert.match(status.textContent, /đã nhập hoặc đã có gợi ý/);

    // 5b. Quét xong rồi người nhập lưu PDF đó (đã nhập): mở lại không điền gợi ý vào bản đã lưu.
    const saved = { uuid: 's1.pdf', name: '01.pdf', folder: 'HS-13', completed: true, header_ocr: { uuid: 's1.pdf', fields: FIELDS('s1'), applied: false } };
    queue([saved]);
    newForm();
    await ocr.selected(saved);
    ocr.formReady();
    assert.equal(inputs.number.value, '', 'PDF đã nhập không bị điền gợi ý');
    const rowSaved = element('button');
    ocr.appendStatus(rowSaved, saved);
    assert.equal(rowSaved.children.length, 0, 'PDF đã nhập không có bóng đèn Có gợi ý');

    // 6. PDF đổi nội dung (mã tệp khác): gợi ý cũ không dùng, được quét lại.
    const changed = { uuid: 'c1-new.pdf', name: '01.pdf', folder: 'HS-09', header_ocr: { uuid: 'c1-old.pdf', fields: FIELDS('cu'), applied: false } };
    queue([changed]);
    newForm();
    await ocr.selected(changed);
    assert.equal(inputs.number.value, '', 'không điền gợi ý của bản PDF cũ');
    respond = async () => ok(FIELDS('mo'));
    dossier.listeners.click();
    await settle();
    assert.deepEqual(requests.map(r => r.url), ['/api/files/c1-new.pdf/ocr?from_image=false']);
    assert.equal(inputs.number.value, 'mo');

    // 7. Bấm "Dừng quét": dừng sau PDF đang đọc.
    const d = [1, 2, 3].map(n => ({ uuid: `d${n}.pdf`, name: `0${n}.pdf`, folder: 'HS-10' }));
    queue(d);
    newForm();
    let release;
    respond = () => new Promise(resolve => { release = () => resolve(ok(FIELDS('d1'))); });
    dossier.listeners.click();
    await tick();
    dossier.listeners.click();
    assert.match(status.textContent, /Sẽ dừng sau PDF đang quét/);
    release();
    await settle();
    assert.equal(requests.length, 1, 'không quét tiếp sau khi dừng');
    assert.equal(d[0].header_ocr.uuid, 'd1.pdf', 'PDF đang đọc vẫn giữ kết quả');
    assert.equal(d[1].header_ocr, undefined);
    assert.match(status.textContent, /Đã quét 1\/3 .*Đã dừng theo yêu cầu/);
    assert.equal(status.className, 'small text-warning');

    // 8. Một PDF lỗi: ghi tên và lý do, quét tiếp PDF sau.
    const e = [1, 2].map(n => ({ uuid: `e${n}.pdf`, name: `0${n}.pdf`, folder: 'HS-11' }));
    queue(e, 1);
    respond = async url => (url.includes('e1.pdf') ? fail(422, 'Không đọc được trang đầu của PDF') : ok(FIELDS('e2')));
    dossier.listeners.click();
    await settle();
    assert.equal(requests.length, 2);
    assert.equal(e[0].header_ocr, undefined);
    assert.equal(e[1].header_ocr.uuid, 'e2.pdf');
    assert.match(status.textContent, /Đã quét 1\/2 .*Không đọc được: 01\.pdf \(Không đọc được trang đầu của PDF\)/);

    // 9. Máy chủ chưa cài OCR (503) hoặc chạm giới hạn (429): dừng ngay, không gọi tiếp.
    const f = [1, 2, 3].map(n => ({ uuid: `f${n}.pdf`, name: `0${n}.pdf`, folder: 'HS-12' }));
    queue(f);
    respond = async () => fail(503, 'Máy chủ chưa cài bộ nhận dạng OCR');
    dossier.listeners.click();
    await settle();
    assert.equal(requests.length, 1);
    assert.match(status.textContent, /Đã quét 0\/3 .*Dừng: Máy chủ chưa cài bộ nhận dạng OCR/);
    assert.equal(status.className, 'small text-danger');

    // 10. Chưa mở thư mục hồ sơ nào: không gọi máy chủ.
    queue([], -1);
    sandbox.activeQueueFolderKey = null;
    dossier.listeners.click();
    await settle();
    assert.equal(requests.length, 0);
    assert.match(status.textContent, /Mở một thư mục hồ sơ trước/);

    // DEMO-OCR2: bộ vừa nhận có sẵn kết quả Admin quét trước: PDF đang mở điền ngay, PDF khác có bóng đèn, không gọi OCR.
    newForm({ number: 'người gõ' });
    const p1 = { uuid: 'p1.pdf', name: '1.pdf', folder: 'HS-09' };
    const p2 = { uuid: 'p2.pdf', name: '2.pdf', folder: 'HS-09' };
    const p3 = { uuid: 'p3.pdf', name: '3.pdf', folder: 'HS-09' };
    const p4 = { uuid: 'p4.pdf', name: '4.pdf', folder: 'HS-09', completed: true };
    queue([p1, p2, p3, p4]);
    sandbox.window.activeProjectId = 7;
    const scanned = uuid => [uuid, { method: 'tesseract+vietocr', fields: FIELDS(uuid), field_confidence: {} }];
    const body = { files_total: 3, suggestions: Object.fromEntries(['p1.pdf', 'p2.pdf', 'p4.pdf'].map(scanned)) };
    respond = async () => ({ ok: true, status: 200, json: async () => ({ status: 'ok', data: body }) });
    assert.equal(await ocr.loadProjectScan(7), true);
    assert.deepEqual(requests.map(r => r.url), ['/api/projects/7/ocr-scan/suggestions']);
    assert.equal(inputs.organ.value, 'SỞ NỘI VỤ');
    assert.equal(inputs.number.value, 'người gõ', 'không ghi đè chữ người đã gõ');
    assert.ok(inputs.organ.classes.has('border-warning'));
    assert.match(status.textContent, /^Đã điền 2 ô từ kết quả Admin quét trước \(Tesseract \+ VietOCR\)/);
    assert.deepEqual([p1, p2, p3, p4].map(f => f.header_ocr && f.header_ocr.applied), [true, false, undefined, undefined]);
    // Làm mới: PDF đã điền giữ nguyên; báo còn bao nhiêu PDF chưa quét. Dự án khác đang mở, 403, mất mạng: bỏ qua.
    assert.equal(await ocr.loadProjectScan(7), true);
    assert.equal(p1.header_ocr.applied, true);
    assert.equal(status.textContent, 'Có sẵn gợi ý cho 1 PDF (có bóng đèn).');
    body.suggestions = Object.fromEntries([scanned('p2.pdf')]);
    await ocr.loadProjectScan(7);
    assert.match(status.textContent, /Còn 2 PDF chưa quét: bấm “Gợi ý cả hồ sơ”/);
    newForm({});
    sandbox.iframeCurrentIndex = 1;
    await ocr.loadProjectScan(7);
    assert.match(status.textContent, /^Đã điền \d ô từ kết quả Admin quét trước .* Còn 2 PDF chưa quét/, 'vừa điền vừa nhắc phần chưa quét');
    p2.header_ocr = undefined;
    sandbox.window.activeProjectId = 8;
    assert.equal(await ocr.loadProjectScan(7), false);
    respond = async () => fail(403, 'Không có quyền');
    assert.equal(await ocr.loadProjectScan(8), false);
    respond = async () => { throw new Error('mất mạng'); };
    assert.equal(await ocr.loadProjectScan(8), false);
    assert.equal(p2.header_ocr, undefined);
    newForm({});
    console.log('Employee OCR dossier self-check: OK');
})(), 'employee OCR dossier self-check', 10000).catch(error => {
    console.error(error);
    process.exitCode = 1;
});
