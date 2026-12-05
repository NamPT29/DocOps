// withTimeout dùng chung (tests/js_helpers.js): trả đúng giá trị khi xong kịp, ném lỗi "Treo: ..." khi lời hứa không bao giờ xong.
const assert = require('node:assert/strict');
const { withTimeout } = require('./js_helpers');

(async () => {
    assert.equal(await withTimeout(Promise.resolve(42), 'xong ngay'), 42);
    await assert.rejects(withTimeout(Promise.reject(new Error('lỗi gốc')), 'lỗi gốc'), /lỗi gốc/);
    await assert.rejects(withTimeout(new Promise(() => {}), 'không bao giờ xong', 50), /^Error: Treo: không bao giờ xong$/);
    console.log('JS helpers self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
