const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const projectRoot = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(projectRoot, 'frontend', 'admin.html'), 'utf8');
const script = fs.readFileSync(path.join(projectRoot, 'frontend', 'admin-page.js'), 'utf8');

assert.doesNotMatch(html, /<script\b(?![^>]*\bsrc\s*=)[^>]*>/i, 'Admin page must not contain inline scripts.');
assert.doesNotMatch(html, /\bon[a-z]+\s*=/i, 'Admin page must not contain inline event handlers.');
assert.doesNotMatch(html, /<style\b/i, 'Admin page must not contain inline style elements.');
assert.doesNotMatch(html, /\bstyle\s*=/i, 'Admin page must not contain inline style attributes.');
assert.match(html, /href="(?:css\/)?admin-page\.css\?v=2-demo"/i, 'Admin page must load its external stylesheet.');
assert.match(html, /src="admin-page\.js\?v=18"/i, 'Admin page must load its external behavior script.');

const actionNames = [...html.matchAll(/data-admin-action="([^"]+)"/g)].map(match => match[1]);
const changeNames = [...html.matchAll(/data-admin-change="([^"]+)"/g)].map(match => match[1]);
// U2: +2 nút lọc Chờ kiểm duyệt / Đã hoàn chỉnh trong hộp thoại Xem hồ sơ đã nhập.
// V2: +2 nút "Tải thêm / cập nhật PDF" (PDF của dự án) và "Xuất" (hộp thoại Xuất Excel).
// NN2: -1 nút "Sinh Cấu hình Mặc định (Mẫu 1)" (cấu hình địa chính cũ).
// MB1: +1 nút "Tạo mục lục từ bìa (Excel)" trong hộp thoại Mục lục hồ sơ.
assert.equal(actionNames.length, 38, 'All current click handlers must be represented by declarative actions.');
assert.equal(changeNames.length, 10, 'All former change handlers must be represented by declarative actions.');

const calls = [];
const listeners = {};
const userNameText = { innerText: '' };
const projectsTab = {};
const analyticsTab = {};
const actionFunctions = {
    doLogout: [],
    fetchDashboardStats: [],
    loadAnalyticsDashboard: [],
    fetchAdminData: [],
    initializeProjectManagement: [],
    fetchAdminTemplates: [],
    createUser: [],
    syncAccountExpiryField: [],
    handleProjectFolderSelection: [],
    cancelProjectFolderUpdate: [],
    updateProjectLevelOptions: [],
    syncProjectReportMode: [],
    createAndUploadProject: [],
    loadProjectList: [],
    uploadTemplate: [],
    saveProjectMembers: [],
    startProjectAssetsUpload: [],
    runProjectExport: [],
    saveProjectWorkflow: [],
    saveProjectPolicy: [],
    resetProjectPolicyDefaults: [],
    previewArrangementCatalog: [],
    downloadCoverCatalog: [],
    importArrangementCatalog: [],
    reloadProjectReports: [],
    switchProjectReportsView: [],
    fetchTemplateDictionaries: [],
    createDictionary: [],
    createDictionaryItem: [],
    previewBulkDictionaryItems: [],
    importBulkDictionaryItems: [],
    addRuleDict: [],
    addRuleSync: [],
    addRuleConcat: [],
    formatConfigJson: [],
    saveTemplateConfig: [],
    submitChangePassword: [],
    submitEditUser: [],
    openActionNeededDossiers: [],
    submitCaseRevoke: [],
    loadProjectDashboard: [],
    restoreProjectManagementNavigation: [],
};

const sandbox = {
    console,
    currentToken: null,
    currentUser: null,
    document: {
        addEventListener(type, handler) { listeners[type] = handler; },
        getElementById(id) {
            if (id === 'userNameText') return userNameText;
            if (id === 'projects-tab') return projectsTab;
            if (id === 'analytics-tab') return analyticsTab;
            return null;
        },
    },
    localStorage: {
        getItem(key) {
            if (key === 'token') return 'admin-token';
            if (key === 'user') return JSON.stringify({ id: 1, username: 'root-admin', role: 'admin' });
            return null;
        },
    },
    window: { location: { href: '', hash: '' } },
    bootstrap: {
        Tab: class {
            constructor(element) { this.element = element; }
            show() { calls.push({ name: 'bootstrap.Tab.show', args: [this.element] }); }
        },
    },
};

for (const name of Object.keys(actionFunctions)) {
    sandbox[name] = (...args) => {
        calls.push({ name, args });
        return Promise.resolve();
    };
}

vm.createContext(sandbox);
vm.runInContext(script, sandbox, { filename: 'frontend/admin-page.js' });

assert.equal(typeof listeners.click, 'function');
assert.equal(typeof listeners.change, 'function');
assert.equal(typeof listeners.DOMContentLoaded, 'function');

(async () => {
    await listeners.DOMContentLoaded();
    assert.equal(sandbox.currentToken, 'admin-token');
    assert.equal(sandbox.currentUser.username, 'root-admin');
    assert.equal(userNameText.innerText, 'root-admin');
    assert(calls.some(call => call.name === 'fetchDashboardStats'));

    calls.length = 0;
    for (const actionName of actionNames) {
        const trigger = { dataset: { adminAction: actionName } };
        listeners.click({ target: { closest: () => trigger } });
    }
    for (const changeName of changeNames) {
        listeners.change({ target: { dataset: { adminChange: changeName } } });
    }
    assert.equal(calls.length, actionNames.length + changeNames.length, 'Every declarative action must resolve to one handler.');
    assert(calls.some(call => call.name === 'saveProjectMembers' && call.args.length === 0));
    assert(calls.some(call => call.name === 'startProjectAssetsUpload' && call.args.length === 0));
    assert(calls.some(call => call.name === 'runProjectExport' && call.args.length === 0));
    const reportViews = calls.filter(call => call.name === 'switchProjectReportsView').map(call => call.args[0]);
    assert.deepEqual(reportViews.sort(), ['completed', 'review'], 'Hai nút lọc chuyển đúng chế độ xem.');
    const expirySyncs = calls.filter(call => call.name === 'syncAccountExpiryField').map(call => call.args[0]);
    assert.deepEqual(expirySyncs.sort(), ['edit', 'new'], 'Account type selects toggle their own expiry field.');

    calls.length = 0;
    sandbox.window.location.hash = '#projects';
    await listeners.DOMContentLoaded();
    assert(calls.some(call => call.name === 'bootstrap.Tab.show' && call.args[0] === projectsTab));
    assert(calls.some(call => call.name === 'initializeProjectManagement'));
    assert(calls.some(call => call.name === 'restoreProjectManagementNavigation'));

    // Tải lại trang ở #analytics: mở lại tab Thống kê và nạp số liệu, không nạp Tổng quan.
    calls.length = 0;
    sandbox.window.location.hash = '#analytics';
    await listeners.DOMContentLoaded();
    assert(calls.some(call => call.name === 'bootstrap.Tab.show' && call.args[0] === analyticsTab));
    assert(calls.some(call => call.name === 'loadAnalyticsDashboard'));
    assert(!calls.some(call => call.name === 'fetchDashboardStats'));
    console.log('Admin page CSP self-check passed.');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
