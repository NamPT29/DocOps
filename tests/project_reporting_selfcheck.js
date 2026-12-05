const assert = require('node:assert/strict');
const fs = require('node:fs');

const html = fs.readFileSync('frontend/admin.html', 'utf8');
const source = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const reportsSource = fs.readFileSync('frontend/js/project_reports.js', 'utf8');
const app = fs.readFileSync('frontend/app.js', 'utf8');
const adminPanel = fs.readFileSync('frontend/js/admin_panel.js', 'utf8');

assert(!html.includes('id="review-tab"'));
assert(!html.includes('id="review-pane"'));
assert(!html.includes('id="data-tab"'));
assert(!html.includes('id="data-pane"'));
assert(!html.includes('id="inventory-tab"'));
assert(!html.includes('id="inventory-pane"'));
assert(!html.includes('id="assignment-tab"'));
assert(!html.includes('id="assignment-pane"'));
assert(html.includes('phân nhân sự trong <strong>Quản lý Dự án</strong>'));
assert(html.includes('id="projectReportsModal"'));
assert(html.includes('id="projectReportsFolderTree"'));
assert(html.includes('id="projectExportStatus"'));
assert(html.includes('js/project_reports.js'));
assert(source.includes("openProjectReports(project.id, 'review')"));
// U2: không còn mục menu riêng cho hồ sơ hoàn chỉnh; chuyển bằng nút trong hộp thoại.
assert(!source.includes("openProjectReports(project.id, 'completed')"));
assert(html.includes('data-admin-action="project-reports-completed"'));
assert(source.includes("'Chỉ xuất hồ sơ đã kiểm duyệt'"));
assert(source.includes("'Xuất toàn bộ'"));
assert(source.includes("'Thêm / cập nhật PDF'"));
assert(source.includes("'Quản lý / xóa PDF'"));
assert(source.includes("'Xem hồ sơ đã nhập'"));
assert(!source.includes("Hồ sơ / Xuất"));
assert(reportsSource.includes('/submission-folders?${params.toString()}'));
assert(reportsSource.includes('/submissions?${params.toString()}'));
assert(reportsSource.includes('/export-jobs?${params.toString()}'));
assert(reportsSource.includes("folders.sort((left, right)"));
assert(reportsSource.includes("url.hash = 'projects'"));
assert(app.includes("returnTarget === 'project_review' || returnTarget === 'project_completed'"));
assert(adminPanel.includes("params.set('project_id', navigation.projectId)"));
assert(adminPanel.includes("params.set('return_project', navigation.projectId)"));

console.log('project reporting self-check passed');
