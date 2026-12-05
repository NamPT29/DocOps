// U5: nút "Nhận dạng" (OCR theo vùng trên trình duyệt) chỉ hiện khi biểu mẫu đã vẽ vùng OCR cho cột.
// Trước đây nút luôn hiện; biểu mẫu chưa vẽ vùng thì bấm vào chỉ báo "Biểu mẫu chưa có vùng OCR".
// "Gợi ý thông tin văn bản" (OCR trên máy chủ) không phụ thuộc vùng nên vẫn hiện.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function withTimeout(promise, message, ms = 1500) {
    let timer;
    return Promise.race([
        promise,
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`Treo: ${message}`)), ms); }),
    ]).finally(() => clearTimeout(timer));
}

const elements = new Map();
function element(id) {
    if (elements.has(id)) return elements.get(id);
    const classes = new Set();
    const node = {
        id, hidden: false, disabled: false, textContent: '', className: '',
        classList: {
            toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)),
            add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
        },
        addEventListener() {},
    };
    elements.set(id, node);
    return node;
}
const listeners = {};
const sandbox = {
    console, URLSearchParams, Date, Promise, Map, Set, Number, Array,
    navigator: { onLine: true },
    currentUser: { username: 'nva' },
    currentUserCanInput: () => true,
    fetch: async () => ({ ok: true }),
    document: {
        readyState: 'loading',
        getElementById: element,
        addEventListener(type, listener) { listeners[type] = listener; },
    },
    window: { location: { search: '' }, addEventListener() {}, setInterval() {} },
};
sandbox.window.window = sandbox.window;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/employee_ocr.js', 'utf8'), sandbox, { filename: 'employee_ocr.js' });

const regionControls = ['ocrStartButton', 'ocrResumeButton', 'ocrPauseButton', 'ocrRetryButton'];
const shown = () => regionControls.map(id => !element(id).classList.contains('d-none'));
const statusShown = () => !element('ocrQueueStatus').hidden;
const configure = config => {
    sandbox.window.activeTemplateConfig = config;
    sandbox.window.EmployeeOcr.formReady();
};

(async () => {
    listeners.DOMContentLoaded();
    await withTimeout(new Promise(resolve => setTimeout(resolve, 0)), 'khởi động');

    // 1. Chưa nạp biểu mẫu: ẩn OCR theo vùng; nút gợi ý OCR máy chủ vẫn hiện.
    assert.deepEqual(shown(), [false, false, false, false]);
    assert.equal(statusShown(), false);
    assert.equal(element('ocrHeaderButton').hidden, false);
    assert.equal(element('ocrHeaderImageButton').hidden, false);

    // 2. Biểu mẫu chưa vẽ vùng (như biểu mẫu demo): vẫn ẩn.
    configure({ ocr_cols: [5, 6] });
    assert.deepEqual(shown(), [false, false, false, false]);
    assert.equal(statusShown(), false);

    // 3. Có vùng nhưng cho cột không bật OCR: không tính.
    configure({ ocr_cols: [5], ocr_regions: [{ col: 7, bbox: [0, 0, 0.5, 0.2] }] });
    assert.deepEqual(shown(), [false, false, false, false]);

    // 4. Đã vẽ vùng cho cột bật OCR: hiện nút và dòng trạng thái.
    configure({ ocr_cols: [5], ocr_regions: [{ col: 5, bbox: [0, 0, 0.5, 0.2] }] });
    assert.deepEqual(shown(), [true, true, true, true]);
    assert.equal(statusShown(), true);

    // 5. Đổi sang dự án dùng biểu mẫu chưa vẽ vùng: ẩn lại.
    configure({});
    assert.deepEqual(shown(), [false, false, false, false]);
    assert.equal(statusShown(), false);

    // 6. Trang kiểm tra (check_id) không chạy OCR dù có vùng.
    sandbox.window.location.search = '?check_id=3';
    configure({ ocr_cols: [5], ocr_regions: [{ col: 5, bbox: [0, 0, 0.5, 0.2] }] });
    assert.deepEqual(shown(), [false, false, false, false]);

    const html = fs.readFileSync('frontend/index.html', 'utf8');
    assert.match(html, /src="js\/employee_ocr\.js\?v=4"/);
    console.log('Employee OCR region toggle self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
