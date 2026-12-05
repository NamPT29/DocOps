// Tiện ích dùng chung cho selfcheck JS (không phải selfcheck: tên không chứa "selfcheck" nên runner và cổng không chạy riêng).

// Node thoát mã 0 khi một lời hứa không bao giờ xong; mọi await có thể treo phải đi qua đây để treo thành lỗi.
function withTimeout(promise, message, ms = 1500) {
    let timer;
    return Promise.race([
        promise,
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`Treo: ${message}`)), ms); }),
    ]).finally(() => clearTimeout(timer));
}

module.exports = { withTimeout };
