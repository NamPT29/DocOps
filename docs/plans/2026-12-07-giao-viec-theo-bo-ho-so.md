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

## 2b. Bổ sung sau khi rà XH1–XH6 (người dùng chốt 07/12/2026)

Rà lại `fa5a90c` thấy ba chỗ hở (tái hiện bằng test tạm): kết quả Check nhập của bộ không bị hủy khi bản nhập của bộ đổi
hoặc có thêm PDF sau khi chốt; bộ chỉ có file bìa không giao được mà cũng không chốt được; khung "Bộ hồ sơ đang giữ"
giữ mọi bộ từng nhận. Người dùng trả lời "1. A, 2. lỗi dữ liệu, 3. các bộ đã nhập lên thêm vào phần lịch sử".

- **D11. Khóa bộ sau khi chốt Check nhập** (chọn A). Bộ đã có kết quả chốt (đạt, không đạt, đã xác nhận) thì không ai
  được: sửa, nộp lại, mở lại ("Chuyển về Chờ duyệt"), xóa bản nhập của PDF thuộc bộ; tải thêm hoặc cập nhật PDF vào thư
  mục của bộ; xóa PDF của bộ. Máy chủ chặn (409, lời ghi rõ bộ nào đã chốt); lần tải PDF có file rơi vào bộ đã chốt bị
  từ chối cả lần (như kiểm cấu trúc mục lục hiện có), lời liệt kê các bộ. Muốn sửa thì **Admin bấm "Mở lại bộ"**: bắt buộc
  nhập lý do (như mở khóa bàn giao); kết quả chốt mất hiệu lực, bộ phải chốt lại; kết quả cũ (tỉ lệ, ngưỡng, người chốt,
  người xác nhận) và lý do mở lại được giữ trong nhật ký, không mất. Dự án đã khóa bàn giao thì không mở lại được (D9).
- **D12. Bộ chỉ có bìa là lỗi dữ liệu.** Bộ hồ sơ có PDF nhưng không có PDF văn bản nào (chỉ file bìa) không được giao,
  không được xin, không chốt được; hiện cho Admin ở "Hồ sơ cần xử lý" và tab "Hồ sơ chờ giao" với lời "Bộ hồ sơ chỉ có
  file bìa, chưa có PDF văn bản: tải bổ sung hoặc xóa bìa". Cổng Chuẩn hóa của dự án (XH8) liệt kê bộ này như bộ chưa xong.
- **D13. Lịch sử bộ đã nhập.** Khung trên trang nhập chia hai phần: **"Bộ hồ sơ đang giữ"** = bộ chưa nộp xong, hoặc
  không đạt Check nhập đang chờ người nhập xác nhận; **"Lịch sử"** (mặc định thu gọn) = bộ đã nộp xong: chờ kiểm, đạt,
  hoặc không đạt đã xác nhận, mỗi dòng ghi trạng thái. Bộ trong lịch sử bị người kiểm trả lại PDF thì quay về "đang giữ".
  Điều kiện xin hồ sơ mới (Q3, D4) không đổi.
- **D14. Hiện rõ chỗ sai cho người nhập** (người dùng 07/12/2026: "phần check nhập thì gạch nội dung sai và nội dung sửa
  highlight lên để người nhập biết họ sai ở đâu"). Ở mỗi ô người kiểm tra đã sửa: giá trị người nhập đã nhập hiện
  **gạch ngang**, giá trị người kiểm sửa hiện **tô sáng** ngay cạnh. Áp ở chỗ người nhập xem bản bị sửa (bước "Chờ người
  nhập xác nhận") và khi mở file lỗi của bộ không đạt (XH6). Chi tiết giao diện chốt khi làm lát.

- **D15. Nhập liệu và Check nhập bắt buộc ở mọi dự án** (người dùng 07/12/2026, khi làm XH7: "dự án nào cũng phải bật
  nhập liệu và check nhập (bắt buộc)"). Hai bước này luôn bật, không tắt được trong Cấu hình quy trình; Chuẩn hóa, Bàn
  giao vẫn bật/tắt theo dự án. Nhờ vậy D2 ("kiểm xong" = đã chốt Check nhập) áp được cho mọi dự án (Q1). Lát XH7a.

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

## 2c. Kiểm xong là chờ người nhập xác nhận (người dùng chốt 08/12/2026)

Người dùng báo: kiểm xong một bộ thì người kiểm "không xem được file mình đã kiểm và không xin được hồ sơ mới", muốn
"kiểm xong thì 3 file đều ở trạng thái chờ người nhập xác nhận". Nguyên nhân: file người kiểm có sửa ô sang "chờ người
nhập xác nhận", mà chốt bộ lại đòi mọi PDF văn bản đã "hoàn thành", nên người kiểm phải đợi người nhập; chưa chốt thì
không xin được bộ mới; danh sách "Hồ sơ cần kiểm tra" chỉ hiện file chờ duyệt nên file đã kiểm biến mất.
Người dùng chọn: xác nhận cả bộ một lần; bộ đạt cũng phải xác nhận như bộ không đạt; người kiểm thấy file đã kiểm đến
khi chốt bộ.

- **D16. Kiểm xong file là chờ xác nhận.** Người kiểm bấm xác nhận một file thì file luôn sang "Chờ người nhập xác nhận",
  kể cả khi không sửa ô nào. Chốt Check nhập được khi mọi PDF văn bản của bộ đã kiểm (chờ xác nhận hoặc hoàn thành); lời
  chặn "Bộ hồ sơ chưa kiểm xong: đã kiểm x/y PDF văn bản". File chờ xác nhận tính là đã nộp (người nhập vẫn xin bộ mới
  được khi bộ chưa chốt).
- **D17. Người nhập xác nhận cả bộ một lần**, sau khi bộ đã chốt, cho cả bộ đạt lẫn bộ không đạt. Mọi file của bộ (kể cả
  bìa) đang chờ xác nhận sang "Hoàn thành", giữ giá trị người kiểm đã sửa, ghi lịch sử xác nhận như xác nhận từng file.
  Bộ đã chốt bị khóa sửa (D11) nhưng lệnh xác nhận cả bộ vẫn chạy. Bộ đạt còn file chờ xác nhận có trạng thái mới
  "Đạt, chờ người nhập xác nhận" (passed_unconfirmed): nằm ở "Bộ hồ sơ đang giữ", chặn xin hồ sơ mới và chặn Chuẩn hóa
  như bộ không đạt. Bộ đạt không còn file chờ xác nhận (dữ liệu cũ, mọi file đã hoàn thành) coi như đã qua, không cần
  xác nhận.
- **D18. Người kiểm thấy file đã kiểm của bộ đang giữ đến khi chốt bộ** (chỉ xem). Làm ở lát XC2.
- **D19. Lỗi bìa chỉ tính ở file bìa, sửa bìa là sửa cả bộ** (người dùng 08/12/2026: "file bìa sai chỉ tính trong bìa
  thôi và sửa thì phải sửa hẳn"; chọn "Đồng ý" phương án đề xuất). Bộ có file bìa: ô bìa chỉ tính (cả tử và mẫu tỷ lệ
  lỗi) ở file bìa; file bìa chỉ tính ô bìa; file văn bản không tính ô bìa. Người kiểm lưu file bìa (hoặc người nhập xác
  nhận file bìa) thì ô bìa chép sang bản nhập mới nhất của mọi PDF khác trong bộ (không đổi trạng thái, bỏ qua PDF đã khóa
  bàn giao). Bộ không có file bìa giữ như cũ. Khác biệt vô hình (dấu cách thừa, cách gõ dấu) vẫn tính lỗi (người dùng chọn
  "Vẫn tính lỗi"). Đánh giá đã lưu trước thay đổi không tính lại. Lát XC3.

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
| XH6b | Khóa bộ sau khi chốt (D11): máy chủ chặn sửa/nộp lại/mở lại/xóa bản nhập, tải thêm/cập nhật/xóa PDF của bộ đã chốt; Admin "Mở lại bộ" có lý do, giữ kết quả cũ trong nhật ký | trước XH7, XH8 |
| XH6c | Bộ chỉ có bìa là lỗi dữ liệu (D12); trang nhập tách "Bộ hồ sơ đang giữ" và "Lịch sử" (D13) | trước XH7 |
| XH6d | Gạch ngang giá trị sai, tô sáng giá trị đã sửa ở ô người kiểm sửa (D14) | |
| XH7a | Nhập liệu, Check nhập bắt buộc ở mọi dự án (D15) | trước XH7 |
| XH7 | Người kiểm tra: nút **Xin hồ sơ để kiểm** (Q7, D7) | cần XH5 |
| XH8 | Chuẩn hóa và Bàn giao theo dự án (D5): bỏ cột theo hộp, chỉ chạy khi mọi bộ đã qua Check nhập. Trạng thái cũ theo hộp tính sang dự án (migration 0026, người dùng chọn 07/12/2026) | đã làm |
| XH9 | Dọn: dữ liệu demo + kịch bản demo, thống kê/xuất Excel (người nhập theo bộ), tài liệu thiết kế, HANDOVER. Làm thành XH9a (thống kê cả hai vai), XH9b (demo không giao sẵn, kịch bản tự xin), XH9c (tài liệu) | đã làm |
| XC1 | D16, D17 phía máy chủ: kiểm xong file luôn chờ xác nhận, chốt khi đã kiểm hết, xác nhận cả bộ cho bộ đạt và không đạt | 08/12/2026 |
| XC2 | Giao diện: người kiểm thấy file đã kiểm đến khi chốt (D18), nút xác nhận cả bộ cho bộ đạt, nhãn hàng đợi, nhãn trạng thái mới | sau XC1 |
| XC3 | D19: lỗi ô bìa chỉ tính ở file bìa; sửa bìa ở file bìa chép sang cả bộ | 08/12/2026 |

Ước lượng: 12 lát code (thêm XH6b, XH6c, XH6d), mỗi lát một phiên làm việc. Sau khi cập nhật máy chủ thật, phân công theo hộp cũ không còn
hiệu lực (D8): nhân viên xin lại việc. Vẫn phải sao lưu CSDL trước khi cập nhật (runbook sẽ ghi).
