// FR-PRJ-03: project policy dialog (QC-01/02/03/08).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('frontend/js/project_policy.js', 'utf8');
const html = fs.readFileSync('frontend/admin.html', 'utf8');
const management = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const adminPage = fs.readFileSync('frontend/admin-page.js', 'utf8');

const KEYS = [
    'error_threshold_percent', 'box_deadline_days',
    'organ_code', 'file_notation', 'default_year', 'ocr_read_mode',
];
const TEXT_KEYS = ['organ_code', 'file_notation', 'default_year'];

assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|document\.write/, 'Render with textContent only.');
assert.match(html, /id="projectPolicyModal"/);
assert.match(html, /src="js\/project_policy\.js\?v=[\d.]+"/);
assert.deepEqual(Array.from(html.matchAll(/data-policy-key="([^"]+)"/g), match => match[1]), KEYS);
// U2: nhãn không còn mã QC/BR (mã chuyển xuống dòng chú thích), tiêu đề "Cài đặt dự án".
// MG1: bỏ mục Phông lưu trữ (đóng gói không dùng phông).
assert.doesNotMatch(html, /Phông lưu trữ|data-policy-key="fonds_/);
// PL1: ngưỡng lỗi và hạn giữ tính theo bộ hồ sơ (Check nhập theo bộ, giao việc theo bộ), không còn chữ "hộp".
assert.match(html, /for="policy-error_threshold_percent">Ngưỡng lỗi của bộ hồ sơ<\/label>/);
assert.match(html, /for="policy-box_deadline_days">Hạn giữ bộ hồ sơ<\/label>/);
assert.doesNotMatch(html, /Ngưỡng lỗi của hộp|Hạn xử lý hộp|trả lại cả hộp/);
// SN8: Năm của hồ sơ, dùng khi thư mục không có thư mục Năm.
assert.match(html, /for="policy-default_year">Năm của hồ sơ \(tùy chọn\)<\/label>/);
assert.match(html, /id="policy-default_year" data-policy-key="default_year" maxlength="4" inputmode="numeric" placeholder="Ví dụ: 2005"/);
// OB5: cách đọc OCR gợi ý; để trống = mặc định ưu tiên lớp chữ PDF, admin chọn luôn đọc ảnh.
assert.match(html, /<select class="form-select" id="policy-ocr_read_mode" data-policy-key="ocr_read_mode">\s*<option value="">Mặc định: ưu tiên lớp chữ PDF<\/option>\s*<option value="text_layer">[^<]+<\/option>\s*<option value="image">Luôn đọc ảnh<\/option>/);
assert.match(html, /<b>Ưu tiên lớp chữ PDF<\/b>: nhanh[\s\S]*?<b>Luôn đọc ảnh<\/b>: chính xác hơn với số, ngày viết tay/);
assert.match(html, /bộ không đạt, người nhập xem lại và xác nhận\. Khác "tỷ lệ lỗi tối đa của biểu mẫu"\. \(QC-08, BR-07\)/);
assert.doesNotMatch(html, /<h6 class="text-primary">[^<]*\(QC-|<label[^>]*>[^<]*\((QC|BR)-/);
assert.match(html, /Cài đặt dự án: <span id="projectPolicyModalTitle">/);
// Check nhập vòng 2 đã bỏ (TG18): không còn ô tỷ lệ lấy mẫu và bật/tắt vòng 2.
assert.doesNotMatch(html, /sample_rate_percent|entry_qc_round2_enabled|vòng 2/i);
assert.doesNotMatch(source, /policyType === 'bool'/);
// QC-01 v0.3.1: hệ số đơn giá (QC-07/09) không còn trong chính sách dự án (chi trả tính ngoài phần mềm).
assert.doesNotMatch(html, /_factor|Hệ số đơn giá/);
assert.match(html, /data-admin-action="save-project-policy"/);
assert.match(html, /data-admin-action="reset-project-policy"/);
assert.match(adminPage, /'save-project-policy': \(\) => saveProjectPolicy\(\)/);
assert.match(adminPage, /'reset-project-policy': \(\) => resetProjectPolicyDefaults\(\)/);
// QC-01 v0.4.2: bỏ Khối Đảng, chỉ còn chuẩn xuất Khối Nhà nước nên không còn mục chọn Chuẩn xuất.
assert.doesNotMatch(html, /export_profile|Chuẩn xuất dữ liệu|DANG-HD40|Khối Đảng/);
assert.doesNotMatch(source, /export_profile|SELECT/);
assert.match(management, /label: 'Cài đặt dự án',[\s\S]*?openProjectPolicy\(project\.id\)/);

function field(key) {
    const isText = TEXT_KEYS.includes(key);
    return {
        dataset: { policyKey: key },
        tagName: 'INPUT',
        type: key === 'ocr_read_mode' ? 'select-one' : (isText ? 'text' : 'number'),
        value: '',
        placeholder: isText ? 'Ví dụ' : '',
    };
}

const fields = KEYS.map(field);
const byKey = Object.fromEntries(fields.map(item => [item.dataset.policyKey, item]));
const elements = {
    projectPolicyStatus: { textContent: '' },
    projectPolicyQcVersion: { textContent: '' },
    projectPolicyModalTitle: { textContent: '' },
    projectPolicyModal: {},
    saveProjectPolicyButton: { disabled: false },
    'project-settings-policy-tab': { id: 'project-settings-policy-tab' },
    'project-settings-members-tab': { id: 'project-settings-members-tab' },
};
const calls = [];
const policy = {
    qc_version: 'QC-01 v0.4.2',
    defaults: {
        error_threshold_percent: 5, box_deadline_days: 2,
        organ_code: null, file_notation: null, default_year: null, ocr_read_mode: 'text_layer',
    },
    overrides: Object.fromEntries(KEYS.map(key => [key, null])),
    updated_by: null,
};
policy.overrides.organ_code = 'H05.02.02';
policy.overrides.box_deadline_days = 3;
policy.overrides.ocr_read_mode = 'image';


const alerts = [];
let confirmAnswer = true;
const confirms = [];
const sandbox = {
    console,
    alert(message) { alerts.push(message); },
    confirm(message) { confirms.push(message); return confirmAnswer; },
    projectManagementProjects: [{ id: 7, name: 'Bộ Y tế' }],
    bootstrap: {
        Modal: { getOrCreateInstance: () => ({ show() { calls.push('show'); } }) },
        Tab: { getOrCreateInstance: button => ({ show() { calls.push(`tab:${button.id}`); } }) },
    },
    fillProjectMembersEditor: project => calls.push(`members:${project.id}`),
    document: {
        querySelectorAll: () => fields,
        getElementById: id => elements[id] || null,
    },
    async apiCall(url, options = {}) {
        calls.push({ url, method: options.method || 'GET', body: options.body });
        if (url.endsWith('/template-refresh')) return { data: { added_fields: ['Thời hạn bảo quản'] } };
        return { data: policy };
    },
};
vm.createContext(sandbox);
vm.runInContext(source, sandbox);

(async () => {
    await sandbox.openProjectPolicy(7);
    assert.equal(elements.projectPolicyModalTitle.textContent, 'Bộ Y tế');
    assert.equal(elements.projectPolicyQcVersion.textContent, 'QC-01 v0.4.2');
    // Stored values fill the inputs; empty ones show the QC-01 default as a hint.
    assert.equal(byKey.organ_code.value, 'H05.02.02');
    assert.equal(byKey.box_deadline_days.value, '3');
    assert.equal(byKey.ocr_read_mode.value, 'image', 'Dự án đã chọn luôn đọc ảnh thì ô chọn hiện đúng.');
    assert.equal(byKey.error_threshold_percent.value, '');
    assert.equal(byKey.error_threshold_percent.placeholder, 'Mặc định: 5');
    assert.equal(byKey.organ_code.placeholder, 'Ví dụ', 'Text fields keep their example hint.');

    assert.match(elements.projectPolicyStatus.textContent, /mặc định/);
    // V2: hộp thoại có 2 tab; mặc định tab Mã cơ quan, danh sách người tham gia được vẽ sẵn.
    const steps = () => calls.filter(call => typeof call === 'string');
    assert.deepEqual(steps(), ['members:7', 'tab:project-settings-policy-tab', 'show']);
    calls.length = 0;
    await sandbox.openProjectPolicy(7, 'members');
    assert.deepEqual(steps(), ['members:7', 'tab:project-settings-members-tab', 'show']);

    // Empty fields are sent as null (= follow QC-01); numbers as numbers.
    byKey.error_threshold_percent.value = 'abc';
    byKey.box_deadline_days.value = '';
    byKey.file_notation.value = '  HC ';
    byKey.default_year.value = ' 2005 ';

    let payload = sandbox.collectProjectPolicyPayload();
    assert.equal(payload.error_threshold_percent, 'abc', 'Unparsable text goes to the server for a clear error.');
    assert.equal(payload.box_deadline_days, null);
    assert.equal(payload.file_notation, 'HC');
    assert.equal(payload.default_year, '2005', 'Năm gửi dạng chữ, máy chủ kiểm và đổi sang số.');
    assert.equal(payload.ocr_read_mode, 'image', 'Ô chọn cách đọc OCR gửi nguyên giá trị.');
    byKey.ocr_read_mode.value = '';
    assert.equal(sandbox.collectProjectPolicyPayload().ocr_read_mode, null, 'Để trống = theo mặc định.');


    byKey.error_threshold_percent.value = '4.5';
    payload = sandbox.collectProjectPolicyPayload();
    assert.equal(payload.error_threshold_percent, 4.5);
    await sandbox.saveProjectPolicy();
    const put = calls.find(call => call.method === 'PUT');
    assert.equal(put.url, '/api/projects/7/policy');
    assert.deepEqual(Object.keys(JSON.parse(put.body)), KEYS);
    assert.equal(elements.saveProjectPolicyButton.disabled, false);

    sandbox.resetProjectPolicyDefaults();
    assert.ok(fields.every(item => item.value === ''));
    assert.match(elements.projectPolicyStatus.textContent, /Lưu cài đặt/);

    // MB2: Cập nhật biểu mẫu hỏi xác nhận; không đồng ý thì không gọi máy chủ.
    calls.length = 0;
    confirmAnswer = false;
    assert.equal(await sandbox.refreshProjectTemplate({ id: 7, name: 'Bộ Y tế' }), false);
    assert.equal(calls.length, 0);
    assert.match(confirms.pop(), /^Cập nhật biểu mẫu cho dự án “Bộ Y tế”\?[\s\S]*thêm ở cuối/);
    confirmAnswer = true;
    assert.equal(await sandbox.refreshProjectTemplate({ id: 7, name: 'Bộ Y tế' }), true);
    assert.deepEqual(calls.map(call => [call.url, call.method]), [['/api/projects/7/template-refresh', 'POST']]);
    assert.equal(alerts.pop(), 'Đã cập nhật biểu mẫu cho dự án “Bộ Y tế”. Cột mới: Thời hạn bảo quản.');

    console.log('Project policy self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
