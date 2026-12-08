/* global currentToken:writable, currentUser:writable */

const ADMIN_PAGE_ACTIONS = Object.freeze({
    logout: () => doLogout(),
    'fetch-dashboard': () => fetchDashboardStats(),
    'fetch-analytics': () => loadAnalyticsDashboard(),
    'fetch-admin-data': () => fetchAdminData(),
    'initialize-projects': () => initializeProjectManagement(),
    'fetch-templates': () => fetchAdminTemplates(),
    'create-user': () => createUser(),
    'sync-new-account-expiry': () => syncAccountExpiryField('new'),
    'sync-edit-account-expiry': () => syncAccountExpiryField('edit'),
    'handle-project-folder': () => handleProjectFolderSelection(),
    'cancel-project-folder-update': () => cancelProjectFolderUpdate(),
    'update-project-level-options': () => updateProjectLevelOptions(),
    'sync-project-report-mode': () => syncProjectReportMode(),
    'create-project': () => createAndUploadProject(),
    'load-project-list': () => loadProjectList(),
    'upload-template': () => uploadTemplate(),
    'save-project-members': () => saveProjectMembers(),
    'project-assets-upload': () => startProjectAssetsUpload(),
    'run-project-export': () => runProjectExport(),
    'save-project-workflow': () => saveProjectWorkflow(),
    'save-project-policy': () => saveProjectPolicy(),
    'reset-project-policy': () => resetProjectPolicyDefaults(),
    'preview-arrangement-catalog': () => previewArrangementCatalog(),
    'download-cover-catalog': () => downloadCoverCatalog(),
    'import-arrangement-catalog': () => importArrangementCatalog(),
    'reload-project-reports': () => reloadProjectReports(),
    'project-reports-review': () => switchProjectReportsView('review'),
    'project-reports-completed': () => switchProjectReportsView('completed'),
    'fetch-template-dictionaries': () => fetchTemplateDictionaries(),
    'create-dictionary': () => createDictionary(),
    'create-dictionary-item': () => createDictionaryItem(),
    'preview-bulk-dictionary-items': () => previewBulkDictionaryItems(),
    'import-bulk-dictionary-items': () => importBulkDictionaryItems(),
    'add-rule-dict': () => addRuleDict(),
    'add-rule-sync': () => addRuleSync(),
    'add-rule-concat': () => addRuleConcat(),
    'format-config-json': () => formatConfigJson(),
    'save-template-config': () => saveTemplateConfig(),
    'submit-change-password': () => submitChangePassword(),
    'submit-edit-user': () => submitEditUser(),
    'open-action-needed-dossiers': () => openActionNeededDossiers(),
    'submit-case-revoke': () => submitCaseRevoke(),
    'reload-project-dashboard': () => loadProjectDashboard(),
});

function runAdminPageAction(actionName) {
    const action = ADMIN_PAGE_ACTIONS[actionName];
    if (action) return action();
    return undefined;
}

function handleAdminPageClick(event) {
    const trigger = event.target.closest('[data-admin-action]');
    if (trigger) {
        runAdminPageAction(trigger.dataset.adminAction);
        return;
    }

    const dashboardTarget = event.target.closest('[data-admin-dashboard-target]');
    if (!dashboardTarget) return;
    const tab = document.getElementById(dashboardTarget.dataset.adminDashboardTarget);
    if (tab) new bootstrap.Tab(tab).show();
}

function handleAdminPageChange(event) {
    const actionName = event.target.dataset.adminChange;
    if (actionName) runAdminPageAction(actionName);
}

async function initializeAdminPage() {
    const token = localStorage.getItem('token');
    const userStr = localStorage.getItem('user');
    if (!token || !userStr) {
        navigateReplace('/login.html');
        return;
    }

    const user = JSON.parse(userStr);
    if (user.role !== 'admin') {
        navigateReplace('/index.html');
        return;
    }

    currentToken = token;
    currentUser = user;
    document.getElementById('userNameText').innerText = user.username;

    // Load accounts while the admin page initializes.
    fetchAdminData();

    // Restore the project/folder that opened the record editor.
    if (window.location.hash === '#projects') {
        const projectsTab = document.getElementById('projects-tab');
        if (projectsTab) new bootstrap.Tab(projectsTab).show();
        await initializeProjectManagement();
        await restoreProjectManagementNavigation();
    } else if (window.location.hash === '#analytics') {
        // Tải lại trang khi đang ở tab Thống kê: mở lại đúng tab đó.
        const analyticsTab = document.getElementById('analytics-tab');
        if (analyticsTab) new bootstrap.Tab(analyticsTab).show();
        await loadAnalyticsDashboard();
    } else {
        fetchDashboardStats();
    }
}

document.addEventListener('click', handleAdminPageClick);
document.addEventListener('change', handleAdminPageChange);
document.addEventListener('DOMContentLoaded', initializeAdminPage);
