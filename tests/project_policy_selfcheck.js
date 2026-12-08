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
    'organ_code', 'file_notation',
    'fonds_code', 'fonds_name', 'catalog_number',
];
const TEXT_KEYS = ['organ_code', 'file_notation', 'fonds_code', 'fonds_name', 'catalog_number'];

assert.doesNotMatch(source, /innerHTML|insertAdjacentHTML|document\.write/, 'Render with textContent only.');
assert.match(html, /id="projectPolicyModal"/);
assert.match(html, /src="js\/project_policy\.js\?v=[\d.]+"/);
assert.deepEqual(Array.from(html.matchAll(/data-policy-key="([^"]+)"/g), match => match[1]), KEYS);
// U2: nhãn không còn mã QC/BR (mã chuyển xuống dòng chú thích), tiêu đề "Cài đặt dự án".
assert.match(html, /<h6 class="text-primary">Phông lưu trữ<\/h6>/);
assert.match(html, /for="policy-error_threshold_percent">Ngưỡng lỗi của hộp<\/label>/);
assert.match(html, /trả lại cả hộp\. Khác "tỷ lệ lỗi tối đa của biểu mẫu"\. \(QC-08, BR-07\)/);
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
        type: isText ? 'text' : 'number',
        value: '',
        placeholder: key === 'fonds_name' ? '' : (isText ? 'Ví dụ' : ''),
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
        organ_code: null, file_notation: null,
        fonds_code: null, fonds_name: null, catalog_number: null,
    },
    overrides: Object.fromEntries(KEYS.map(key => [key, null])),
    updated_by: null,
};
policy.overrides.organ_code = 'H05.02.02';
policy.overrides.box_deadline_days = 3;
policy.overrides.fonds_code = 'P01';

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
    assert.equal(byKey.error_threshold_percent.value, '');
    assert.equal(byKey.error_threshold_percent.placeholder, 'Mặc định: 5');
    assert.equal(byKey.organ_code.placeholder, 'Ví dụ', 'Text fields keep their example hint.');
    // MB1: ô chữ của phông không có giá trị mặc định QC-01 nên không hiện "Mặc định: (trống)".
    assert.equal(byKey.fonds_name.placeholder, '', 'Phông fields have no QC-01 default hint.');
    assert.equal(byKey.fonds_code.value, 'P01');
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
    byKey.fonds_name.value = ' Bộ Y tế ';
    let payload = sandbox.collectProjectPolicyPayload();
    assert.equal(payload.error_threshold_percent, 'abc', 'Unparsable text goes to the server for a clear error.');
    assert.equal(payload.box_deadline_days, null);
    assert.equal(payload.file_notation, 'HC');
    assert.equal(payload.fonds_name, 'Bộ Y tế');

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
