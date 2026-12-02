// Màn nhập liệu: PDF mở vừa bề ngang, đếm tiến độ "Đã nhập x/y", nút lưu luôn hiện.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function createElement(tagName) {
    const classes = new Set();
    return {
        tagName,
        children: [],
        className: '',
        title: '',
        classList: {
            add(...names) { names.forEach(name => classes.add(name)); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
            contains(name) { return classes.has(name); },
        },
        style: {},
        appendChild(child) { this.children.push(child); },
        textContent: '',
        innerText: '',
        set innerHTML(value) { if (value === '') this.children = []; },
    };
}

const elements = {
    fileQueueList: createElement('div'),
    queueExplorerCurrentFolder: createElement('span'),
    queueProgress: createElement('div'),
};
const sandbox = {
    console,
    window: { activeTemplateConfig: {}, pdfLinkState: { setLinked() {} } },
    document: {
        createElement,
        getElementById(id) { return elements[id] || null; },
    },
};
vm.createContext(sandbox);
const source = fs.readFileSync('frontend/js/pdf_handler.js', 'utf8');
vm.runInContext(source, sandbox);

// 1. Đếm tiến độ: bản nhập dùng completed, bản kiểm duyệt dùng review_status.
assert.equal(sandbox.queueProgressText([]), 'Đã nhập 0/0');
assert.equal(sandbox.queueProgressText([
    { completed: true }, { completed: false }, { review_status: 'completed' }, { review_status: 'pending_review' },
]), 'Đã nhập 2/4');

// 2. Danh sách folder: huy hiệu ghi x/y, xanh khi nhập đủ; dòng tiến độ tính trên cả hàng chờ.
vm.runInContext(`
    uploadedFilesQueue = [
        { name: 'a.pdf', folder_group: 'hc1/1997/001/0001', completed: true },
        { name: 'b.pdf', folder_group: 'hc1/1997/001/0001', completed: false },
        { name: 'c.pdf', folder_group: 'hc1/1997/001/0002', completed: true },
    ];
    activeQueueFolderKey = null;
    iframeCurrentIndex = -1;
    renderFileQueue();
`, sandbox);
assert.equal(elements.queueProgress.textContent, 'Đã nhập 2/3');
const badges = elements.fileQueueList.children.map(row => row.children[row.children.length - 1]);
assert.deepEqual(badges.map(badge => badge.textContent), ['1/2', '1/1']);
assert.match(badges[0].className, /bg-secondary/);
assert.match(badges[1].className, /bg-success/);

// 3. Mở một folder: dòng tiến độ chỉ tính tệp trong folder đó.
vm.runInContext(`openQueueFolder(getQueueFolderKey(uploadedFilesQueue[0]));`, sandbox);
assert.equal(elements.queueProgress.textContent, 'Đã nhập 1/2');

// 4. Hàng chờ rỗng: không hiện dòng tiến độ.
vm.runInContext(`uploadedFilesQueue = []; activeQueueFolderKey = null; renderFileQueue();`, sandbox);
assert.equal(elements.queueProgress.textContent, '');

// 5. PDF mở vừa bề ngang, ẩn cột ảnh thu nhỏ.
assert.equal(vm.runInContext('PDF_VIEW_FRAGMENT', sandbox), '#view=FitH&navpanes=0');
assert(source.includes('iframe.src = currentPdfObjectUrl + PDF_VIEW_FRAGMENT;'));

// 6. Bố cục: khung tiến độ có trong trang, thanh nút lưu dính đáy cột biểu mẫu, PDF rộng hơn danh sách.
const html = fs.readFileSync('frontend/index.html', 'utf8');
assert.match(html, /id="queueProgress"/);
assert.match(html, /class="[^"]*index-form-actions[^"]*" id="formActionBar"/);
const pageCss = fs.readFileSync('frontend/css/index-page.css', 'utf8');
assert.match(pageCss, /\.index-form-actions\s*\{[^}]*position:\s*sticky;[^}]*bottom:\s*0;/);
const uiCss = fs.readFileSync('frontend/css/windows-ui.css', 'utf8');
const widths = /#fileSidebar\s*\{\s*flex:\s*0 0 (\d+)%;[\s\S]*?#pdfViewerCol\s*\{\s*flex:\s*0 0 (\d+)%;/.exec(uiCss);
assert(widths, 'thiếu khai báo bề rộng cột');
assert(Number(widths[2]) >= 70 && Number(widths[1]) + Number(widths[2]) === 100);

console.log('Entry layout self-check: OK');
