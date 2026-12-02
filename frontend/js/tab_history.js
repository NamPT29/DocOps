/* Nút Back/Forward của trình duyệt đi qua các tab chính của trang (admin.html, index.html).
 * Mỗi lần đổi tab chính ghi một bước lịch sử (#dashboard, #projects, #data, #review…); Back thì mở lại
 * tab trước đó thay vì rời trang. Bấm lại đúng nút tab để các trang chạy đủ việc nạp dữ liệu của tab. */
(function () {
    'use strict';

    const TAB_LIST_SELECTOR = '#adminTabs, #employeeTabs';
    let restoring = false;

    function tabHash(button) {
        const target = String(button?.dataset?.bsTarget || '');
        return target.replace(/^#/, '').replace(/-pane$/, '').replace(/^employee-/, '');
    }

    // Ghép bộ chọn cho từng danh sách tab: "#a, #b [x]" sẽ chọn nhầm cả thẻ #a.
    const TAB_BUTTON_SELECTOR = TAB_LIST_SELECTOR.split(',')
        .map(list => `${list.trim()} [data-bs-toggle="tab"]`)
        .join(', ');

    function mainTabButtons() {
        return Array.from(document.querySelectorAll(TAB_BUTTON_SELECTOR));
    }

    function buttonForHash(hash) {
        const key = String(hash || '').replace(/^#/, '');
        if (!key) return null;
        return mainTabButtons().find(button => tabHash(button) === key) || null;
    }

    function activeTabHash() {
        const active = mainTabButtons().find(button => button.classList.contains('active'));
        return active ? tabHash(active) : '';
    }

    function onTabShown(event) {
        const button = event.target;
        if (restoring || !button?.closest?.(TAB_LIST_SELECTOR)) return;
        const hash = tabHash(button);
        if (!hash || (window.history.state && window.history.state.tab === hash)) return;
        const url = new URL(window.location.href);
        // Địa chỉ đã đúng tab (mở thẳng #projects, trang tự chuyển tab khi khởi động): ghi đè, không thêm bước.
        const sameEntry = window.location.hash === `#${hash}`;
        url.hash = hash;
        window.history[sameEntry ? 'replaceState' : 'pushState']({ tab: hash }, '', url);
    }

    function onPopState(event) {
        const hash = (event.state && event.state.tab) || window.location.hash || '';
        const button = buttonForHash(hash) || mainTabButtons()[0];
        if (!button || button.classList.contains('active')) return;
        restoring = true;
        try {
            button.click();
        } finally {
            restoring = false;
        }
    }

    function initTabHistory() {
        if (!document.querySelector(TAB_LIST_SELECTOR)) return;
        // Ghi tab đang mở vào bước hiện tại để Back về đây mở lại đúng tab này.
        const state = Object.assign({}, window.history.state || {}, { tab: activeTabHash() });
        window.history.replaceState(state, '', window.location.href);
        document.addEventListener('shown.bs.tab', onTabShown);
        window.addEventListener('popstate', onPopState);
    }

    window.DocOpsTabHistory = { tabHash, buttonForHash, onTabShown, onPopState, initTabHistory };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initTabHistory, { once: true });
    } else {
        initTabHistory();
    }
})();
