// FR-ARR-01: arrangement catalogue dialog and projects created before scanning.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { withTimeout } = require('./js_helpers');

const catalogSource = fs.readFileSync('frontend/js/arrangement_catalog.js', 'utf8');
const uploadSource = fs.readFileSync('frontend/js/project_upload.js', 'utf8');
const html = fs.readFileSync('frontend/admin.html', 'utf8');
const management = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const adminPage = fs.readFileSync('frontend/admin-page.js', 'utf8');

assert.doesNotMatch(catalogSource, /innerHTML|insertAdjacentHTML|document\.write/, 'Render with textContent only.');
assert.match(html, /id="arrangementCatalogModal"/);
assert.match(html, /<input type="file" class="form-control" id="arrangementCatalogFile" accept="\.xlsx/);
assert.match(html, /id="arrangementImportButton" data-admin-action="import-arrangement-catalog" disabled/);
assert.match(html, /data-admin-action="preview-arrangement-catalog"/);
// N1: số hồ sơ đánh liên tục trong năm (người dùng chốt 05/12/2026), nhắc ngay trên hộp thoại nhập mục lục.
assert.match(html, /<strong>Hồ sơ số<\/strong> đánh liên tục trong cả năm, không đánh lại từ 1 ở mỗi hộp/);
assert.match(html, /src="js\/arrangement_catalog\.js\?v=[\d.]+"/);
assert.match(html, /id="projectRootFolderInput"[^>]*data-admin-change="update-project-level-options"/);
assert.match(adminPage, /'preview-arrangement-catalog': \(\) => previewArrangementCatalog\(\)/);
assert.match(adminPage, /'import-arrangement-catalog': \(\) => importArrangementCatalog\(\)/);
// MB1: nút tạo mục lục từ bìa trong hộp thoại Mục lục hồ sơ.
assert.match(html, /id="arrangementCoverCatalogButton" data-admin-action="download-cover-catalog"><i class="fas fa-file-excel"><\/i> Tạo mục lục từ bìa \(Excel\)/);
assert.match(adminPage, /'download-cover-catalog': \(\) => downloadCoverCatalog\(\)/);
// MG1: đóng gói không cần mục lục, việc "Mục lục hồ sơ" đã bỏ khỏi dự án (hộp thoại còn, không ai mở).
assert.doesNotMatch(management, /label: 'Mục lục hồ sơ'|openArrangementCatalog/);

// --- a tiny DOM -----------------------------------------------------------------
function element(tag) {
    const node = {
        tagName: String(tag).toUpperCase(),
        className: '',
        textContent: '',
        children: [],
        listeners: {},
        disabled: false,
        value: '',
        append(...items) { items.forEach(item => this.children.push(item)); },
        appendChild(item) { this.children.push(item); return item; },
        replaceChildren() { this.children = []; },
        addEventListener(type, handler) { this.listeners[type] = handler; },
    };
    return node;
}

function allText(node) {
    return [node.textContent, ...node.children.map(allText)].join(' ');
}

function findAll(node, predicate, found = []) {
    if (predicate(node)) found.push(node);
    node.children.forEach(child => findAll(child, predicate, found));
    return found;
}

// --- catalogue dialog ---------------------------------------------------------
const elements = {
    arrangementCatalogTitle: element('span'),
    arrangementCatalogFile: Object.assign(element('input'), { files: [] }),
    arrangementImportButton: Object.assign(element('button'), { disabled: true }),
    arrangementPreview: element('div'),
    arrangementBoxesBody: element('tbody'),
    arrangementCatalogTotals: element('span'),
    arrangementBoxDetail: element('div'),
    arrangementImportHistory: element('ul'),
    arrangementCatalogModal: element('div'),
    arrangementCoverCatalogButton: element('button'),
};
const downloads = [];
let coverResponse = null;
const requests = [];
const alerts = [];
const responses = [];
const catalogData = {
    boxes: [
        { box_year: 2020, box_number: 1, folder: '2020/0001', has_pdf: true, dossier_count: 2, bad_paper_dossiers: 1, bad_paper_proposed: true, missing_count: 0 },
        { box_year: null, box_number: 2, folder: '0002', has_pdf: false, dossier_count: 1, bad_paper_dossiers: 0, bad_paper_proposed: false, missing_count: 1 },
    ],
    dossier_total: 3,
    imports: [{ created_at: '2026-10-04T03:00:00+00:00', imported_by: 'pm', file_name: 'muc_luc.xlsx', added: 3, updated: 0, removed: 0, kept: 0 }],
};
const sandbox = {
    console,
    FormData,
    alert(message) { alerts.push(message); },
    projectManagementProjects: [{ id: 7, name: 'Bộ Y tế' }],
    bootstrap: { Modal: class { show() { requests.push({ url: 'modal:show' }); } } },
    document: {
        getElementById: id => elements[id] || null,
        createElement: tag => element(tag),
    },
    async apiCall(url, options = {}) {
        requests.push({ url, method: options.method || 'GET', body: options.body });
        if (url.endsWith('/arrangement/catalog')) return { data: catalogData };
        return responses.shift();
    },
    async authFetch(url) {
        requests.push({ url, method: 'GET' });
        assert.equal(elements.arrangementCoverCatalogButton.disabled, true, 'Nút khóa trong lúc tạo file.');
        return coverResponse;
    },
    async downloadExportResponse(response, fallback) { downloads.push({ response, fallback }); },
    formatApiErrorDetail: detail => String(detail),
};
vm.createContext(sandbox);
vm.runInContext(catalogSource, sandbox);

withTimeout((async () => {
    await sandbox.openArrangementCatalog(7);
    assert.equal(elements.arrangementCatalogTitle.textContent, 'Bộ Y tế');
    assert.equal(elements.arrangementCatalogTotals.textContent, '(2 hộp, 3 hồ sơ)');
    const boxesText = allText(elements.arrangementBoxesBody);
    assert.match(boxesText, /2020\/0001/, 'Cột thư mục hiện thư mục PDF của hộp.');
    assert.doesNotMatch(boxesText, /Chờ PDF/, 'Lát X1: không còn hộp chờ PDF.');
    assert.doesNotMatch(boxesText, /scan/i, "Bảng hộp không còn chữ scan (lát T5)");
    assert.match(boxesText, /2020/, 'The Năm column shows the box year.');
    assert.match(boxesText, /Chưa có năm/, 'A box imported before the Năm column is flagged.');
    assert.match(boxesText, /Đề xuất \(1 hồ sơ đánh x\)/);
    assert.match(boxesText, /1 hồ sơ không còn trong mục lục mới/);
    assert.match(allText(elements.arrangementImportHistory), /pm: muc_luc\.xlsx \(thêm 3/);
    assert.ok(requests.some(request => request.url === 'modal:show'));

    // MB1: Tạo mục lục từ bìa tải file của đúng dự án; lỗi máy chủ thì báo, không tải.
    coverResponse = { ok: true, marker: 'xlsx' };
    assert.equal(await sandbox.downloadCoverCatalog(), true);
    assert.equal(requests.at(-1).url, '/api/projects/7/arrangement/catalog/from-covers');
    assert.equal(downloads.length, 1);
    assert.equal(downloads[0].response.marker, 'xlsx');
    assert.equal(downloads[0].fallback, 'Muc_luc_tu_bia_7.xlsx');
    assert.equal(elements.arrangementCoverCatalogButton.disabled, false);
    coverResponse = { ok: false, json: async () => ({ detail: 'Không tìm thấy dự án' }) };
    assert.equal(await sandbox.downloadCoverCatalog(), false);
    assert.equal(downloads.length, 1, 'Lỗi thì không tải file.');
    assert.match(alerts.pop(), /^Lỗi tạo mục lục từ bìa: Không tìm thấy dự án/);
    assert.equal(elements.arrangementCoverCatalogButton.disabled, false);

    // No file chosen: nothing is sent.
    await sandbox.previewArrangementCatalog();
    assert.match(alerts.pop(), /chọn file mục lục/);

    // A file with errors keeps "Xác nhận ghi" locked and lists Excel rows.
    elements.arrangementCatalogFile.files = [new Blob(['PK'], { type: 'application/zip' })];
    responses.push({ data: {
        file_name: 'muc_luc.xlsx', row_count: 2, box_count: 1, file_errors: [],
        errors: [{ row: 3, column: 'Thời gian bắt đầu', message: '<b>Ngày</b> sai' }], error_count: 1,
        summary: null, removed: [], kept: [], plan_token: null, can_import: false,
    } });
    await sandbox.previewArrangementCatalog();
    assert.equal(elements.arrangementImportButton.disabled, true);
    const previewText = allText(elements.arrangementPreview);
    assert.match(previewText, /1 lỗi\. Sửa file/);
    assert.match(previewText, /3 Thời gian bắt đầu <b>Ngày<\/b> sai/, 'Messages stay plain text.');

    // A clean preview unlocks the import, which sends the previewed token once.
    responses.push({ data: {
        file_name: 'muc_luc.xlsx', row_count: 3, box_count: 2, file_errors: [], errors: [], error_count: 0,
        summary: { added: 1, updated: 1, unchanged: 0, removed: 1, kept: 0 },
        removed: [{ year: 2020, box: 1, dossier: '3', title: 'Hồ sơ 3' }],
        kept: [{ year: null, box: 2, dossier: '4', title: 'Hồ sơ 4' }], plan_token: 'tok-1', can_import: true,
    } });
    await sandbox.previewArrangementCatalog();
    assert.equal(elements.arrangementImportButton.disabled, false);
    assert.match(allText(elements.arrangementPreview), /Xóa: 1/);
    assert.match(allText(elements.arrangementPreview), /Năm 2020 \/ Hộp 1 \/ Hồ sơ 3 – Hồ sơ 3/);
    assert.match(allText(elements.arrangementPreview), /Hộp 2 \(chưa có năm\) \/ Hồ sơ 4/);
    // Lát T5: xóa/giữ theo việc hộp đã có PDF, không còn theo scan.
    assert.match(allText(elements.arrangementPreview), /Sẽ xóa \(hộp không còn PDF\)/);
    assert.match(allText(elements.arrangementPreview), /Giữ lại và gắn cờ \(hộp đang có PDF\)/);
    assert.doesNotMatch(allText(elements.arrangementPreview), /Hộp mới/, 'Lát X1: mục lục không tạo hộp.');
    assert.doesNotMatch(allText(elements.arrangementPreview), /scan/i);

    responses.push({ data: { import_id: 4, summary: { added: 1, updated: 1, removed: 1, kept: 0 } } });
    await sandbox.importArrangementCatalog();
    const sent = requests.find(request => request.url.endsWith('/catalog/import'));
    assert.equal(sent.method, 'POST');
    assert.equal(sent.body.get('plan_token'), 'tok-1');
    assert.equal(elements.arrangementImportButton.disabled, true, 'A token is used once.');
    const importedMessage = alerts.pop();
    assert.match(importedMessage, /Đã ghi mục lục: thêm 1/);
    assert.doesNotMatch(importedMessage, /hộp mới|undefined/);

    // Each box opens its dossiers.
    responses.push({ data: [
        { dossier: '12', title: 'A', start_date: '05/01/2020', end_date: '28/12/2020', maintenance_code: '01', sheet_count: 5, bad_paper: false, note: null, missing_from_last_import: false },
        { dossier: '12a', title: 'B', start_date: '00/00/2020', end_date: '00/00/2020', maintenance_code: '02', sheet_count: 3, bad_paper: true, note: null, missing_from_last_import: true },
    ] });
    const viewButtons = findAll(elements.arrangementBoxesBody, node => node.tagName === 'BUTTON');
    await viewButtons[0].listeners.click();
    assert.ok(
        requests.some(request => request.url === '/api/projects/7/arrangement/catalog/boxes/1?year=2020'),
        'The box is asked for by year and number.',
    );
    const detail = allText(elements.arrangementBoxDetail);
    assert.match(detail, /Năm 2020 \/ Hộp 1/);
    assert.match(detail, /B \(không còn trong mục lục mới\)/);
    responses.push({ data: [] });
    await viewButtons[1].listeners.click();
    assert.equal(requests[requests.length - 1].url, '/api/projects/7/arrangement/catalog/boxes/2',
        'A box without year is asked for without ?year.');

    // --- a project created before any PDF ---------------------------------------
    const form = {
        projectRootFolderInput: { value: '' },
        projectTemplateSelect: { value: '3' },
        projectCaseLevel: Object.assign(element('select'), { value: '' }),
        projectReportLevel: Object.assign(element('select'), { options: [] }),
        projectReportMode: { value: 'pdf' },
        projectNameInput: { value: '' },
        projectStartDate: { value: '' },
        projectEndDate: { value: '' },
        createProjectButton: { disabled: false },
        projectUploadStatus: { textContent: '', className: '' },
        projectReportLevelGroup: { classList: { toggle() {} } },
    };
    form.projectReportLevel.appendChild = function appendChild(item) {
        this.children.push(item);
        this.options.push(item);
        return item;
    };
    form.projectReportLevel.replaceChildren = function replaceChildren() {
        this.children = [];
        this.options = [];
    };
    const uploadRequests = [];
    const uploadAlerts = [];
    const page = {
        console,
        alert(message) { uploadAlerts.push(message); },
        localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
        document: {
            getElementById: id => form[id] || null,
            createElement: tag => element(tag),
        },
        async apiCall(url, options = {}) {
            uploadRequests.push({ url, method: options.method, body: options.body });
            return { project_id: 12 };
        },
        async loadProjectList() { uploadRequests.push({ url: 'reload' }); },
    };
    vm.createContext(page);
    vm.runInContext(uploadSource, page);

    await page.createAndUploadProject();
    assert.match(uploadAlerts.pop(), /nhập tên folder gốc/);
    assert.equal(uploadRequests.length, 0);

    form.projectRootFolderInput.value = 'Phong01';
    page.updateProjectLevelOptions();
    assert.deepEqual(form.projectCaseLevel.children.map(option => option.value), ['1', '2', '3']);
    form.projectCaseLevel.value = '1';

    await page.createAndUploadProject();
    const created = uploadRequests.find(request => request.url === '/api/projects');
    const body = JSON.parse(created.body);
    assert.equal(body.root_folder_name, 'Phong01');
    assert.equal(body.name, 'Phong01');
    assert.equal(body.case_level, 1);
    assert.equal(body.report_level, null);
    assert.ok(!uploadRequests.some(request => String(request.url).includes('upload-sessions')), 'No upload without PDFs.');
    // V1: tạo xong thì báo bằng hộp thông báo, khung Thêm dự án đóng và xóa ô folder chưa có PDF.
    const doneAlert = uploadAlerts.pop();
    assert.match(doneAlert, /^Đã tạo dự án “Phong01”\. Dự án chưa có PDF/);
    assert.match(doneAlert, /chọn đúng folder “Phong01”/);
    assert.equal(form.projectRootFolderInput.value, '');

    console.log('Arrangement catalogue self-check: OK');
})(), 'arrangement catalogue self-check', 10000).catch(error => {
    console.error(error);
    process.exitCode = 1;
});
