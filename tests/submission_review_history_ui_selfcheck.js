const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const css = fs.readFileSync('frontend/css/windows-ui.css', 'utf8');
const rendererSource = fs.readFileSync('frontend/js/form_renderer.js', 'utf8');
const submissionSource = fs.readFileSync('frontend/js/submission.js', 'utf8');

assert(html.includes('id="submissionUnreadBadge"'));
assert(html.includes('id="submissionQualityLegend"'));
assert(!/id="submissionUnreadBadge"[^>]+onclick=/i.test(html));
assert(css.includes('.review-history-changed-field .form-control'));
assert(css.includes('border-color: #d68b95'));
assert(css.includes('.review-history-corrected-field .form-control'));
assert(css.includes('border-color: #9bc6ad'));
// XH6d (D14): gạch ngang giá trị người nhập, tô sáng giá trị người kiểm sửa; chú thích có giải thích.
assert(/\.review-history-diff \.review-history-entered \{[^}]*text-decoration: line-through/.test(css));
assert(/\.review-history-diff \.review-history-reviewed \{[^}]*background-color: #fff3a3/.test(css));
assert(/id="submissionQualityLegend"[\s\S]*?<del>bạn nhập<\/del> → <mark>người kiểm sửa<\/mark>[\s\S]*?<\/div>/.test(html));
assert(!/function renderReviewedValueDiffs[\s\S]*?innerHTML[\s\S]*?\n\}/.test(rendererSource.match(/function renderReviewedValueDiffs[\s\S]*?\n\}/)[0]),
    'Hiện bằng textContent');
assert(submissionSource.includes('response.unread_review_count'));
assert(submissionSource.includes('/input-confirmation'));
assert(submissionSource.includes("window.addEventListener('load'"));

function classList(initial = []) {
    const values = new Set(initial);
    return {
        add(...names) { names.forEach(name => values.add(name)); },
        remove(...names) { names.forEach(name => values.delete(name)); },
        toggle(name, force) {
            if (force === true) values.add(name);
            else if (force === false) values.delete(name);
            else if (values.has(name)) values.delete(name);
            else values.add(name);
        },
        contains(name) { return values.has(name); },
    };
}

function fakeNode(tag) {
    return {
        tagName: String(tag).toUpperCase(), className: '', textContent: '', children: [], parent: null,
        classList: classList(),
        appendChild(child) { child.parent = this; this.children.push(child); return child; },
        remove() { if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); },
    };
}
const redGroup = fakeNode('div');
const greenGroup = fakeNode('div');
const otherGroup = fakeNode('div');
const diffNodes = () => [redGroup, greenGroup, otherGroup].flatMap(group =>
    group.children.filter(child => child.className.includes('review-history-diff')));
const legend = { classList: classList(['d-none']) };
const rendererSandbox = {
    console,
    currentUser: { id: 2 },
    localStorage: { getItem() { return null; }, removeItem() {} },
    window: { activeTemplateId: 1 },
    document: {
        createElement: fakeNode,
        querySelectorAll(selector) {
            if (selector.includes('review-history-diff')) return diffNodes();
            return selector.includes('review-history-') ? [redGroup, greenGroup] : [];
        },
        getElementById(id) {
            if (id === 'col_0') return { closest: () => redGroup };
            if (id === 'col_1') return { closest: () => greenGroup };
            if (id === 'col_2') return { closest: () => otherGroup };
            if (id === 'submissionQualityLegend') return legend;
            return null;
        },
    },
};
vm.createContext(rendererSandbox);
vm.runInContext(rendererSource, rendererSandbox);
rendererSandbox.applySubmissionQualityFieldStyles({
    reviewed_changes: ['col_0', 'col_1'],
    corrected_fields: ['col_1'],
});
assert(redGroup.classList.contains('review-history-changed-field'));
assert(!greenGroup.classList.contains('review-history-changed-field'));
assert(greenGroup.classList.contains('review-history-corrected-field'));
assert(!legend.classList.contains('d-none'));
assert.deepEqual(diffNodes(), [], 'Máy chủ cũ không gửi reviewed_values: không vẽ dòng nào');

// XH6d: mỗi ô người kiểm đã sửa có một dòng dưới ô: giá trị bạn nhập gạch ngang -> giá trị người kiểm sửa tô sáng.
const QUALITY = {
    reviewed_changes: ['col_0', 'col_1', 'col_2'],
    corrected_fields: ['col_1'],
    reviewed_values: [
        { field: 'col_0', entered: '0021', reviewed: '0012' },
        { field: 'col_1', entered: '', reviewed: 'Bộ Y tế <b>' },
        { field: 'col_2', entered: ['a', 'b'], reviewed: null },
        { field: 'col_9', entered: 'x', reviewed: 'y' },
    ],
};
const lineText = line => line.children.map(child => child.textContent).join('');
rendererSandbox.applySubmissionQualityFieldStyles(QUALITY);
let lines = diffNodes();
assert.equal(lines.length, 3, 'Ô không có trên biểu mẫu thì bỏ qua');
const [redLine] = redGroup.children;
assert.equal(redLine.className, 'review-history-diff small mt-1');
assert.deepEqual(redLine.children.map(child => [child.tagName, child.className, child.textContent]), [
    ['SPAN', '', 'Bạn nhập: '],
    ['DEL', 'review-history-entered', '0021'],
    ['SPAN', '', ' → Người kiểm sửa: '],
    ['MARK', 'review-history-reviewed', '0012'],
]);
assert.equal(lineText(greenGroup.children[0]), 'Bạn nhập: (trống) → Người kiểm sửa: Bộ Y tế <b>',
    'Ô bạn đã điều chỉnh vẫn giữ dòng; giá trị rỗng ghi (trống); chữ giữ nguyên');
assert.equal(lineText(otherGroup.children[0]), 'Bạn nhập: ["a","b"] → Người kiểm sửa: (trống)');
// Mở lại (hoặc mở hồ sơ khác): xóa dòng cũ, không nhân đôi.
rendererSandbox.applySubmissionQualityFieldStyles(QUALITY);
assert.equal(diffNodes().length, 3);
rendererSandbox.applySubmissionQualityFieldStyles({ reviewed_changes: [], corrected_fields: [] });
assert.deepEqual(diffNodes(), []);

let requestedUrl = '';
let requestedBody = null;
let reopenedId = null;
const alerts = [];
const draftButton = { disabled: false };
const correctionInput = { value: 'đã sửa' };
const submissionSandbox = {
    console,
    currentEditingId: 44,
    document: {
        getElementById(id) {
            if (id === 'draftBtn') return draftButton;
            if (id === 'col_0') return correctionInput;
            return null;
        },
    },
    alert(message) { alerts.push(message); },
    formatApiErrorDetail: String,
    async authFetch(url, options) {
        requestedUrl = url;
        requestedBody = JSON.parse(options.body);
        return { ok: true, async json() { return { status: 'ok' }; } };
    },
};
submissionSandbox.window = submissionSandbox;
submissionSandbox.window.inputCorrectionFields = ['col_0'];
submissionSandbox.window.editSubmission = async id => { reopenedId = id; };
vm.createContext(submissionSandbox);
vm.runInContext(submissionSource, submissionSandbox);

(async () => {
    await submissionSandbox.submitInputCorrection();
    assert.equal(requestedUrl, '/api/submissions/44/input-confirmation');
    assert.deepEqual(requestedBody, { data: { col_0: 'đã sửa' } });
    assert.equal(reopenedId, 44);
    assert.equal(draftButton.disabled, false);
    assert(alerts.some(message => message.includes('hoàn thành')));
    console.log('submission review history UI self-check passed');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
