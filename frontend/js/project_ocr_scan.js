// Quét OCR cả dự án (DEMO-OCR): Admin bấm một lần, máy chủ đọc trước mọi bộ hồ sơ chưa giao ở luồng nền.
// Chỉ tạo gợi ý, không tạo bản nhập. Khung tiến độ nằm dưới danh sách dự án (admin.html #projectOcrScanPanel).
const OCR_SCAN_POLL_MS = 1500;
const OCR_SCAN_ACTIVE = ['queued', 'running'];
let ocrScanWatch = 0;

function ocrScanUrl(project) {
    return `/api/projects/${Number(project.id)}/ocr-scan`;
}

function ocrScanDuration(seconds) {
    const total = Math.max(0, Math.round(Number(seconds) || 0));
    if (total < 60) return `${total} giây`;
    const minutes = Math.round(total / 60);
    return minutes < 60 ? `${minutes} phút` : `${Math.floor(minutes / 60)} giờ ${minutes % 60} phút`;
}

function ocrScanText(job) {
    const total = Number(job.files_total) || 0;
    const done = Number(job.files_done) || 0;
    const read = Number(job.files_read) || 0;
    const elapsed = Number(job.elapsed_seconds) || 0;
    const parts = [`${done}/${total} PDF`];
    if (job.files_reused) parts.push(`${job.files_reused} đã đọc từ trước`);
    if (job.files_assigned) parts.push(`${job.files_assigned} bỏ qua vì vừa giao cho nhân viên`);
    parts.push(`${Number(job.error_count) || 0} lỗi`);
    if (elapsed) parts.push(`đã chạy ${ocrScanDuration(elapsed)}`);
    // Chỉ ước tính khi đang chạy và đã đọc thật ít nhất một file.
    if (OCR_SCAN_ACTIVE.includes(job.state) && read && done < total) {
        parts.push(`còn khoảng ${ocrScanDuration(elapsed / read * (total - done))}`);
    }
    return parts.join(' · ');
}

function renderOcrScanPanel(project, job) {
    const panel = document.getElementById('projectOcrScanPanel');
    if (!panel) return;
    const active = OCR_SCAN_ACTIVE.includes(job.state);
    const title = document.createElement('strong');
    title.textContent = `Quét OCR “${project.name}”: ${job.message || ''}`;
    const progress = document.createElement('progress');
    progress.className = 'w-100 d-block my-2';
    progress.max = Number(job.files_total) || 1;
    progress.value = Number(job.files_done) || 0;
    const detail = document.createElement('div');
    detail.className = job.state === 'error' ? 'small text-danger' : 'small text-muted';
    detail.textContent = ocrScanText(job);
    const children = [title, progress, detail];
    if (job.errors && job.errors.length) {
        const failed = document.createElement('div');
        failed.className = 'small text-danger';
        failed.textContent = `Không đọc được: ${job.errors.join('; ')}`;
        children.push(failed);
    }
    if (active) {
        const stop = document.createElement('button');
        stop.type = 'button';
        stop.className = 'btn btn-outline-danger btn-sm mt-2';
        stop.textContent = 'Dừng quét';
        stop.addEventListener('click', () => {
            stop.disabled = true;
            stopProjectOcrScan(project);
        });
        children.push(stop);
    } else if (job.state === 'done') {
        const next = document.createElement('div');
        next.className = 'small mt-1';
        next.textContent = 'Nhân viên xin hồ sơ rồi mở PDF là thấy ô điền sẵn, vẫn phải soát ô viền vàng.';
        children.push(next);
    }
    panel.replaceChildren(...children);
    panel.classList.remove('d-none');
}

async function ocrScanRequest(project, options) {
    const response = await authFetch(ocrScanUrl(project), options);
    if (!response) return null;
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
        const error = new Error(formatApiErrorDetail(body.detail || body.message));
        error.status = response.status;
        throw error;
    }
    return body.data || {};
}

async function stopProjectOcrScan(project) {
    try {
        await ocrScanRequest(project, { method: 'DELETE' });
    } catch (error) {
        alert(`Không dừng được: ${error.message}`);
    }
}

async function startProjectOcrScan(project, { pollMs = OCR_SCAN_POLL_MS } = {}) {
    if (!project || !Number(project.id)) return null;
    const watch = ++ocrScanWatch; // bấm dự án khác thì khung chuyển sang dự án đó, lượt theo dõi cũ tự thôi
    try {
        let job = await ocrScanRequest(project, { cache: 'no-store' });
        if (!job) return null;
        if (!OCR_SCAN_ACTIVE.includes(job.state)) {
            if (!confirm(`Quét OCR các bộ hồ sơ chưa giao của dự án “${project.name}”?\n\n`
                + 'Máy chủ đọc từng PDF ở chế độ nền, có thể đóng trang. Kết quả chỉ là gợi ý, chưa tạo bản nhập nào.')) return null;
            job = await ocrScanRequest(project, { method: 'POST' });
        }
        let shown = false;
        while (job && watch === ocrScanWatch) {
            renderOcrScanPanel(project, job);
            // Nhiều dự án thì khung nằm khuất cuối trang: cuộn tới một lần để thấy đang chạy.
            if (!shown) document.getElementById('projectOcrScanPanel')?.scrollIntoView({ block: 'center' });
            shown = true;
            if (!OCR_SCAN_ACTIVE.includes(job.state)) return job;
            await new Promise(resolve => setTimeout(resolve, pollMs));
            if (watch === ocrScanWatch) job = await ocrScanRequest(project, { cache: 'no-store' });
        }
    } catch (error) {
        // 409 là thông báo nghiệp vụ (hết hồ sơ để quét), không phải lỗi.
        alert(error.status === 409 ? error.message : `Lỗi quét OCR: ${error.message}`);
    }
    return null;
}
