// Quét OCR cả dự án (DEMO-OCR): xác nhận, theo dõi tiến độ tới khi xong, nối lại lượt đang chạy, nút Dừng, lỗi.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const el = tag => ({
    tag, textContent: '', className: '', children: [], listeners: {},
    classList: { removed: [], remove(name) { this.removed.push(name); } },
    addEventListener(name, fn) { this.listeners[name] = fn; },
    replaceChildren(...items) { this.children = items; frames.push(items.map(item => item.textContent).join(' | ')); },
});
const frames = [];
const panel = el('div');
let scrolled = 0;
panel.scrollIntoView = () => { scrolled += 1; };
let requests = [];
let replies = [];
let alerts = [];
let questions = [];
let answer = true;
const reply = (data, status = 200) => ({
    ok: status < 300, status, json: async () => (status < 300 ? { status: 'ok', data } : { detail: data }),
});
const page = {
    console, setTimeout, clearTimeout,
    document: { getElementById: id => (id === 'projectOcrScanPanel' ? panel : null), createElement: el },
    async authFetch(url, options = {}) {
        requests.push(`${options.method || 'GET'} ${url}`);
        return replies.shift();
    },
    formatApiErrorDetail: detail => String(detail),
    alert: message => alerts.push(message),
    confirm: message => { questions.push(message); return answer; },
};
vm.createContext(page);
vm.runInContext(fs.readFileSync('frontend/js/project_ocr_scan.js', 'utf8'), page);
const project = { id: 7, name: '<b>Bộ</b>' };
const url = '/api/projects/7/ocr-scan';
const start = () => withTimeout(page.startProjectOcrScan(project, { pollMs: 0 }), 'quét OCR');
const find = tag => panel.children.find(item => item.tag === tag);

(async () => {
    // Hỏi trước, gửi POST, theo dõi tới khi xong.
    const running = { state: 'running', message: 'Đang quét', files_total: 10, files_done: 4, files_read: 4, error_count: 1, elapsed_seconds: 8 };
    replies = [reply({ state: 'none' }), reply({ state: 'queued', message: 'Đang chuẩn bị', files_total: 10 }), reply(running),
        reply({ ...running, state: 'done', message: 'Đã quét xong.', files_done: 10, files_read: 9, elapsed_seconds: 20, errors: ['A/2.pdf'] })];
    assert.equal((await start()).state, 'done');
    assert.deepEqual(requests, [`GET ${url}`, `POST ${url}`, `GET ${url}`, `GET ${url}`]);
    assert.match(questions[0], /chưa tạo bản nhập nào/);
    assert(frames.some(text => text.includes('4/10 PDF · 1 lỗi · đã chạy 8 giây · còn khoảng 12 giây')), frames.join('\n'));
    assert.equal(panel.children[0].textContent, 'Quét OCR “<b>Bộ</b>”: Đã quét xong.', 'tên dự án hiện bằng textContent');
    assert.deepEqual([find('progress').value, find('progress').max], [10, 10]);
    assert(panel.children.some(item => item.textContent === 'Không đọc được: A/2.pdf'));
    assert(panel.children.some(item => item.textContent.includes('vẫn phải soát ô viền vàng')));
    assert(!find('button'), 'xong thì không còn nút Dừng');
    assert(!panel.children[2].textContent.includes('còn khoảng'));
    assert(panel.classList.removed.includes('d-none'));
    assert.equal(scrolled, 1, 'cuộn tới khung tiến độ đúng một lần');
    assert(page.ocrScanText({ files_total: 5, files_done: 5, files_assigned: 2 }).includes('2 bỏ qua vì vừa giao cho nhân viên'));

    // Đang có lượt quét: theo dõi tiếp, không hỏi, không gửi POST; nút Dừng gửi DELETE.
    requests = []; questions = [];
    let release;
    replies = [reply(running), new Promise(resolve => { release = resolve; })];
    const pending = start();
    await withTimeout(new Promise(resolve => setTimeout(resolve, 5)), 'chờ khung tiến độ');
    const stop = find('button');
    assert.equal(stop.textContent, 'Dừng quét');
    replies.push(reply(running));
    stop.listeners.click();
    assert.equal(stop.disabled, true);
    release(reply({ ...running, state: 'stopped', message: 'Đã dừng theo yêu cầu.' }));
    assert.equal((await pending).state, 'stopped');
    assert.equal(questions.length, 0);
    assert(requests.includes(`DELETE ${url}`) && !requests.includes(`POST ${url}`));

    // Bấm Hủy: không gửi POST. Máy chủ từ chối: báo đúng lý do.
    requests = []; answer = false; replies = [reply({ state: 'done' })];
    assert.equal(await start(), null);
    assert.deepEqual(requests, [`GET ${url}`]);
    answer = true; replies = [reply({ state: 'none' }), reply('Dự án đã hết hồ sơ để quét.', 409)];
    assert.equal(await start(), null);
    replies = [reply('Mất kết nối', 500)];
    assert.equal(await start(), null);
    assert.deepEqual(alerts, ['Dự án đã hết hồ sơ để quét.', 'Lỗi quét OCR: Mất kết nối'], 'hết hồ sơ là thông báo, không phải lỗi');

    // Trang quản trị có khung và nạp đúng file.
    const html = fs.readFileSync('frontend/admin.html', 'utf8');
    assert.match(html, /id="projectOcrScanPanel" class="[^"]*d-none"/);
    assert(html.includes('js/project_ocr_scan.js?v=1.01'));
    assert.equal(page.ocrScanDuration(5400), '1 giờ 30 phút');
    console.log('Project OCR scan self-check: OK');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
