const assert = require('node:assert/strict');
const fs = require('node:fs');

const adminHtml = fs.readFileSync('frontend/admin.html', 'utf8');
const managementSource = fs.readFileSync('frontend/js/project_management.js', 'utf8');
const reportsSource = fs.readFileSync('frontend/js/project_reports.js', 'utf8');

assert(!adminHtml.includes('onclick="exportExcelByTemplate()"'));
assert(!adminHtml.includes('onclick="exportExcelByTemplate(true)"'));
// V2: một nút "Xuất Excel" mở hộp thoại chọn phạm vi (project_detail_panel_selfcheck.js kiểm hành vi).
assert(managementSource.includes("label: 'Xuất Excel'"));
assert(managementSource.includes('handler: () => chooseProjectExport(project.id)'));
assert(reportsSource.includes('async function exportProjectReports(projectId, includePendingReview, {confirmed = false} = {})'));
assert(reportsSource.includes("params.set('include_pending_review', 'true')"));
assert(reportsSource.includes('/api/projects/${project.id}/export-jobs?'));
assert(/src=["']auth\.js\?v=[^"']+["']/.test(adminHtml));

console.log('Admin export all self-check: OK');
