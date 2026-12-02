// Thông báo lỗi hiện tên trường trên biểu mẫu thay cho mã "col_4" (TG13).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const authSource = fs.readFileSync('frontend/auth.js', 'utf8');
const formatter = authSource.match(/function formatApiErrorDetail[\s\S]*?\n\}/)[0];

const labels = {
    col_4: 'Tên cơ quan, tổ chức ban hành văn bản*',
    col_5: 'Số của văn bản *',
    col_1: 'Số tờ',
};
const withForm = {
    document: {
        querySelector(selector) {
            const id = /label\[for="(col_\d+)"\]/.exec(selector)?.[1];
            return id && labels[id] ? { textContent: labels[id] } : null;
        },
    },
};
vm.createContext(withForm);
vm.runInContext(formatter, withForm);
const format = withForm.formatApiErrorDetail;

// Lỗi một bản (chuỗi): đổi mã sang tên trường, bỏ dấu * của ô bắt buộc.
assert.equal(
    format('Thiếu trường bắt buộc: col_4, col_5'),
    'Thiếu trường bắt buộc: Tên cơ quan, tổ chức ban hành văn bản, Số của văn bản',
);
// Lỗi nộp cả hồ sơ ({code, message}): giữ tên tệp từng dòng, đổi mã trường.
assert.equal(
    format({
        code: 'missing_required_fields',
        message: 'Chưa nộp duyệt bản nào vì 2 bản còn thiếu trường bắt buộc:\n• 001/0001/0000283.pdf: col_5\n• 001/0001/BIA.pdf: col_1, col_9',
    }),
    'Chưa nộp duyệt bản nào vì 2 bản còn thiếu trường bắt buộc:\n• 001/0001/0000283.pdf: Số của văn bản\n• 001/0001/BIA.pdf: Số tờ, col_9',
);
// Không làm hỏng chữ khác (col_10 không bị nhầm thành col_1), mảng lỗi kiểu FastAPI vẫn đúng.
assert.equal(format('col_10 và xcol_4'), 'col_10 và xcol_4');
assert.equal(format([{ loc: ['body', 'data'], msg: 'thiếu col_1' }]), 'data: thiếu Số tờ');
assert.equal(format(null), 'Lỗi không xác định');

// Trang không có biểu mẫu (không có document): giữ nguyên mã.
const bare = {};
vm.createContext(bare);
vm.runInContext(formatter, bare);
assert.equal(bare.formatApiErrorDetail('Thiếu trường bắt buộc: col_4'), 'Thiếu trường bắt buộc: col_4');

console.log('Error field names self-check: OK');
