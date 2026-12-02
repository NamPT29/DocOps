// TG17: Back/Forward của trình duyệt đi qua các tab chính; đăng nhập/đăng xuất không để lại trang trong lịch sử.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeButton(target) {
    const classes = new Set();
    const button = {
        dataset: { bsTarget: target },
        classList: { contains: name => classes.has(name), add: name => classes.add(name), remove: name => classes.delete(name) },
        closest: selector => (selector.includes('#adminTabs') ? {} : null),
        clicks: 0,
        click() {
            this.clicks += 1;
            buttons.forEach(other => other.classList.remove('active'));
            classes.add('active');
            // Bootstrap báo "shown" sau hiệu ứng: gọi sau khi click xong (cờ restoring đã tắt).
            setImmediate(() => listeners['shown.bs.tab']({ target: button }));
        },
    };
    return button;
}
const buttons = ['#dashboard-pane', '#kpi-pane', '#projects-pane', '#templates-pane'].map(makeButton);
buttons[0].classList.add('active');

const listeners = {};
const windowListeners = {};
const entries = [{ state: null, url: 'http://x/admin.html' }];
let index = 0;
const location = {
    get href() { return entries[index].url; },
    get hash() { const at = entries[index].url.indexOf('#'); return at >= 0 ? entries[index].url.slice(at) : ''; },
};
const history = {
    get state() { return entries[index].state; },
    pushState(state, _title, url) { entries.splice(index + 1); entries.push({ state, url: String(url) }); index += 1; },
    replaceState(state, _title, url) { entries[index] = { state, url: String(url) }; },
};
function back() {
    index -= 1;
    windowListeners.popstate({ state: entries[index].state });
}
function forward() {
    index += 1;
    windowListeners.popstate({ state: entries[index].state });
}
const sandbox = {
    URL,
    window: { location, history, addEventListener: (type, fn) => { windowListeners[type] = fn; } },
    document: {
        readyState: 'complete',
        querySelector: selector => (selector.includes('#adminTabs') ? {} : null),
        // Chỉ bộ chọn đúng (mỗi phần đều nhắm nút tab) mới ra các nút; sai thì ra thẻ danh sách như trình duyệt thật.
        querySelectorAll: selector => (selector.split(',').every(part => part.includes('[data-bs-toggle="tab"]'))
            ? buttons
            : [{ dataset: {}, classList: { contains: () => false } }]),
        addEventListener: (type, fn) => { listeners[type] = fn; },
    },
};
sandbox.window.history = history;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('frontend/js/tab_history.js', 'utf8'), sandbox);

const tick = () => new Promise(resolve => setImmediate(resolve));
const userClick = async button => { button.click(); await tick(); };
const active = () => buttons.findIndex(button => button.classList.contains('active'));

(async () => {
    assert.equal(sandbox.window.DocOpsTabHistory.tabHash({ dataset: { bsTarget: '#employee-review-pane' } }), 'review',
        'khớp #review đang dùng ở index.html');
    assert.equal(history.state.tab, 'dashboard', 'bước đầu ghi tab đang mở');

    // Đổi tab: mỗi lần một bước lịch sử, địa chỉ có #tab.
    await userClick(buttons[2]);
    await userClick(buttons[3]);
    assert.deepEqual(entries.map(entry => entry.state && entry.state.tab), ['dashboard', 'projects', 'templates']);
    assert.equal(location.hash, '#templates');

    // Back: về tab trước, không thêm bước mới (sự kiện "shown" sau khi khôi phục không được push).
    back();
    await tick();
    assert.equal(active(), 2);
    assert.equal(entries.length, 3);
    back();
    await tick();
    assert.equal(active(), 0);
    assert.equal(buttons[0].clicks, 1, 'khôi phục bằng cách bấm nút tab để trang nạp dữ liệu tab');
    // Forward đi tiếp.
    forward();
    await tick();
    assert.equal(active(), 2);
    assert.equal(entries.length, 3);

    // Mở thẳng địa chỉ đã có #tab: không thêm bước trùng.
    await userClick(buttons[2]);
    assert.equal(entries.length, 3);
    // Mở thẳng admin.html#projects: bước đầu ghi "dashboard" rồi trang tự chuyển sang Dự án -> ghi đè, không thêm bước.
    buttons[0].click();
    await tick();
    const before = entries.length;
    history.replaceState({ tab: 'dashboard' }, '', 'http://x/admin.html#projects');
    await userClick(buttons[2]);
    assert.equal(entries.length, before, 'không thêm bước trùng địa chỉ');
    assert.equal(history.state.tab, 'projects');

    // Đăng nhập, đăng xuất, kiểm tra quyền: thay trang (location.replace), không để trang lại lịch sử.
    for (const path of ['frontend/login.js', 'frontend/auth.js', 'frontend/admin-page.js', 'frontend/index-page.js']) {
        const source = fs.readFileSync(path, 'utf8');
        assert.doesNotMatch(source, /window\.location\.href = '\/(login|admin|index)\.html'/, `${path}: còn chuyển trang kiểu thêm lịch sử`);
    }
    assert.match(fs.readFileSync('frontend/login.js', 'utf8'), /navigateReplace\(data\.user\.role === 'admin'/);
    const replaced = [];
    const loginSandbox = { window: { location: { replace: url => replaced.push(url) } } };
    vm.createContext(loginSandbox);
    vm.runInContext(fs.readFileSync('frontend/auth.js', 'utf8').match(/function navigateReplace[\s\S]*?\n\}/)[0], loginSandbox);
    loginSandbox.navigateReplace('/admin.html');
    assert.deepEqual(replaced, ['/admin.html']);
    for (const page of ['frontend/admin.html', 'frontend/index.html']) {
        assert.match(fs.readFileSync(page, 'utf8'), /<script src="js\/tab_history\.js\?v=1\.00"><\/script>/);
    }
    console.log('Tab history self-check: OK');
})().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
