# Giao việc theo bộ hồ sơ, nhân viên tự xin việc (kế hoạch, người dùng đã duyệt 07/12/2026)

Ngày 07/12/2026. Người dùng yêu cầu và chốt trong hội thoại (các câu trả lời ghi nguyên ý ở mục 1).
Tài liệu này chỉ là kế hoạch: chưa có dòng code nào đổi. Mỗi lát làm theo AGENTS.md
(test mục tiêu → mutation → commit → gate ĐẠT → push `main` → báo cáo theo mẫu).

## 1. Yêu cầu đã chốt

| # | Nội dung | Nguồn |
|---|---|---|
| Q1 | Áp dụng cho **mọi dự án** (bật hay chưa bật quy trình) | người dùng |
| Q2 | Đơn vị giao việc là **bộ hồ sơ**: mỗi lần xin chỉ nhận **1 bộ hồ sơ**; một hộp có 1, 2 hoặc 3 bộ hồ sơ | người dùng |
| Q3 | Người nhập: **nộp xong** các bộ đang giữ mới được xin bộ mới. "Nộp xong" = mọi PDF văn bản (không tính file bìa) đã có bản nhập mới nhất ở trạng thái Chờ duyệt hoặc Đã duyệt; còn nháp hoặc bị trả lại thì chưa xin được | người dùng (chọn khuyến nghị) |
| Q4 | Khi xin, hệ thống tự giao **1 bộ hồ sơ nguyên vẹn** theo thứ tự **Năm → Hộp → Hồ sơ** | người dùng (chọn khuyến nghị) |
| Q5 | Người chưa giữ bộ nào xin được ngay; **Admin vẫn giao tay**, không bị giới hạn 1 bộ | người dùng (chọn khuyến nghị) |
| Q6 | Điều kiện "nộp xong" chỉ xét **trong cùng dự án** | người dùng ("a. đồng ý") |
| Q7 | **Người kiểm tra cũng xin việc**: nhận 1 bộ hồ sơ **đã nhập xong** (mọi PDF đã nộp), không phải bộ do chính mình nhập (BR-04); **kiểm xong** bộ đang giữ mới xin bộ mới | người dùng ("b. xin hồ sơ đã được nhập" + chọn khuyến nghị) |
| Q8 | **Check nhập liệu tính theo bộ hồ sơ**: tỉ lệ lỗi, chốt đạt/không đạt đều theo từng bộ (bộ không đạt: xem D4) | người dùng |
| Q9 | Admin giao tay / thu hồi / chuyển giao **theo bộ hồ sơ** | người dùng (chọn khuyến nghị) |
| Q10 | **Mỗi bộ hồ sơ có hạn riêng**, tính từ lúc nhận, dùng số ngày "Hạn giao" của dự án (mặc định 2 ngày) | người dùng (chọn khuyến nghị) |

## 2. Cách hiểu đã duyệt

Người dùng duyệt các mục dưới đây ngày 07/12/2026, sửa D4, D5, D8 (ghi "(sửa)"); các mục khác giữ như đề xuất.

- **D1. Bộ hồ sơ** = thư mục hồ sơ ngay dưới thư mục hộp (`2020\003\0007\`). Khóa: `folder_key` = đường dẫn
  thư mục đó trong dự án (`2020/003/0007`). Dự án không có cấp hồ sơ (PDF nằm thẳng trong thư mục hộp) thì cả hộp là một bộ.
- **D2. "Kiểm xong"** một bộ (Q7) = bộ đó **đã chốt kết quả Check nhập liệu** (đạt, hoặc không đạt và đã trả về người nhập theo D4).
- **D3. Ai chốt Check nhập của một bộ**: người kiểm tra đang giữ bộ đó, hoặc Admin. Không ai chốt bộ có bản nhập của chính mình (BR-04 như hiện nay).
- **D4 (sửa). Bộ không đạt ngưỡng** (Q8): người dùng: "bộ không đạt ngưỡng thì highlight file lỗi và lỗi người check đã sửa";
  chọn "Trả về người nhập xem và xác nhận". Bộ được trả về người nhập; người nhập thấy **file có lỗi** và **các ô người
  kiểm tra đã sửa** được tô sáng, bấm xác nhận đã xem; xác nhận xong bộ coi như qua Check nhập (dữ liệu đã được người
  kiểm sửa). **Bỏ "Admin duyệt kèm lý do"**. Kết quả không đạt vẫn lưu (tỉ lệ, ngưỡng đã dùng) để thống kê lỗi.
  Check nhập chỉ một vòng.
- **D5 (sửa). Chuẩn hóa và Bàn giao làm theo cả dự án**: Admin chỉ chạy được khi **mọi bộ hồ sơ của dự án đã qua
  Check nhập** (đạt, hoặc không đạt đã được người nhập xác nhận); Chuẩn hóa xong mới Bàn giao. Bỏ cột Chuẩn hóa/Bàn giao
  theo từng hộp trong bảng quy trình.
- **D6. Bỏ tự chia** ở mọi dự án, cho cả người nhập lẫn người kiểm tra (vì cả hai đều tự xin): lúc tải PDF và lúc
  "Lưu người tham gia" không chia nữa. Người bị gỡ khỏi nhóm thì các bộ họ đang giữ trở về "chưa giao".
  Chữ hướng dẫn "Phân chia lại …" trong hộp thoại Người tham gia sửa theo.
- **D7. Chọn bộ cho người kiểm tra**: bộ đã nhập xong, chưa có người kiểm, không có bản nhập của chính người xin,
  theo thứ tự Năm → Hộp → Hồ sơ.
- **D8 (sửa). Dữ liệu đang có: không chuyển đổi** (người dùng: "không cần, hồ sơ còn lại có thể chia cho người khác").
  Phân công theo hộp cũ không mang sang: mọi bộ hồ sơ bắt đầu ở trạng thái "chưa giao". Bản nhập đã có giữ nguyên.
  Bộ đã nhập xong (mọi PDF đã nộp) chờ người kiểm tra xin; bộ nhập dở thì người nhập kế tiếp xin được và nhận luôn
  các bản nháp trong bộ (như khi chuyển giao hộp hiện nay). Kết quả Check nhập theo hộp cũ không tính cho bộ hồ sơ.
- **D9. Dự án đã khóa bàn giao** thì không xin, không giao được.
- **D10. CTV** xin được việc nhập (không được làm người kiểm tra, như hiện nay).

## 3. Thiết kế kỹ thuật (tóm tắt)

- **Migration 0025** (không sửa schema 0001, không sửa migration cũ; chạy được SQLite và PostgreSQL):
  - bảng `dossier_assignments`: `project_id`, `case_id` (CASCADE theo hộp), `folder_key`, `role` (`input`/`reviewer`),
    `user_id`, `assigned_by_user_id`, `assigned_at`, `due_at`, `deadline_days`, `ended_at`, `ended_by_user_id`, `end_reason`;
    chỉ một dòng đang hiệu lực cho mỗi (bộ, vai trò) — chỉ mục duy nhất có điều kiện `ended_at IS NULL`;
  - bảng `dossier_entry_qc_results`: như `case_entry_qc_results` thêm `folder_key`, duy nhất (`case_id`, `folder_key`, `round`);
    lưu kèm ngưỡng đã dùng (`threshold_percent`) như quy tắc hiện có; thêm thời điểm và người xác nhận (D4);
  - cột `folder_key` (có thể trống) cho `project_assignment_history`;
  - không chuyển dữ liệu (D8).
- `project_cases.assigned_input_user_id`, `assigned_reviewer_user_id`, bảng `case_input_assignments` **thôi dùng**, không chuyển
  dữ liệu (D8; để nguyên cột/bảng, việc xóa để lát sau nếu người dùng muốn).
- Một chỗ duy nhất quyết định ai nhập / ai kiểm một PDF: đồng bộ văn bản (`sync_project_assets_to_documents`) đọc
  `dossier_assignments` theo thư mục của PDF. Quyền sửa/duyệt bản nhập (`submission_repository`, lịch sử duyệt) đổi theo.
- API mới (tên dự kiến): `GET/POST /api/projects/{id}/dossiers/request-input`, `GET/POST /api/projects/{id}/dossiers/request-review`,
  Admin: danh sách bộ chưa giao, giao, thu hồi/chuyển giao theo bộ; Check nhập: `…/entry-qc` theo bộ.
- Mọi thao tác xin/giao khóa dòng dự án trước khi chọn bộ để hai người bấm cùng lúc không nhận trùng.

## 4. Các lát

| Lát | Nội dung | Ghi chú |
|---|---|---|
| XH0 | Kế hoạch này + STATUS | chỉ tài liệu |
| XH1 | Migration 0025 + model (không chuyển dữ liệu, D8); test SQLite (bật khóa ngoại), SQL PostgreSQL ngoại tuyến, thử tay PostgreSQL 16 thật; ghi runbook | chưa đổi hành vi |
| XH2 | Đồng bộ văn bản và quyền nhập/duyệt đọc theo bộ hồ sơ; phân công theo hộp cũ thôi dùng | |
| XH3 | Admin: tab "Hồ sơ chờ giao" (thay "Hộp chờ giao nhập"), giao/thu hồi/chuyển giao/quá hạn theo bộ; bỏ tự chia (D6) | |
| XH4 | Người nhập: "Bộ hồ sơ đang giữ" + nút **Xin hồ sơ mới** (Q3–Q6) | |
| XH5 | Check nhập theo bộ hồ sơ (Q8, D2, D3): tính tỉ lệ, chốt theo bộ | |
| XH6 | Bộ không đạt (D4): trả về người nhập, tô sáng file lỗi và ô đã sửa, người nhập xác nhận; bỏ "Duyệt kèm lý do" | cần XH5 |
| XH7 | Người kiểm tra: nút **Xin hồ sơ để kiểm** (Q7, D7) | cần XH5 |
| XH8 | Chuẩn hóa và Bàn giao theo dự án (D5): bỏ cột theo hộp, chỉ chạy khi mọi bộ đã qua Check nhập | |
| XH9 | Dọn: dữ liệu demo + kịch bản demo, thống kê/xuất Excel (người nhập theo bộ), tài liệu thiết kế, HANDOVER | |

Ước lượng: 9 lát code, mỗi lát một phiên làm việc. Sau khi cập nhật máy chủ thật, phân công theo hộp cũ không còn
hiệu lực (D8): nhân viên xin lại việc. Vẫn phải sao lưu CSDL trước khi cập nhật (runbook sẽ ghi).
