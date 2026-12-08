(() => {
    'use strict';

    // Thay trang hiện tại trong lịch sử: Back không quay lại trang đăng nhập hay trang vừa chuyển hướng.
    function navigateReplace(url) {
        if (typeof window.location.replace === 'function') window.location.replace(url);
        else window.location.href = url;
    }

    // Immediate auth check prevents protected-page flicker before app startup.
    const token = localStorage.getItem('token');
    const userStr = localStorage.getItem('user');
    const urlParams = new URLSearchParams(window.location.search);
    const hasCheckId = urlParams.has('check_id');
    // BA 3.3: admins may enter data; the admin page opens this page with ?mode=input.
    const isAdminInputMode = urlParams.get('mode') === 'input';
    let isAdmin = false;
    if (!token || !userStr) {
        navigateReplace('/login.html');
    } else {
        isAdmin = JSON.parse(userStr).role === 'admin';
        if (isAdmin && !hasCheckId && !isAdminInputMode) {
            navigateReplace('/admin.html');
        }
    }

    function showAdminReturnLink() {
        if (!isAdmin || hasCheckId) return;
        const backButton = document.getElementById('backToAdminBtn');
        if (!backButton) return;
        backButton.href = '/admin.html#projects';
        backButton.classList.remove('d-none');
    }

    const clickActions = Object.freeze({
        doLogout: () => doLogout(),
        fetchSubmissions: () => fetchSubmissions(),
        fetchReviewSubmissions: () => fetchReviewSubmissions(),
        refreshEmployeeProjectQueue: () => refreshEmployeeProjectQueue(),
        requestInputDossier: () => requestInputDossier(),
        openQueueFolder: () => openQueueFolder(null),
        togglePdfLink: () => togglePdfLink(),
        toggleEntryFocus: () => toggleEntryFocus(),
        togglePdfToolbar: () => togglePdfToolbar(),
        submitDataDraft: () => submitData('draft'),
        submitDataPendingReview: () => submitData('pending_review'),
        resetFormData: () => resetFormData(),
        cancelEdit: () => cancelEdit(),
        goToNextReviewSubmission: () => goToNextReviewSubmission(),
        goToNextQueueFile: () => goToNextQueueFile(),
        approveWholeDossier: () => approveWholeDossier(),
        selectAllSubmissionsOnPage: () => selectAllSubmissionsOnPage(),
        clearSubmissionSelection: () => clearSubmissionSelection(),
        bulkSubmitSelectedSubmissions: () => bulkSubmitSelectedSubmissions(),
        bulkDeleteSelectedSubmissions: () => bulkDeleteSelectedSubmissions(),
    });

    const changeActions = Object.freeze({
        onEmployeeProjectSelected: () => onEmployeeProjectSelected(),
        onTemplateSelected: () => onTemplateSelected(),
        confirmReviewSubmission: actionElement => confirmReviewSubmission(actionElement),
        fetchSubmissions: () => fetchSubmissions(),
        fetchReviewSubmissions: () => fetchReviewSubmissions(),
    });

    function dispatchAction(actionHandlers, event) {
        const actionElement = event.target?.closest?.('[data-action]');
        const handler = actionElement && actionHandlers[actionElement.dataset.action];
        if (handler) handler(actionElement);
    }

    function bindIndexPageActions() {
        document.addEventListener('click', event => dispatchAction(clickActions, event));
        document.addEventListener('change', event => dispatchAction(changeActions, event));
        showAdminReturnLink();
        if (typeof restoreEntryFocus === 'function') restoreEntryFocus();
        if (typeof restorePdfToolbarButton === 'function') restorePdfToolbarButton();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', bindIndexPageActions, { once: true });
    } else {
        bindIndexPageActions();
    }
})();
