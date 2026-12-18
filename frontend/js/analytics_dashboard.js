/* Tab "Thống kê" (admin): tiến độ và sản lượng theo dự án, nhân viên.
 * Dữ liệu: GET /api/analytics/dashboard?start=&end=&project_id= (ngày theo giờ Việt Nam).
 * Tuân thủ CSP: không HTML chèn chuỗi, chỉ textContent; SVG dựng bằng setAttribute; độ rộng thanh đặt qua CSSOM. */
(function () {
    'use strict';

    const SVG_NS = 'http://www.w3.org/2000/svg';
    const SERIES = [
        { key: 'entered', label: 'Bản nhập', color: '#257de0' },
        { key: 'reviewed', label: 'Bản đã kiểm duyệt', color: '#f47230' },
    ];
    const STAGE_PARTS = [
        { key: 'done', label: 'Xong', color: '#1757ac' },
        { key: 'in_progress', label: 'Đang làm', color: '#338ced' },
        { key: 'pending', label: 'Chờ', color: '#84b9f3' },
        { key: 'rejected', label: 'Bị trả lại', color: '#dc3c3d' },
    ];
    const PRESETS = [
        { value: '7d', label: '7 ngày gần nhất' },
        { value: '30d', label: '30 ngày gần nhất' },
        { value: '90d', label: '90 ngày gần nhất' },
        { value: 'this_month', label: 'Tháng này' },
        { value: 'last_month', label: 'Tháng trước' },
        { value: 'custom', label: 'Tự chọn' },
    ];
    const STAFF_COLUMNS = [
        { key: 'name', label: 'Nhân viên', type: 'text' },
        { key: 'account_type', label: 'Loại', type: 'text' },
        { key: 'entered', label: 'Bản nhập', type: 'number' },
        { key: 'reviewed', label: 'Kiểm duyệt', type: 'number' },
        { key: 'error_rate_percent', label: 'Tỉ lệ lỗi', type: 'number' },
        { key: 'active_days', label: 'Ngày làm việc', type: 'number' },
        { key: 'entered_per_day', label: 'Nhập TB/ngày', type: 'number' },
        { key: 'open_dossiers', label: 'Bộ đang giữ', type: 'number' },
        { key: 'overdue_dossiers', label: 'Quá hạn', type: 'number' },
    ];
    const WEEKDAYS = ['Chủ nhật', 'Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy'];

    const state = {
        initialized: false,
        requestId: 0,
        data: null,
        previous: null,
        sortKey: 'entered',
        sortDir: 'desc',
        showDailyTable: false,
    };

    // ------------------------------------------------------------------ tiện ích thuần
    function pad(value) { return String(value).padStart(2, '0'); }

    function isoDate(date) {
        return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
    }

    function parseIsoDate(text) {
        const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(text || ''));
        if (!match) return null;
        return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    }

    /** Hôm nay theo giờ Việt Nam (máy chủ chia ngày theo UTC+7), dù máy người xem đặt múi giờ khác. */
    function vietnamToday(now) {
        const moment = now || new Date();
        try {
            const text = new Intl.DateTimeFormat('en-CA', {
                timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
            }).format(moment);
            const parsed = parseIsoDate(text);
            if (parsed) return parsed;
        } catch (error) { /* trình duyệt không có dữ liệu múi giờ: dùng giờ máy */ }
        return new Date(moment.getFullYear(), moment.getMonth(), moment.getDate());
    }

    function addDays(date, days) {
        const copy = new Date(date.getFullYear(), date.getMonth(), date.getDate());
        copy.setDate(copy.getDate() + days);
        return copy;
    }

    function computeRange(preset, today) {
        const base = new Date(today.getFullYear(), today.getMonth(), today.getDate());
        if (preset === '7d') return { start: isoDate(addDays(base, -6)), end: isoDate(base) };
        if (preset === '90d') return { start: isoDate(addDays(base, -89)), end: isoDate(base) };
        if (preset === 'this_month') {
            return { start: isoDate(new Date(base.getFullYear(), base.getMonth(), 1)), end: isoDate(base) };
        }
        if (preset === 'last_month') {
            const first = new Date(base.getFullYear(), base.getMonth() - 1, 1);
            const last = new Date(base.getFullYear(), base.getMonth(), 0);
            return { start: isoDate(first), end: isoDate(last) };
        }
        return { start: isoDate(addDays(base, -29)), end: isoDate(base) };
    }

    /** Kỳ liền trước, cùng số ngày: dùng để so sánh tăng/giảm. */
    function previousRange(start, end) {
        const startDate = parseIsoDate(start);
        const endDate = parseIsoDate(end);
        if (!startDate || !endDate) return null;
        const days = Math.round((endDate - startDate) / 86400000) + 1;
        const prevEnd = addDays(startDate, -1);
        return { start: isoDate(addDays(prevEnd, -(days - 1))), end: isoDate(prevEnd) };
    }

    function computeDelta(current, previous) {
        const cur = Number(current) || 0;
        const prev = Number(previous) || 0;
        if (!prev && !cur) return null;
        if (!prev) return { direction: 'up', percent: null };
        const percent = Math.round(((cur - prev) / prev) * 1000) / 10;
        return { direction: percent > 0 ? 'up' : (percent < 0 ? 'down' : 'flat'), percent };
    }

    /** Ước tính ngày nhập xong theo nhịp nhập trung bình của khoảng đang xem. */
    function forecastCompletion(kpi, rangeDays, today) {
        const remaining = Math.max(0, (Number(kpi.pdf_total) || 0) - (Number(kpi.entered_total) || 0));
        if (!kpi.pdf_total) return { status: 'empty', remaining };
        if (remaining === 0) return { status: 'done', remaining };
        const perDay = (Number(kpi.entered_in_range) || 0) / Math.max(1, Number(rangeDays) || 1);
        if (perDay <= 0) return { status: 'stalled', remaining, perDay: 0 };
        const days = Math.ceil(remaining / perDay);
        return { status: 'eta', remaining, perDay, days, date: isoDate(addDays(today, days)) };
    }

    function niceStep(raw) {
        const power = Math.pow(10, Math.floor(Math.log10(raw)));
        const scaled = raw / power;
        const nice = scaled <= 1 ? 1 : scaled <= 2 ? 2 : scaled <= 2.5 ? 2.5 : scaled <= 5 ? 5 : 10;
        return nice * power;
    }

    /** Trục y "đẹp": [0, max] chia đều 4 khoảng, các mốc là số tròn. */
    function niceAxis(maxValue) {
        if (!(maxValue > 0)) return { max: 4, step: 1, ticks: [0, 1, 2, 3, 4] };
        const step = Math.max(1, niceStep(maxValue / 4));
        const max = Math.ceil(maxValue / step) * step;
        const ticks = [];
        for (let value = 0; value <= max + 1e-9; value += step) ticks.push(Math.round(value * 100) / 100);
        return { max, step, ticks };
    }

    function formatNumber(value, digits = 0) {
        if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
        return Number(value).toLocaleString('vi-VN', { maximumFractionDigits: digits, minimumFractionDigits: 0 });
    }

    function formatPercent(value) {
        return value === null || value === undefined ? '—' : `${formatNumber(value, 2)}%`;
    }

    function formatShortDate(iso) {
        const date = parseIsoDate(iso);
        return date ? `${pad(date.getDate())}/${pad(date.getMonth() + 1)}` : String(iso || '');
    }

    function formatLongDate(iso) {
        const date = parseIsoDate(iso);
        if (!date) return String(iso || '');
        return `${WEEKDAYS[date.getDay()]}, ${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
    }

    function accountTypeLabel(value) {
        if (value === 'ctv') return 'Cộng tác viên';
        if (value === 'staff') return 'Nhân viên';
        return '—';
    }

    function errorStatus(rate, threshold) {
        if (rate === null || rate === undefined) return { key: 'none', label: 'Chưa có dữ liệu kiểm' };
        if (threshold === null || threshold === undefined) return { key: 'none', label: 'Chưa có ngưỡng' };
        // Cùng quy tắc với Check nhập liệu (BR-07): đạt khi tỉ lệ lỗi NHỎ HƠN ngưỡng; bằng ngưỡng là không đạt.
        return Number(rate) < Number(threshold)
            ? { key: 'ok', label: 'Đạt ngưỡng' }
            : { key: 'bad', label: 'Vượt ngưỡng' };
    }

    function sortStaff(rows, key, direction) {
        const factor = direction === 'asc' ? 1 : -1;
        const column = STAFF_COLUMNS.find(item => item.key === key) || STAFF_COLUMNS[2];
        return [...rows].sort((a, b) => {
            const left = a[column.key];
            const right = b[column.key];
            // Ô trống (chưa có dữ liệu) luôn nằm cuối, dù sắp tăng hay giảm.
            const leftEmpty = left === null || left === undefined;
            const rightEmpty = right === null || right === undefined;
            if (leftEmpty !== rightEmpty) return leftEmpty ? 1 : -1;
            let result = 0;
            if (column.type === 'number') result = (Number(left) || 0) - (Number(right) || 0);
            else result = String(left || '').localeCompare(String(right || ''), 'vi');
            // Bằng nhau thì xếp theo tên A→Z, dù đang sắp tăng hay giảm.
            if (result === 0) return String(a.name || '').localeCompare(String(b.name || ''), 'vi');
            return result * factor;
        });
    }

    function csvCell(value) {
        const text = value === null || value === undefined ? '' : String(value);
        return /[",;\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
    }

    function buildStaffCsv(rows, range) {
        const header = ['Nhân viên', 'Tài khoản', 'Loại', 'Bản nhập', 'Kiểm duyệt',
            'Bản được kiểm', 'Bản có lỗi', 'Tỉ lệ lỗi (%)', 'Ngày làm việc', 'Nhập TB/ngày', 'Bộ đang giữ', 'Bộ quá hạn'];
        const lines = [
            [`Sản lượng nhân viên từ ${range.start} đến ${range.end}`].map(csvCell).join(','),
            header.map(csvCell).join(','),
        ];
        rows.forEach(row => {
            lines.push([
                row.name, row.username, accountTypeLabel(row.account_type), row.entered, row.reviewed,
                row.assessed_entries, row.error_entries,
                row.error_rate_percent, row.active_days, row.entered_per_day, row.open_dossiers, row.overdue_dossiers,
            ].map(csvCell).join(','));
        });
        return '﻿' + lines.join('\r\n') + '\r\n';
    }

    // ------------------------------------------------------------------ DOM
    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined && text !== null) node.textContent = String(text);
        return node;
    }

    function svg(tag, attrs) {
        const node = document.createElementNS(SVG_NS, tag);
        Object.entries(attrs || {}).forEach(([name, value]) => node.setAttribute(name, String(value)));
        return node;
    }

    function byId(id) { return document.getElementById(id); }

    function setWidth(node, percent) {
        node.style.width = `${Math.max(0, Math.min(100, Number(percent) || 0))}%`;
    }

    function meter(percent, className) {
        const track = el('div', `analytics-meter ${className || ''}`.trim());
        const fill = el('span', 'analytics-meter-fill');
        setWidth(fill, percent);
        track.appendChild(fill);
        return track;
    }

    function deltaBadge(delta, label) {
        if (!delta || delta.direction === 'flat') {
            return el('span', 'analytics-delta analytics-delta-flat', `Không đổi so với ${label}`);
        }
        if (delta.percent === null) return el('span', 'analytics-delta analytics-delta-up', `▲ Mới so với ${label}`);
        const arrow = delta.direction === 'up' ? '▲' : '▼';
        return el('span', `analytics-delta analytics-delta-${delta.direction}`,
            `${arrow} ${formatNumber(Math.abs(delta.percent), 1)}% so với ${label}`);
    }

    function kpiTile({ label, value, sub, meterPercent, status, extra, tone, action, hint }) {
        const tile = el('div', `analytics-kpi${tone ? ` analytics-kpi-${tone}` : ''}${action ? ' analytics-kpi-action' : ''}`);
        if (action) {
            // Thẻ bấm được (chuột hoặc Enter/Space): mở danh sách chi tiết.
            tile.dataset.analyticsAction = action;
            tile.setAttribute('role', 'button');
            tile.setAttribute('tabindex', '0');
        }
        tile.appendChild(el('div', 'analytics-kpi-label', label));
        tile.appendChild(el('div', 'analytics-kpi-value', value));
        if (meterPercent !== undefined && meterPercent !== null) tile.appendChild(meter(meterPercent));
        if (status) {
            const badge = el('span', `analytics-status analytics-status-${status.key}`);
            badge.appendChild(el('span', 'analytics-status-icon', status.key === 'ok' ? '✓' : status.key === 'bad' ? '!' : '–'));
            badge.appendChild(el('span', '', status.label));
            tile.appendChild(badge);
        }
        if (sub) tile.appendChild(el('div', 'analytics-kpi-sub', sub));
        if (extra) tile.appendChild(extra);
        if (hint) tile.appendChild(el('div', 'analytics-kpi-hint', hint));
        return tile;
    }

    function renderKpis(data, previous) {
        const box = byId('analyticsKpis');
        if (!box) return;
        const kpi = data.kpi;
        const prevKpi = previous ? previous.kpi : null;
        const periodLabel = `${data.range.days} ngày trước đó`;
        const forecast = forecastCompletion(kpi, data.range.days, vietnamToday());
        let forecastValue = '—';
        let forecastSub = '';
        if (forecast.status === 'done') { forecastValue = 'Đã nhập đủ'; forecastSub = 'Không còn PDF chờ nhập'; }
        else if (forecast.status === 'stalled') {
            forecastValue = 'Chưa ước tính được';
            forecastSub = `Còn ${formatNumber(forecast.remaining)} PDF, chưa có bản nhập trong khoảng này`;
        } else if (forecast.status === 'eta') {
            forecastValue = formatLongDate(forecast.date).replace(/^[^,]+, /, '');
            forecastSub = `Còn ${formatNumber(forecast.remaining)} PDF · ${formatNumber(forecast.perDay, 1)} bản/ngày · ~${formatNumber(forecast.days)} ngày`;
        } else { forecastSub = 'Dự án chưa có PDF'; }

        const errorState = errorStatus(kpi.error_rate_percent, kpi.error_threshold_percent);
        const tiles = [
            kpiTile({
                label: 'Tiến độ nhập liệu', value: formatPercent(kpi.entered_percent ?? 0),
                meterPercent: kpi.entered_percent ?? 0,
                sub: `${formatNumber(kpi.entered_total)} / ${formatNumber(kpi.pdf_total)} PDF đã có bản nhập · ${formatNumber(kpi.completed_total)} hoàn thành`,
            }),
            kpiTile({
                label: 'Hộp hoàn thành quy trình', value: `${formatNumber(kpi.boxes_completed)} / ${formatNumber(kpi.boxes_total)}`,
                meterPercent: kpi.boxes_total ? (kpi.boxes_completed * 100) / kpi.boxes_total : 0,
                sub: 'Hộp đã xong mọi bước đang bật',
            }),
            kpiTile({
                label: 'Bản nhập trong kỳ', value: formatNumber(kpi.entered_in_range),
                sub: `${formatNumber(kpi.entered_in_range / Math.max(1, data.range.days), 1)} bản/ngày · ${formatNumber(kpi.active_staff)} người có sản lượng`,
                extra: prevKpi ? deltaBadge(computeDelta(kpi.entered_in_range, prevKpi.entered_in_range), periodLabel) : null,
            }),
            kpiTile({
                label: 'Bản kiểm duyệt trong kỳ', value: formatNumber(kpi.reviewed_in_range),
                sub: `${formatNumber(kpi.pending_review)} chờ kiểm · ${formatNumber(kpi.awaiting_input_confirmation)} chờ người nhập xác nhận`,
                extra: prevKpi ? deltaBadge(computeDelta(kpi.reviewed_in_range, prevKpi.reviewed_in_range), periodLabel) : null,
            }),
            kpiTile({
                label: 'Tỉ lệ lỗi nhập liệu', value: formatPercent(kpi.error_rate_percent),
                status: errorState,
                tone: errorState.key === 'bad' ? 'critical' : null,
                sub: kpi.error_threshold_percent === null || kpi.error_threshold_percent === undefined
                    ? 'Trường bị sửa / trường đã kiểm'
                    : `Ngưỡng ${formatPercent(kpi.error_threshold_percent)} · trường bị sửa / trường đã kiểm`,
            }),
            kpiTile({
                label: 'Bộ hồ sơ quá hạn', value: formatNumber(kpi.overdue_dossiers),
                tone: kpi.overdue_dossiers > 0 ? 'critical' : null,
                status: kpi.overdue_dossiers > 0 ? { key: 'bad', label: 'Cần xử lý' } : { key: 'ok', label: 'Không có bộ trễ hạn' },
                sub: 'Đã qua hạn mà người nhập chưa nộp xong hoặc người kiểm chưa chốt Check nhập',
                action: kpi.overdue_dossiers > 0 ? 'open-overdue' : null,
                hint: kpi.overdue_dossiers > 0 ? 'Bấm để xem bộ nào quá hạn' : null,
            }),
            kpiTile({ label: 'Dự báo nhập xong', value: forecastValue, sub: forecastSub }),
        ];
        box.replaceChildren(...tiles);
    }

    function legend(items) {
        const wrap = el('div', 'analytics-legend');
        items.forEach(item => {
            const entry = el('span', 'analytics-legend-item');
            const swatch = el('span', 'analytics-swatch');
            swatch.style.backgroundColor = item.color;
            entry.appendChild(swatch);
            entry.appendChild(el('span', '', item.label));
            wrap.appendChild(entry);
        });
        return wrap;
    }

    function renderDailyChart(daily) {
        const box = byId('analyticsDailyChart');
        if (!box) return;
        const total = daily.reduce((sum, row) => sum + row.entered + row.reviewed, 0);
        if (!daily.length || total === 0) {
            box.replaceChildren(el('div', 'analytics-empty', 'Chưa có bản nhập hay kiểm duyệt nào trong khoảng này.'));
            renderDailyTable(daily);
            return;
        }
        const width = Math.max(320, Number(box.clientWidth) || 720);
        const height = 260;
        const margin = { top: 16, right: 16, bottom: 30, left: 44 };
        const plotW = width - margin.left - margin.right;
        const plotH = height - margin.top - margin.bottom;
        const axis = niceAxis(Math.max(...daily.map(row => Math.max(row.entered, row.reviewed))));
        const x = index => margin.left + (daily.length === 1 ? plotW / 2 : (index * plotW) / (daily.length - 1));
        const y = value => margin.top + plotH - (value / axis.max) * plotH;

        const chart = svg('svg', {
            viewBox: `0 0 ${width} ${height}`, width, height, class: 'analytics-svg',
            role: 'img', 'aria-label': 'Biểu đồ số bản nhập và bản kiểm duyệt theo ngày',
        });
        axis.ticks.forEach(tick => {
            chart.appendChild(svg('line', {
                x1: margin.left, x2: width - margin.right, y1: y(tick), y2: y(tick),
                class: tick === 0 ? 'analytics-axis-line' : 'analytics-grid-line',
            }));
            const label = svg('text', { x: margin.left - 8, y: y(tick) + 4, 'text-anchor': 'end', class: 'analytics-tick' });
            label.textContent = formatNumber(tick);
            chart.appendChild(label);
        });
        const labelEvery = Math.max(1, Math.ceil(daily.length / Math.max(2, Math.floor(plotW / 64))));
        daily.forEach((row, index) => {
            if (index % labelEvery !== 0 && index !== daily.length - 1) return;
            if (index !== daily.length - 1 && daily.length - 1 - index < labelEvery / 2 && index !== 0) return;
            const label = svg('text', { x: x(index), y: height - 8, 'text-anchor': 'middle', class: 'analytics-tick' });
            label.textContent = formatShortDate(row.date);
            chart.appendChild(label);
        });
        SERIES.forEach(series => {
            const points = daily.map((row, index) => `${x(index).toFixed(1)},${y(row[series.key]).toFixed(1)}`);
            chart.appendChild(svg('polyline', {
                points: points.join(' '), fill: 'none', stroke: series.color, 'stroke-width': 2,
                'stroke-linejoin': 'round', 'stroke-linecap': 'round',
            }));
            if (daily.length <= 45) {
                daily.forEach((row, index) => chart.appendChild(svg('circle', {
                    cx: x(index), cy: y(row[series.key]), r: 2.5, fill: series.color,
                })));
            }
        });

        const crosshair = svg('line', { x1: 0, x2: 0, y1: margin.top, y2: margin.top + plotH, class: 'analytics-crosshair' });
        crosshair.setAttribute('visibility', 'hidden');
        chart.appendChild(crosshair);
        const markers = SERIES.map(series => {
            const marker = svg('circle', { r: 5, fill: series.color, stroke: '#fff', 'stroke-width': 2, visibility: 'hidden' });
            chart.appendChild(marker);
            return marker;
        });
        const overlay = svg('rect', {
            x: margin.left, y: margin.top, width: plotW, height: plotH, fill: 'transparent', class: 'analytics-overlay',
        });
        chart.appendChild(overlay);

        const tooltip = el('div', 'analytics-tooltip');
        tooltip.hidden = true;
        const wrap = el('div', 'analytics-chart-wrap');
        wrap.appendChild(legend(SERIES));
        const frame = el('div', 'analytics-chart-frame');
        frame.appendChild(chart);
        frame.appendChild(tooltip);
        wrap.appendChild(frame);

        const showIndex = index => {
            const row = daily[index];
            crosshair.setAttribute('x1', x(index));
            crosshair.setAttribute('x2', x(index));
            crosshair.setAttribute('visibility', 'visible');
            markers.forEach((marker, i) => {
                marker.setAttribute('cx', x(index));
                marker.setAttribute('cy', y(row[SERIES[i].key]));
                marker.setAttribute('visibility', 'visible');
            });
            const lines = [el('div', 'analytics-tooltip-title', formatLongDate(row.date))];
            SERIES.forEach(series => {
                const line = el('div', 'analytics-tooltip-row');
                const swatch = el('span', 'analytics-swatch');
                swatch.style.backgroundColor = series.color;
                line.appendChild(swatch);
                line.appendChild(el('span', '', `${series.label}: `));
                line.appendChild(el('strong', '', formatNumber(row[series.key])));
                lines.push(line);
            });
            tooltip.replaceChildren(...lines);
            tooltip.hidden = false;
            const left = x(index) + 12;
            tooltip.style.left = `${left > width - 200 ? x(index) - 192 : left}px`;
            tooltip.style.top = `${margin.top}px`;
        };
        const hide = () => {
            crosshair.setAttribute('visibility', 'hidden');
            markers.forEach(marker => marker.setAttribute('visibility', 'hidden'));
            tooltip.hidden = true;
        };
        overlay.addEventListener('mousemove', event => {
            const rect = chart.getBoundingClientRect();
            const scale = rect.width ? width / rect.width : 1;
            const px = (event.clientX - rect.left) * scale;
            const ratio = daily.length === 1 ? 0 : (px - margin.left) / plotW;
            showIndex(Math.max(0, Math.min(daily.length - 1, Math.round(ratio * (daily.length - 1)))));
        });
        overlay.addEventListener('mouseleave', hide);
        box.replaceChildren(wrap);
        renderDailyTable(daily);
    }

    function renderDailyTable(daily) {
        const box = byId('analyticsDailyTable');
        if (!box) return;
        box.hidden = !state.showDailyTable;
        const table = el('table', 'table table-sm table-hover analytics-table mb-0');
        const head = el('thead');
        const headRow = el('tr');
        ['Ngày', 'Bản nhập', 'Bản kiểm duyệt'].forEach((label, index) => {
            headRow.appendChild(el('th', index ? 'text-end' : '', label));
        });
        head.appendChild(headRow);
        const body = el('tbody');
        daily.slice().reverse().forEach(row => {
            const tr = el('tr');
            tr.appendChild(el('td', '', formatLongDate(row.date)));
            tr.appendChild(el('td', 'text-end', formatNumber(row.entered)));
            tr.appendChild(el('td', 'text-end', formatNumber(row.reviewed)));
            body.appendChild(tr);
        });
        table.appendChild(head);
        table.appendChild(body);
        box.replaceChildren(table);
        const toggle = byId('analyticsDailyTableToggle');
        if (toggle) toggle.textContent = state.showDailyTable ? 'Ẩn bảng số liệu' : 'Xem bảng số liệu';
    }

    function renderStages(stages, bottleneck) {
        const box = byId('analyticsStages');
        if (!box) return;
        if (!stages.length) {
            box.replaceChildren(el('div', 'analytics-empty', 'Các dự án đang xem chưa bật bước quy trình nào.'));
            return;
        }
        const rows = [legend(STAGE_PARTS)];
        stages.forEach(stage => {
            const total = STAGE_PARTS.reduce((sum, part) => sum + (stage.counts[part.key] || 0), 0);
            const row = el('div', 'analytics-stage-row');
            const label = el('div', 'analytics-stage-label');
            label.appendChild(el('span', '', stage.label));
            if (bottleneck && stage.label === bottleneck) label.appendChild(el('span', 'analytics-bottleneck', 'Điểm nghẽn'));
            row.appendChild(label);
            const bar = el('div', 'analytics-stage-bar');
            STAGE_PARTS.forEach(part => {
                const count = stage.counts[part.key] || 0;
                if (!count) return;
                const percent = total ? (count * 100) / total : 0;
                const segment = el('span', `analytics-stage-seg analytics-seg-${part.key}`);
                segment.style.backgroundColor = part.color;
                setWidth(segment, percent);
                segment.title = `${part.label}: ${formatNumber(count)} hộp (${formatNumber(percent, 1)}%)`;
                if (percent >= 9) segment.textContent = formatNumber(count);
                bar.appendChild(segment);
            });
            row.appendChild(bar);
            row.appendChild(el('div', 'analytics-stage-backlog', `Tồn ${formatNumber(stage.backlog)}`));
            rows.push(row);
        });
        box.replaceChildren(...rows);
    }

    function percentCell(percent, extraText) {
        const td = el('td', 'analytics-progress-cell');
        const line = el('div', 'analytics-progress-line');
        line.appendChild(meter(percent ?? 0, 'analytics-meter-sm'));
        line.appendChild(el('span', 'analytics-progress-value', formatPercent(percent ?? 0)));
        td.appendChild(line);
        if (extraText) td.appendChild(el('div', 'analytics-muted small', extraText));
        return td;
    }

    function errorCell(rate, threshold) {
        const td = el('td');
        const status = errorStatus(rate, threshold);
        const badge = el('span', `analytics-status analytics-status-${status.key}`);
        badge.appendChild(el('span', 'analytics-status-icon', status.key === 'ok' ? '✓' : status.key === 'bad' ? '!' : '–'));
        badge.appendChild(el('span', '', rate === null || rate === undefined ? status.label : formatPercent(rate)));
        badge.title = threshold === null || threshold === undefined ? status.label : `${status.label} (ngưỡng ${formatPercent(threshold)})`;
        td.appendChild(badge);
        return td;
    }

    function renderProjects(rows) {
        const body = byId('analyticsProjectRows');
        if (!body) return;
        if (!rows.length) {
            const tr = el('tr');
            const td = el('td', 'analytics-empty', 'Chưa có dự án.');
            td.colSpan = 7;
            tr.appendChild(td);
            body.replaceChildren(tr);
            return;
        }
        body.replaceChildren(...rows.map(row => {
            const tr = el('tr');
            const nameCell = el('td');
            const name = el('button', 'btn btn-link p-0 analytics-link', row.name);
            name.type = 'button';
            name.dataset.analyticsAction = 'drill-project';
            name.dataset.projectId = String(row.id);
            name.title = 'Chỉ xem dự án này';
            nameCell.appendChild(name);
            if (row.handed_over) nameCell.appendChild(el('span', 'badge text-bg-secondary ms-2', 'Đã bàn giao'));
            tr.appendChild(nameCell);
            tr.appendChild(el('td', 'text-end', `${formatNumber(row.boxes_completed)} / ${formatNumber(row.boxes_total)}`));
            tr.appendChild(el('td', 'text-end', formatNumber(row.pdf_total)));
            tr.appendChild(percentCell(row.entered_percent, `${formatNumber(row.entered)} bản nhập`));
            tr.appendChild(percentCell(row.completed_percent, `${formatNumber(row.completed)} hoàn thành`));
            tr.appendChild(errorCell(row.error_rate_percent, row.error_threshold_percent));
            tr.appendChild(el('td', row.bottleneck ? '' : 'analytics-muted', row.bottleneck || 'Không có'));
            return tr;
        }));
    }

    function renderStaff(rows) {
        const head = byId('analyticsStaffHead');
        const body = byId('analyticsStaffRows');
        if (!head || !body) return;
        const headRow = el('tr');
        STAFF_COLUMNS.forEach(column => {
            const th = el('th', column.type === 'number' ? 'text-end' : '');
            const button = el('button', 'analytics-sort');
            button.type = 'button';
            button.dataset.analyticsAction = 'sort-staff';
            button.dataset.sortKey = column.key;
            const active = state.sortKey === column.key;
            button.textContent = column.label + (active ? (state.sortDir === 'asc' ? ' ▲' : ' ▼') : '');
            th.setAttribute('aria-sort', active ? (state.sortDir === 'asc' ? 'ascending' : 'descending') : 'none');
            th.appendChild(button);
            headRow.appendChild(th);
        });
        head.replaceChildren(headRow);

        if (!rows.length) {
            const tr = el('tr');
            const td = el('td', 'analytics-empty', 'Chưa có sản lượng trong khoảng này.');
            td.colSpan = STAFF_COLUMNS.length;
            tr.appendChild(td);
            body.replaceChildren(tr);
            return;
        }
        const maxEntered = Math.max(1, ...rows.map(row => row.entered || 0));
        body.replaceChildren(...sortStaff(rows, state.sortKey, state.sortDir).map(row => {
            const tr = el('tr');
            const nameCell = el('td');
            nameCell.appendChild(el('div', 'fw-semibold', row.name));
            if (row.username) nameCell.appendChild(el('div', 'analytics-muted small', row.username));
            tr.appendChild(nameCell);
            tr.appendChild(el('td', '', accountTypeLabel(row.account_type)));
            const enteredCell = el('td', 'text-end');
            const enteredLine = el('div', 'analytics-progress-line justify-content-end');
            const bar = meter((row.entered * 100) / maxEntered, 'analytics-meter-sm analytics-meter-inline');
            enteredLine.appendChild(bar);
            enteredLine.appendChild(el('span', 'analytics-progress-value', formatNumber(row.entered)));
            enteredCell.appendChild(enteredLine);
            tr.appendChild(enteredCell);
            tr.appendChild(el('td', 'text-end', formatNumber(row.reviewed)));
            const errorTd = el('td', 'text-end');
            errorTd.textContent = formatPercent(row.error_rate_percent);
            if (row.assessed_entries) errorTd.title = `${row.error_entries}/${row.assessed_entries} bản có lỗi`;
            tr.appendChild(errorTd);
            tr.appendChild(el('td', 'text-end', formatNumber(row.active_days)));
            tr.appendChild(el('td', 'text-end', formatNumber(row.entered_per_day, 1)));
            tr.appendChild(el('td', 'text-end', formatNumber(row.open_dossiers)));
            tr.appendChild(el('td', `text-end${row.overdue_dossiers ? ' analytics-critical-text fw-semibold' : ''}`, formatNumber(row.overdue_dossiers)));
            return tr;
        }));
    }

    function renderProjectSelect(projects, selected) {
        const select = byId('analyticsProject');
        if (!select) return;
        const options = [el('option', '', 'Tất cả dự án')];
        options[0].value = '';
        projects.forEach(project => {
            const option = el('option', '', project.name);
            option.value = String(project.id);
            options.push(option);
        });
        select.replaceChildren(...options);
        select.value = selected === null || selected === undefined ? '' : String(selected);
    }

    function render() {
        const data = state.data;
        if (!data) return;
        renderProjectSelect(data.projects, data.project_id);
        renderKpis(data, state.previous);
        renderDailyChart(data.daily);
        renderStages(data.stages, data.bottleneck);
        renderProjects(data.project_rows);
        renderStaff(data.staff);
        const meta = byId('analyticsMeta');
        if (meta) {
            const scope = data.project_id ? (data.projects.find(p => p.id === data.project_id) || {}).name : 'tất cả dự án';
            meta.textContent = `Từ ${formatShortDate(data.range.start)}/${data.range.start.slice(0, 4)} đến `
                + `${formatShortDate(data.range.end)}/${data.range.end.slice(0, 4)} (${data.range.days} ngày) · ${scope}`;
        }
    }

    // ------------------------------------------------------------------ điều khiển
    function showMessage(text) {
        const box = byId('analyticsMessage');
        if (!box) return;
        box.textContent = text || '';
        box.hidden = !text;
    }

    function setLoading(loading) {
        const root = byId('analytics-pane');
        if (root && root.classList) root.classList.toggle('analytics-loading', Boolean(loading));
    }

    function readFilters() {
        const start = byId('analyticsStart')?.value || '';
        const end = byId('analyticsEnd')?.value || '';
        const project = byId('analyticsProject')?.value || '';
        return { start, end, projectId: project ? Number(project) : null };
    }

    function buildUrl(start, end, projectId) {
        const params = new URLSearchParams();
        if (start) params.set('start', start);
        if (end) params.set('end', end);
        if (projectId) params.set('project_id', String(projectId));
        return `/api/analytics/dashboard?${params.toString()}`;
    }

    async function fetchDashboard(url) {
        const res = await authFetch(url);
        if (!res) return { ok: false, message: '' };
        let body = null;
        try { body = await res.json(); } catch (error) { body = null; }
        if (res.ok && body && body.status === 'ok') return { ok: true, data: body.data };
        const detail = body ? (body.detail || body.message) : null;
        const message = typeof formatApiErrorDetail === 'function' && detail ? formatApiErrorDetail(detail) : (detail || `Lỗi ${res.status}`);
        return { ok: false, message: String(message) };
    }

    function applyPreset(preset) {
        const startInput = byId('analyticsStart');
        const endInput = byId('analyticsEnd');
        if (!startInput || !endInput) return;
        if (preset !== 'custom') {
            const range = computeRange(preset, vietnamToday());
            startInput.value = range.start;
            endInput.value = range.end;
        }
    }

    function initialize() {
        if (state.initialized) return;
        const presetSelect = byId('analyticsPreset');
        if (presetSelect) {
            presetSelect.replaceChildren(...PRESETS.map(item => {
                const option = el('option', '', item.label);
                option.value = item.value;
                return option;
            }));
            presetSelect.value = '30d';
        }
        applyPreset('30d');
        state.initialized = true;
    }

    async function loadAnalyticsDashboard() {
        initialize();
        const filters = readFilters();
        const requestId = ++state.requestId;
        setLoading(true);
        showMessage('');
        try {
            const previous = previousRange(filters.start, filters.end);
            const [current, before] = await Promise.all([
                fetchDashboard(buildUrl(filters.start, filters.end, filters.projectId)),
                previous ? fetchDashboard(buildUrl(previous.start, previous.end, filters.projectId)) : Promise.resolve(null),
            ]);
            if (requestId !== state.requestId) return; // đã có lần tải mới hơn
            if (!current.ok) {
                showMessage(current.message ? `Không tải được thống kê: ${current.message}` : '');
                return;
            }
            state.data = current.data;
            state.previous = before && before.ok ? before.data : null;
            render();
        } catch (error) {
            if (requestId === state.requestId) showMessage(`Không tải được thống kê: ${error.message}`);
        } finally {
            if (requestId === state.requestId) setLoading(false);
        }
    }

    function exportStaffCsv() {
        if (!state.data) return;
        const rows = sortStaff(state.data.staff, state.sortKey, state.sortDir);
        const csv = buildStaffCsv(rows, state.data.range);
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `san-luong-nhan-vien_${state.data.range.start}_${state.data.range.end}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function handleAction(trigger) {
        const action = trigger.dataset.analyticsAction;
        if (action === 'refresh') return loadAnalyticsDashboard();
        if (action === 'export-staff') return exportStaffCsv();
        if (action === 'toggle-daily-table') {
            state.showDailyTable = !state.showDailyTable;
            if (state.data) renderDailyTable(state.data.daily);
            return undefined;
        }
        if (action === 'sort-staff') {
            const key = trigger.dataset.sortKey;
            if (state.sortKey === key) state.sortDir = state.sortDir === 'asc' ? 'desc' : 'asc';
            else {
                state.sortKey = key;
                const column = STAFF_COLUMNS.find(item => item.key === key);
                state.sortDir = column && column.type === 'text' ? 'asc' : 'desc';
            }
            if (state.data) renderStaff(state.data.staff);
            return undefined;
        }
        if (action === 'open-overdue') {
            // Bảng "Hồ sơ cần xử lý" của tab Dự án (project_management.js), lọc theo dự án đang xem, chỉ việc quá hạn.
            const open = window.openActionNeededDossiers;
            if (typeof open !== 'function') return undefined;
            return open(state.data ? state.data.project_id : null, { overdueOnly: true });
        }
        if (action === 'drill-project') {
            const select = byId('analyticsProject');
            if (select) select.value = trigger.dataset.projectId || '';
            return loadAnalyticsDashboard();
        }
        return undefined;
    }

    function handleChange(target) {
        const change = target.dataset.analyticsChange;
        if (change === 'preset') {
            applyPreset(target.value);
            if (target.value === 'custom') return undefined;
            return loadAnalyticsDashboard();
        }
        if (change === 'date') {
            const preset = byId('analyticsPreset');
            if (preset) preset.value = 'custom';
            return loadAnalyticsDashboard();
        }
        if (change === 'project') return loadAnalyticsDashboard();
        return undefined;
    }

    document.addEventListener('click', event => {
        const trigger = event.target && event.target.closest ? event.target.closest('[data-analytics-action]') : null;
        if (trigger) handleAction(trigger);
    });
    document.addEventListener('keydown', event => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        const target = event.target;
        if (!target || !target.dataset || !target.dataset.analyticsAction || target.getAttribute('role') !== 'button') return;
        event.preventDefault();
        handleAction(target);
    });
    document.addEventListener('change', event => {
        if (event.target && event.target.dataset && event.target.dataset.analyticsChange) handleChange(event.target);
    });

    window.loadAnalyticsDashboard = loadAnalyticsDashboard;
    window.DocOpsAnalytics = {
        computeRange, vietnamToday, previousRange, computeDelta, forecastCompletion, niceAxis, sortStaff, buildStaffCsv,
        csvCell, errorStatus, formatPercent, buildUrl, render, handleAction, handleChange, state,
        loadAnalyticsDashboard,
    };
})();
