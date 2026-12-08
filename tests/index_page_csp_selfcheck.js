const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('frontend/index.html', 'utf8');
const source = fs.readFileSync('frontend/index-page.js', 'utf8');

assert.equal((html.match(/<script\b(?![^>]*\bsrc\s*=)[^>]*>/gi) || []).length, 0);
assert.equal((html.match(/\bon[a-z]+\s*=/gi) || []).length, 0);
assert.equal((html.match(/<style\b/gi) || []).length, 0);
assert.equal((html.match(/\bstyle\s*=/gi) || []).length, 0);
assert.equal((html.match(/\bdata-action\s*=/gi) || []).length, 27); // R2: bỏ 2 nút thông báo; XH4: thêm Xin hồ sơ mới; SN4: nút Hồ sơ tiếp theo; SN7: Duyệt cả bộ
assert(/href=["'](?:css\/)?index-page\.css\?v=[^"']+["']/.test(html));
assert(/src=["']index-page\.js\?v=[^"']+["']/.test(html));

const listeners = {};
const calls = [];
const sandbox = {
    URLSearchParams,
    localStorage: {
        getItem(key) {
            return key === 'token' ? 'valid-token' : JSON.stringify({ role: 'employee' });
        },
    },
    window: { location: { href: '', search: '' } },
    document: {
        readyState: 'loading',
        addEventListener(type, listener) {
            listeners[type] = listener;
        },
    },
    openQueueFolder(folderKey) {
        calls.push(['openQueueFolder', folderKey]);
    },
    confirmReviewSubmission(checkbox) {
        calls.push(['confirmReviewSubmission', checkbox]);
    },
    submitData(status) {
        calls.push(['submitData', status]);
    },
};

vm.runInNewContext(source, sandbox, { filename: 'index-page.js' });
assert.equal(typeof listeners.DOMContentLoaded, 'function');
listeners.DOMContentLoaded();
assert.equal(typeof listeners.click, 'function');
assert.equal(typeof listeners.change, 'function');

function actionElement(action) {
    const element = { dataset: { action } };
    return { element, target: { closest: () => element } };
}

let action = actionElement('openQueueFolder');
listeners.click({ target: action.target });
action = actionElement('submitDataDraft');
listeners.click({ target: action.target });
action = actionElement('submitDataPendingReview');
listeners.click({ target: action.target });
action = actionElement('confirmReviewSubmission');
listeners.change({ target: action.target });

assert.deepEqual(calls.slice(0, 3), [
    ['openQueueFolder', null],
    ['submitData', 'draft'],
    ['submitData', 'pending_review'],
]);
assert.equal(calls[3][0], 'confirmReviewSubmission');
assert.equal(calls[3][1], action.element);

console.log('Index page CSP self-check: OK');
