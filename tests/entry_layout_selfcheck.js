// Màn nhập liệu: PDF mở vừa bề ngang, đếm tiến độ "Đã nhập x/y", nút lưu luôn hiện.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

// Git trên Windows (core.autocrlf) lấy tệp về với CRLF: đổi về LF trước khi so chuỗi có \n.
const readLf = (file) => fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n');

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
            toggle(name, force) {
                const on = force === undefined ? !classes.has(name) : Boolean(force);
                if (on) classes.add(name); else classes.delete(name);
                return on;
            },
        },
        attributes: {},
        setAttribute(name, value) { this.attributes[name] = String(value); },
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
    queueProgressBar: createElement('div'),
    entryPdfRow: createElement('div'),
    entryFocusBtn: createElement('button'),
    pdfCurrentName: createElement('span'),
};
const store = {};
let storageBroken = false;
const localStorage = {
    getItem(key) { if (storageBroken) throw new Error('blocked'); return key in store ? store[key] : null; },
    setItem(key, value) { if (storageBroken) throw new Error('blocked'); store[key] = String(value); },
};
const sandbox = {
    console,
    localStorage,
    window: { activeTemplateConfig: {}, pdfLinkState: { setLinked() {} } },
    document: {
        createElement,
        getElementById(id) { return elements[id] || null; },
    },
};
vm.createContext(sandbox);
const source = readLf('frontend/js/pdf_handler.js');
vm.runInContext(source, sandbox);

// 1. Đếm tiến độ: bản nhập dùng completed; danh sách mở từ bản nhập (có review_status) đếm file đã kiểm
// (XC2: chờ người nhập xác nhận hoặc hoàn thành).
assert.equal(sandbox.queueProgressText([]), 'Đã nhập 0/0');
assert.equal(sandbox.queueProgressText([{ completed: true }, { completed: false }]), 'Đã nhập 1/2');
assert.equal(sandbox.queueProgressText([
    { review_status: 'completed' }, { review_status: 'pending_input_confirmation' }, { review_status: 'pending_review' },
]), 'Đã kiểm 2/3');
assert.equal(sandbox.queueProgressPercent([
    { review_status: 'pending_input_confirmation' }, { review_status: 'pending_review' },
]), 50);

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
assert.equal(elements.queueProgressBar.style.width, '67%');
const badges = elements.fileQueueList.children.map(row => row.children[row.children.length - 1]);
assert.deepEqual(badges.map(badge => badge.textContent), ['1/2', '1/1']);
assert.match(badges[0].className, /bg-secondary/);
assert.match(badges[1].className, /bg-success/);

// 3. Mở một folder: dòng tiến độ chỉ tính tệp trong folder đó.
vm.runInContext(`openQueueFolder(getQueueFolderKey(uploadedFilesQueue[0]));`, sandbox);
assert.equal(elements.queueProgress.textContent, 'Đã nhập 1/2');
assert.equal(elements.queueProgressBar.style.width, '50%');
const backRow = elements.fileQueueList.children[0];
assert.match(backRow.className, /\bqueue-back-item\b/);

// 4. Hàng chờ rỗng: không hiện dòng tiến độ.
vm.runInContext(`uploadedFilesQueue = []; activeQueueFolderKey = null; renderFileQueue();`, sandbox);
assert.equal(elements.queueProgress.textContent, '');
assert.equal(elements.queueProgressBar.style.width, '0%');

// 5. PDF mở vừa bề ngang, ẩn cột ảnh thu nhỏ.
// Mặc định ẩn thanh công cụ PDF để trang rộng 100% khung; bấm nút thì hiện lại, nạp lại PDF bằng URL mới, nhớ lựa chọn.
assert.equal(vm.runInContext('pdfViewFragment()', sandbox), '#toolbar=0&navpanes=0&view=FitH');
const pdfFrame = createElement('iframe');
elements.pdfIframe = pdfFrame;
elements.pdfToolbarBtn = createElement('button');
let urlSeq = 0;
const revoked = [];
sandbox.URL = { createObjectURL() { urlSeq += 1; return `blob:pdf-${urlSeq}`; }, revokeObjectURL(url) { revoked.push(url); } };
vm.runInContext(`currentPdfBlob = { size: 1 }; showPdfBlob(document.getElementById('pdfIframe'));`, sandbox);
assert.equal(pdfFrame.src, 'blob:pdf-1#toolbar=0&navpanes=0&view=FitH');
vm.runInContext('restorePdfToolbarButton()', sandbox);
assert.equal(elements.pdfToolbarBtn.textContent, 'Hiện công cụ PDF');
vm.runInContext('togglePdfToolbar()', sandbox);
assert.equal(pdfFrame.src, 'blob:pdf-2#view=FitH', 'bật công cụ phải nạp lại bằng URL mới');
assert.deepEqual(revoked, ['blob:pdf-1']);
assert.equal(elements.pdfToolbarBtn.textContent, 'Ẩn công cụ PDF');
assert.equal(store.entryPdfToolbar, '1');
vm.runInContext('pdfToolbarShown = null', sandbox);
assert.equal(vm.runInContext('pdfViewFragment()', sandbox), '#view=FitH', 'mở lại trang phải nhớ lựa chọn');
vm.runInContext('togglePdfToolbar()', sandbox);
assert.equal(pdfFrame.src, 'blob:pdf-3#toolbar=0&navpanes=0&view=FitH');
storageBroken = true;
vm.runInContext('pdfToolbarShown = null', sandbox);
assert.equal(vm.runInContext('pdfViewFragment()', sandbox), '#toolbar=0&navpanes=0&view=FitH', 'bộ nhớ bị chặn thì về mặc định');
vm.runInContext('togglePdfToolbar()', sandbox);
assert.equal(pdfFrame.src, 'blob:pdf-4#view=FitH', 'bộ nhớ bị chặn vẫn bật/tắt được trong phiên');
storageBroken = false;
assert(source.includes('        currentPdfBlob = blob;\n        showPdfBlob(iframe);'));
const indexPageSource = readLf('frontend/index-page.js');
assert(indexPageSource.includes('togglePdfToolbar: () => togglePdfToolbar(),'));
assert(indexPageSource.includes("if (typeof restorePdfToolbarButton === 'function') restorePdfToolbarButton();"));

// 6. Bố cục: khung tiến độ có trong trang, thanh nút lưu dính đáy cột biểu mẫu, PDF rộng hơn danh sách.
const html = readLf('frontend/index.html');
assert.match(html, /id="queueProgress"/);
assert.match(html, /class="[^"]*index-form-actions[^"]*" id="formActionBar"/);
const pageCss = readLf('frontend/css/index-page.css');
assert.match(pageCss, /\.index-form-actions\s*\{[^}]*position:\s*sticky;[^}]*bottom:\s*0;/);
const uiCss = readLf('frontend/css/windows-ui.css');
const widths = /#fileSidebar\s*\{\s*flex:\s*0 0 (\d+)%;[\s\S]*?#pdfViewerCol\s*\{\s*flex:\s*0 0 (\d+)%;/.exec(uiCss);
assert(widths, 'thiếu khai báo bề rộng cột');
assert(Number(widths[2]) >= 70 && Number(widths[1]) + Number(widths[2]) === 100);

// 7. Nút "Ẩn danh sách tệp": bật/tắt chế độ PDF toàn khung, nhớ lựa chọn, chịu được bộ nhớ bị chặn.
const row = elements.entryPdfRow;
const focusBtn = elements.entryFocusBtn;
vm.runInContext('restoreEntryFocus()', sandbox);
assert.equal(row.classList.contains('entry-focus'), false);
assert.equal(focusBtn.textContent, 'Ẩn danh sách tệp (PDF to)');
vm.runInContext('toggleEntryFocus()', sandbox);
assert.equal(row.classList.contains('entry-focus'), true);
assert.equal(focusBtn.textContent, 'Hiện danh sách tệp');
assert.equal(focusBtn.attributes['aria-pressed'], 'true');
assert.equal(store.entryPdfFocus, '1');
row.classList.remove('entry-focus');
vm.runInContext('restoreEntryFocus()', sandbox);
assert.equal(row.classList.contains('entry-focus'), true, 'mở lại trang phải giữ chế độ đã chọn');
vm.runInContext('toggleEntryFocus()', sandbox);
assert.equal(row.classList.contains('entry-focus'), false);
assert.equal(store.entryPdfFocus, '0');
storageBroken = true;
vm.runInContext('toggleEntryFocus(); restoreEntryFocus();', sandbox);
assert.equal(row.classList.contains('entry-focus'), false, 'bộ nhớ bị chặn thì về mặc định, không lỗi');
storageBroken = false;

// 8. Tên tệp đang mở hiện trên khung PDF.
vm.runInContext(`updatePdfCurrentName({ name: '0000281.pdf', relative_path: 'hc1/1997/001/0001/0000281.pdf' })`, sandbox);
assert.match(elements.pdfCurrentName.textContent, /0000281\.pdf/);
vm.runInContext('updatePdfCurrentName(null)', sandbox);
assert.equal(elements.pdfCurrentName.textContent, '');
assert(source.includes('    updatePdfCurrentName(file);\n'));

// 9. Bố cục màn rộng: phần PDF >= 70%, chế độ toàn khung ẩn cột tệp; trang có nút và nạp lại lựa chọn khi mở.
assert.match(pageCss, /#form-pane \.index-entry-left\s*\{\s*flex:\s*0 0 70%;/);
assert.match(pageCss, /#form-pane \.index-entry-right\s*\{\s*flex:\s*0 0 30%;/);
assert.match(uiCss, /#entryPdfRow\.entry-focus > #fileSidebar\s*\{\s*display:\s*none/);
assert.match(uiCss, /#entryPdfRow\.entry-focus > #pdfViewerCol\s*\{\s*flex:\s*0 0 100%;/);
assert.match(html, /id="entryPdfRow"/);
assert.match(html, /id="entryFocusBtn" data-action="toggleEntryFocus"/);
assert.match(html, /class="col-lg-8 index-entry-left"/);
assert.match(html, /class="col-lg-4 index-entry-right"/);
const indexPage = readLf('frontend/index-page.js');
assert(indexPage.includes('toggleEntryFocus: () => toggleEntryFocus(),'));
assert(indexPage.includes("if (typeof restoreEntryFocus === 'function') restoreEntryFocus();"));

// 10. Cân đối: 2 nút chính cùng một hàng, thẻ dự án một hàng, Bìa mới là nút phụ cạnh Lưu nháp.
assert.match(html, /<div class="index-sidebar-actions">/);
assert.match(pageCss, /\.index-sidebar-actions\s*\{\s*display:\s*grid;\s*grid-template-columns:\s*minmax\(0, 1fr\) minmax\(0, 1fr\);/);
assert.match(html, /id="queueProgressBar"/);
assert.match(html, /class="btn btn-outline-secondary btn-sm" id="clearFormBtn"/);
assert.doesNotMatch(html, /class="d-grid[^"]*" id="formActionBar"/, 'd-grid có !important sẽ phá bố cục flex của thanh nút');
assert.match(pageCss, /\.index-form-actions\s*\{[^}]*display:\s*flex;/);
assert.match(pageCss, /#employeeProjectCard \.col-md-7\s*\{\s*display:\s*flex;/);
assert(source.includes(`btn.innerHTML = '<i class="fas fa-sync-alt"></i> Làm mới';`));

// 11. Không cố định chiều cao màn: trang cuộn, khung PDF ghim dưới thanh trên và cao gần hết màn hình,
// biểu mẫu không có thanh cuộn riêng.
const desktop = pageCss.slice(pageCss.indexOf('@media (min-width: 992px)'), pageCss.indexOf('/* Mobile/Tablet Layout */'));
assert.match(desktop, /\.index-sticky-pane\s*\{[^}]*top:\s*68px;[^}]*height:\s*calc\(100vh - 104px\);/);
assert.match(desktop, /\.index-form-scroll\s*\{[^}]*height:\s*auto;[^}]*overflow-x:\s*clip;\s*overflow-y:\s*visible;/);
assert.doesNotMatch(pageCss, /entry-pane-offset/);

// 12. Danh sách chia theo hồ sơ trong hộp (dùng đúng getCoverFolder của form_renderer.js).
const rendererContext = vm.createContext({ console, window: {}, document: { getElementById() { return null; } } });
vm.runInContext(readLf('frontend/js/form_renderer.js'), rendererContext);
sandbox.getCoverFolder = rendererContext.getCoverFolder;
const BOX = 'project/1/hc1/1997/001';
vm.runInContext(`
    uploadedFilesQueue = [
        { name: 'BIA.pdf', folder_group: '${BOX}', relative_path: 'hc1/1997/001/10/BIA.pdf', completed: true },
        { name: 'a.pdf', folder_group: '${BOX}', relative_path: 'hc1/1997/001/2/a.pdf', completed: true },
        { name: 'b.pdf', folder_group: '${BOX}', relative_path: 'hc1/1997/001/2/b.pdf', completed: false },
        { name: 'c.pdf', folder_group: 'project/1/hc1/1997/002', relative_path: 'hc1/1997/002/c.pdf', completed: false, template_name: 'Mau' },
    ];
    activeQueueFolderKey = null;
    iframeCurrentIndex = -1;
    renderFileQueue();
`, sandbox);
const folderRows = elements.fileQueueList.children;
const rowText = row => [row.children[1].children[0].textContent, row.children[1].children[1].textContent, row.children[2].textContent];
assert.deepEqual(folderRows.map(rowText), [
    ['2', 'Hộp 001', '1/2'],
    ['10', 'Hộp 001', '1/1'],
    ['002', 'Mau', '0/1'],
], 'mỗi hồ sơ một dòng, ghi hộp, xếp số tự nhiên (2 trước 10); PDF ngay trong hộp giữ dòng hộp');
vm.runInContext(`openQueueFolder(getQueueFolderKey(uploadedFilesQueue[1]));`, sandbox);
assert.equal(elements.queueExplorerCurrentFolder.textContent, ' / 001 / 2');
assert.equal(elements.queueProgress.textContent, 'Đã nhập 1/2');
assert.equal(elements.fileQueueList.children.length, 3, 'nút quay lại + 2 tệp của hồ sơ 2');
assert.equal(vm.runInContext(`getQueueFolderPath(uploadedFilesQueue[0])`, sandbox), `${BOX}/10`);
delete sandbox.getCoverFolder;
assert.equal(vm.runInContext(`getQueueFolderPath(uploadedFilesQueue[0])`, sandbox), BOX, 'trang không có form_renderer.js: giữ thư mục hộp');

console.log('Entry layout self-check: OK');
