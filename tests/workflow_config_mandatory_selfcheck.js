// XH7a: Nhập liệu, Check nhập liệu bắt buộc ở mọi dự án: ô tick luôn bật và khóa trong hộp thoại Cấu hình quy trình.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const source = fs.readFileSync('frontend/js/project_workflow.js', 'utf8');
const pick = name => {
    const match = source.match(new RegExp(`function ${name}\\([\\s\\S]*?\\n\\}`));
    assert.ok(match, `không tìm thấy ${name}`);
    return match[0];
};

function fakeElement(tag) {
    return {
        tagName: String(tag).toUpperCase(), className: '', textContent: '', type: '', value: '', id: '', htmlFor: '',
        checked: false, disabled: false, children: [],
        appendChild(child) { this.children.push(child); return child; },
        append(...items) { this.children.push(...items); },
        replaceChildren(...items) { this.children = items; },
    };
}
const all = (node, out = []) => { out.push(node); (node.children || []).forEach(child => all(child, out)); return out; };
const container = fakeElement('div');
const ctx = vm.createContext({
    document: {
        createElement: fakeElement,
        getElementById: id => (id === 'workflowConfigList' ? container : null),
        querySelectorAll: () => all(container).filter(node => node.tagName === 'INPUT' && node.checked),
    },
});
vm.runInContext(`${pick('workflowEnabledKeys')}\n${pick('renderWorkflowConfig')}`, ctx);

(async () => {
    const stage = (key, label, enabled, mandatory) => ({ key, label, enabled, mandatory, member_user_ids: [],
        members_from_project: mandatory });
    // Máy chủ cũ trả enabled=false cho bước bắt buộc: giao diện vẫn bật và khóa.
    await withTimeout(Promise.resolve(ctx.renderWorkflowConfig({ stages: [
        stage('data_entry', 'Nhập liệu', false, true),
        stage('entry_qc', 'Check nhập liệu', true, true),
        stage('normalization', 'Chuẩn hóa', false, false),
        stage('handover', 'Bàn giao', true, false),
    ] })), 'Vẽ cấu hình');
    const inputs = all(container).filter(node => node.tagName === 'INPUT');
    const labels = all(container).filter(node => node.tagName === 'LABEL').map(node => node.textContent);
    assert.deepEqual(inputs.map(input => [input.value, input.checked, input.disabled]), [
        ['data_entry', true, true], ['entry_qc', true, true], ['normalization', false, false], ['handover', true, false],
    ]);
    assert.deepEqual(labels, ['Nhập liệu (bắt buộc)', 'Check nhập liệu (bắt buộc)', 'Chuẩn hóa', 'Bàn giao']);
    // Ô khóa vẫn gửi lên khi lưu.
    assert.deepEqual(Array.from(ctx.workflowEnabledKeys()), ['data_entry', 'entry_qc', 'handover']);
    console.log('Workflow mandatory stages self-check: OK');
})().catch(error => {
    console.error(error);
    process.exit(1);
});
