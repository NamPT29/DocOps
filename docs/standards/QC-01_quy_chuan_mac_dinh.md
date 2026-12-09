# QC-01. Quy chuẩn mặc định cho dự án số hóa (v0.4.2, 05/12/2026; tài liệu cập nhật 09/12/2026)

**Mục đích:** các câu hỏi nghiệp vụ chưa có câu trả lời chính thức được chốt tạm bằng giá trị mặc định ở đây, để hệ thống làm được ngay.
Khi có thông tin thật (từ Duy Vũ hoặc khách hàng), chỉ cần **sửa giá trị trong tài liệu này và nâng phiên bản**.

Quy ước:
- Mỗi mục có mã `QC-xx` để code, test và tài liệu đồ án tham chiếu.
- Cột **Nguồn**: `Mẫu` = lấy từ file công cụ/dữ liệu thật đã phân tích (`docs/plans/2026-10-04-sample-files-analysis.md`); `Giả định` = chưa có căn cứ, cần xác nhận.
- Mọi giá trị có thể khác nhau giữa các dự án sẽ là **cấu hình theo dự án**, lấy giá trị trong tài liệu này làm mặc định khi tạo dự án.

## Bảng tổng hợp các quyết định tạm

| Mã | Câu hỏi | Mặc định | Nguồn | Cấu hình theo dự án |
|---|---|---|---|---|
| QC-01 | Chuẩn metadata đầu ra | **Khối Nhà nước** (bộ trường `Metadata_Tong`, gói SIP). Chỉ có một chuẩn xuất | Mẫu | Không |
| QC-02 | Mã cơ quan, ký hiệu hồ sơ | Admin nhập khi tạo dự án; hệ thống ghép mã theo QC-03 | Giả định | Có |
| QC-03 | Mã hồ sơ / mã văn bản | `{Mã cơ quan}.{Năm}.{Số HS 2 chữ số}[.{Ký hiệu}]` / mã hồ sơ + `.{STT 7 chữ số}` | Mẫu | Ký hiệu: có |
| QC-04 | Cây thư mục bàn giao | `<Gốc>\<Mã cơ quan>\<Năm>\<Mã hồ sơ>\<Mã văn bản>.pdf` (rút gọn từ 08/12/2026, bỏ cấp THBQ và Mã phông) | Mẫu + người dùng chọn | Gốc: không (theo tên dự án) |
| QC-05 | Ngày văn bản | **1 ô** `dd/mm/yyyy`; cho phép thiếu ngày/tháng (xem mục "Ngày thiếu thông tin") | Mẫu | Không |
| QC-06 | Tính sản lượng scan | **Quy đổi A4** = A4×1 + A3×2 + A2×4 + A1×8 + A0×16, vượt khổ >10% tính lên 1 khổ | Mẫu | Không (scan làm ngoài phần mềm từ 04/12/2026; giữ làm tham khảo) |
| QC-07 | Giấy xấu | Đánh dấu ở **cấp hộp** khi chỉnh lý (chỉnh lý làm ngoài phần mềm). Hệ số đơn giá **1,3** | Giả định | Không (chi trả tính ngoài phần mềm) |
| QC-08 | Kiểm tra chất lượng | Ngưỡng lỗi 5%; check nhập liệu một vòng; hạn giữ bộ hồ sơ 2 ngày | BA v1.0 | Có |
| QC-09 | Chấm công | NS / CC / NS.OT / CC.OT; tối đa 4 việc/người/ngày; ≤ 14 giờ/ngày; hệ số OT 1,2; Chủ nhật 1,4 | Mẫu | Không (chi trả tính ngoài phần mềm) |
| QC-10 | Định mức công việc | Theo bảng QC-10 bên dưới | Mẫu + giả định | Có |
| QC-11 | Dữ liệu OCR cho đồ án | Dùng metadata đã bàn giao làm nhãn, **chỉ trên máy nội bộ**, chờ Duy Vũ cho phép | Giả định | — |

---

## QC-01. Chuẩn metadata đầu ra

Một hồ sơ xuất duy nhất, áp cho mọi dự án (không còn cài đặt theo dự án từ v0.4.2):

| Hồ sơ xuất | Dùng cho | Định dạng |
|---|---|---|
| `NN-SIP` | Cơ quan khối Nhà nước, ví dụ Sở Nội vụ, Bộ Y tế | Excel 2 sheet `Metadata_HS` + `MetadataVB` theo `Metadata_Tong`, tên trường ở dòng 1, đưa vào tool SIP |

Hồ sơ xuất khối Đảng (`DANG-HD40`) đã bỏ theo quyết định của người dùng ngày 05/12/2026: hệ thống chỉ tập trung vào khối Nhà nước.

## QC-03. Mã định danh

- **Mã hồ sơ:** `{Mã cơ quan}.{Năm}.{Số hồ sơ}[.{Ký hiệu}]`, ví dụ `H05.02.02.2008.01.HC`.
  - Mã cơ quan: Admin nhập khi tạo dự án (bắt buộc).
  - Năm: năm của hộp chứa hồ sơ, tức thư mục năm ngay trên thư mục hộp (`<Năm>\<Hộp>\<Hồ sơ>`). Dự án tải PDF theo `<Hộp>\<Hồ sơ>` (không có cấp Năm) thì dùng **Năm của hồ sơ** trong Cài đặt dự án (migration 0029); có thư mục Năm thì thư mục thắng. Thiếu cả hai thì Xem trước đóng gói báo "Không đọc được năm".
  - Số hồ sơ: đọc từ tên thư mục hồ sơ (ví dụ `0001` → 1, `12a` → 12 kèm hậu tố `a`), bù 0 cho đủ 2 chữ số (`1` → `01`; từ 100 giữ nguyên). Số hồ sơ **đánh liên tục trong cả năm**, không đánh lại từ 1 ở mỗi hộp (người dùng xác nhận 05/12/2026): mã hồ sơ không có số hộp, nên trong một năm không được có hai hồ sơ cùng số.
  - Ký hiệu: tùy chọn, lấy ở Cài đặt dự án (ví dụ `HC`); áp cho mọi hồ sơ của dự án.
- **Mã văn bản:** mã hồ sơ + `.` + STT 7 chữ số, ví dụ `H05.02.02.2008.01.HC.0000001`. STT đánh theo **thứ tự tự nhiên** của tên file trong thư mục hồ sơ (QC-12).
- **File bìa** (tên file chứa `BIA`, không phân biệt chữ hoa thường và dấu, ví dụ `BIA.pdf`, `Bìa.pdf`) không tính là văn bản: không đánh STT, đi theo hồ sơ với tên `<Mã hồ sơ>_BIA.pdf`. Ô bìa chỉ tính lỗi ở file bìa; sửa bìa là sửa cho cả bộ hồ sơ.

## QC-04. Cây thư mục bàn giao

```
<Gốc>\<Mã cơ quan>\<Năm>\<Mã hồ sơ>\<Mã văn bản>.pdf
<Gốc>\<Mã cơ quan>\<Năm>\<Mã hồ sơ>\<Mã hồ sơ>_BIA.pdf
```
- `<Gốc>` là `CSDL_SOHOA_<tên dự án không dấu>`.
- `<Năm>` cùng năm với mã hồ sơ (QC-03): năm của hộp.
- Từ 08/12/2026 (người dùng chọn tối giản đóng gói): bỏ cấp THBQ viết tắt và Mã phông khỏi đường dẫn; hệ thống không đọc mục lục khi đóng gói. Dạng đầy đủ theo mẫu khảo sát là `<Gốc>\<Cơ quan>\<Năm>\<THBQ viết tắt>\<Mã phông>\<Mã hồ sơ>\<Mã văn bản>[_signed].pdf`, giữ làm tham khảo khi bên nhận yêu cầu.
- Hậu tố `_signed` (sau khi ký số) do công cụ ký ngoài hệ thống thêm.
- Xem trước đóng gói báo vấn đề theo từng file: chưa có Mã cơ quan; file không nằm trong thư mục hồ sơ; tên thư mục hồ sơ không đọc được số; không đọc được năm; văn bản chưa hoàn thành nhập liệu.
- Tên thư mục và tên file: chỉ chữ không dấu, số, `.`, `_`, `-`; không khoảng trắng.

## Bộ trường hồ sơ (hồ sơ xuất `NN-SIP`)

| Trường | Tên kỹ thuật | Kiểu | Bắt buộc | Ghi chú |
|---|---|---|---|---|
| Mã hồ sơ | fileCode | Chuỗi ≤ 100 | Có | Sinh tự động (QC-03) |
| Tiêu đề hồ sơ | title | Chuỗi ≤ 1000 | Có | Từ bìa đã nhập |
| Thời hạn bảo quản | maintenance | Mã | Có | QC-13; từ ô bìa "Thời hạn bảo quản" nếu biểu mẫu có |
| Chế độ sử dụng | mode | Mã | Có | Mặc định `01` |
| Ngôn ngữ | language | Mã | Có | Mặc định `01` (tiếng Việt) |
| Thời gian bắt đầu / kết thúc | startDate / endDate | dd/mm/yyyy | Có | Từ bìa đã nhập |
| Từ khóa | keyword | Chuỗi | Không | |
| Tổng số văn bản | totalDoc | Số | Có | Tự đếm |
| Số tờ | numberOfPaper | Số | Có | Từ bìa đã nhập |
| Số trang | numberOfPage | Số | Có | Tự đếm từ PDF |
| Tình trạng vật lý | format | Chuỗi | Không | Mặc định `Bình thường` |
| Ký hiệu thông tin, Mức độ tin cậy, Mã hồ sơ giấy, Chế độ dự phòng, Tình trạng dự phòng, Ghi chú | | | Không | Mức độ tin cậy mặc định `02` |
| Bổ sung: Mục lục số, Hộp số, Hồ sơ số, Tên phông, Mã phông, Giai đoạn/Nhiệm kỳ, Path | | | Có (trừ nhiệm kỳ) | Hộp số, Hồ sơ số, Path theo thư mục; Mục lục số, Tên phông, Mã phông, Giai đoạn để trống (từ 08/12/2026) |

Thông tin hồ sơ lấy ở bản nhập của file bìa (chưa nhập bìa thì file đầu tiên đã nhập của hồ sơ), dò ô theo nhãn biểu mẫu: Tiêu đề hồ sơ, Thời gian bắt đầu, Thời gian kết thúc, Thời hạn bảo quản, Số tờ.

## Bộ trường văn bản (mặc định)

| Trường | Tên kỹ thuật | Kiểu | Bắt buộc | Quy tắc nhập |
|---|---|---|---|---|
| Tên loại văn bản | typeName | Danh mục QC-14 | Có | **IN HOA**, chọn từ danh mục |
| Số của văn bản | codeNumber | Chuỗi ≤ 11 | Không | Giữ số 0 đầu (`01`); văn bản không số để trống |
| Ký hiệu văn bản | codeNotation | Chuỗi ≤ 30 | Không | Bắt đầu bằng `/`, ví dụ `/2008/CT-UBND` |
| Ngày văn bản | issuedDate | dd/mm/yyyy | Có | QC-05 |
| Cơ quan ban hành | organName | Chuỗi ≤ 200 | Có | **IN HOA** |
| Trích yếu | subject | Chuỗi ≤ 500 | Có | Viết hoa chữ đầu câu, không dấu chấm cuối |
| Ngôn ngữ, Chế độ sử dụng, Mức độ tin cậy | | Mã | Có | Mặc định `01`, `01`, `02` |
| Số trang | numberOfPage | Số | Có | Tự đếm từ PDF |
| Người ký | | Chuỗi ≤ 50 | Không | |
| Bút tích, Ký hiệu thông tin, Từ khóa, Tình trạng vật lý, Ghi chú | | | Không | |

### Ngày thiếu thông tin (QC-05)
- Đủ ngày: `08/01/2008`.
- Thiếu ngày: `00/01/2008`. Thiếu ngày và tháng: `00/00/2008`. Không xác định năm: để trống và ghi chú.
- Kiểm tra: ngày ≤ 31, tháng ≤ 12, năm trong [1945, năm hiện tại]; ngày văn bản nằm trong khoảng thời gian của hồ sơ thì hợp lệ, ngoài khoảng thì cảnh báo, không chặn.

## QC-06. Đếm trang theo khổ giấy

| Khổ | Kích thước chuẩn (point) | Hệ số quy đổi A4 |
|---|---|---|
| A0 | 2384 × 3370 | 16 |
| A1 | 1684 × 2384 | 8 |
| A2 | 1190 × 1684 | 4 |
| A3 | 842 × 1190 | 2 |
| A4 | 595 × 842 | 1 |
| A5 | 420 × 595 | 1 (tính như A4, *giả định*) |

- Diện tích trang vượt khổ chuẩn quá **10%** thì tính lên một khổ. Nhỏ hơn A5 tính A5, lớn hơn A0 tính A0.
- File không đọc được: số trang `-1`, đưa vào danh sách lỗi, không tính sản lượng.

## QC-08. Kiểm tra chất lượng và hạn xử lý (chi tiết)
- **Ngưỡng lỗi của bộ hồ sơ (BR-07)**: 5%. Khác với "tỷ lệ lỗi tối đa của biểu mẫu" (xếp *một báo cáo* vào loại lỗi); hai ngưỡng tồn tại song song, đặt tên phân biệt.
- **Check nhập liệu chỉ một vòng, theo bộ hồ sơ**: tỉ lệ lỗi của bộ nhỏ hơn ngưỡng thì bộ đạt, ngược lại không đạt; đạt hay không đạt, người nhập đều xem các ô bị sửa và xác nhận cả bộ, Chuẩn hóa chỉ bắt đầu khi mọi bộ đã được xác nhận. Không lấy mẫu, không check chéo vòng 2.
- **Hạn giữ bộ hồ sơ**: 2 ngày **lịch**, tính đủ 48 giờ kể từ lúc được giao hoặc tự xin bộ (không trừ thứ Bảy, Chủ nhật, ngày lễ), vì CTV làm cả cuối tuần. *(giả định)*
- Giới hạn nhập: tỷ lệ 0–100; hạn 1–365 ngày; hệ số > 0 và ≤ 10 (chặn gõ nhầm "13" thay vì "1,3").

## Cách áp dụng giá trị mặc định
- Trường cấu hình dự án **để trống = theo QC-01 hiện hành**. QC-01 lên phiên bản mới thì mọi dự án chưa đặt riêng tự theo; giá trị Admin đã đặt riêng giữ nguyên.
- Kết quả đã tính (sản lượng, chi trả, kết luận đạt/trả lại) phải **lưu kèm giá trị tham số tại thời điểm tính**, để đổi QC-01 sau này không làm thay đổi số liệu cũ.
- Mã cơ quan được để trống khi tạo dự án; **bắt buộc khi sinh mã hồ sơ** ở bước chuẩn hóa/đóng gói.

## QC-07. Giấy xấu
- Cờ `giấy xấu` gắn ở **hộp**. Người chỉnh lý đánh dấu khi chỉnh lý, Admin duyệt.
- Hộp giấy xấu tính công việc loại 2 (Scan Ax2, Nhập liệu 2) với hệ số đơn giá **1,3** (*giả định*).

## QC-09. Chấm công và giờ công
- Loại: `NS` (tính năng suất, cần sản lượng), `CC` (chấm công theo giờ, cần thời gian), `NS.OT`, `CC.OT` (ngoài giờ).
- Tối đa 4 việc/người/ngày. Tổng thời gian một người trong ngày không quá 14 giờ.
- Hệ số ngoài giờ 1,2; Chủ nhật 1,4 (Leader làm Chủ nhật tính OT toàn bộ thời gian).
- Lỗi phải chặn: thiếu thời gian/loại/nội dung; không có người; việc có đơn vị tính mà sản lượng ≤ 0 hoặc không phải số; chấm sản lượng cho việc không có đơn vị tính; nội dung không có trong danh mục; thời gian ≤ 0; NS không có sản lượng; CC không có thời gian.
- CTV làm từ xa: không tính lương cơ bản, chỉ tính sản lượng.

## QC-10. Danh mục công việc và định mức (mặc định khi tạo dự án)

| Mã | Công việc | Đơn vị | Định mức / 8h | Nguồn |
|---|---|---|---|---|
| NL-1 / NL-2 | Nhập liệu tài liệu thường / xấu | văn bản | 250 / 150 | Giả định |
| CN-1 | Check nhập liệu | văn bản | 600 | Giả định |
| CH | Chuẩn hóa, đóng gói | hồ sơ | 200 | Giả định |
| BG | Bàn giao, nghiệm thu | lần | — (chấm công) | Mẫu |

Định mức là căn cứ tính **% năng suất** và **ngày dự kiến hoàn thành**, không chặn thao tác. Admin sửa được theo dự án.

Định mức các bước làm **ngoài phần mềm** (từ v0.4, 05/12/2026; giữ làm tham khảo cho lập kế hoạch, hệ thống không dùng):

| Mã | Công việc | Đơn vị | Định mức / 8h | Nguồn |
|---|---|---|---|---|
| CL | Chỉnh lý, lập mục lục | hồ sơ | 40 | Giả định |
| SC-A4-1 | Scan A4 giấy thường | trang | 3.500 | Mẫu |
| SC-A4-2 | Scan A4 giấy xấu | trang | 2.000 | Giả định |
| SC-A3-1 / SC-A3-2 | Scan A3 thường / xấu | trang | 1.500 / 900 | Giả định |
| CS-1 | Check scan | trang | 6.000 | Giả định |

## QC-12. Sắp xếp
Mọi danh sách file và thư mục (hiển thị, đánh STT văn bản, xuất Excel) dùng **sắp xếp tự nhiên**: `1, 2, …, 10`, không dùng `1, 10, 2`. So sánh không phân biệt hoa thường.

## QC-13. Danh mục mã

**Thời hạn bảo quản**
| Mã | Nhãn | Viết tắt | Nguồn |
|---|---|---|---|
| 01 | Vĩnh viễn | VV | Mẫu |
| 02 | Có thời hạn (lâu dài) | LD | Giả định: cần đối chiếu danh mục chính thức |

**Chế độ sử dụng:** `01` Công khai (mặc định), `02` Sử dụng có điều kiện, `03` Mật. *(giả định)*
**Ngôn ngữ:** `01` Tiếng Việt (mặc định). *(Mẫu)*
**Mức độ tin cậy:** `02` cho tài liệu số hóa (mặc định). *(Mẫu)*

## QC-14. Danh mục tên loại văn bản (viết tắt)
Lấy theo sheet 2 của biểu mẫu khách `UBND.xlsx` (33 loại; file có dữ liệu thật nên từ 06/12/2026 đã gỡ khỏi Git, bản cục bộ để ở `samples_local/`; danh mục khối Nhà nước sẽ đối chiếu lại theo NĐ 30/2020): Nghị quyết (NQ), Quyết định (QĐ), Thông tri (TT), Chỉ thị (CT), Quy chế (QC), Quy định (QyĐ), Thông cáo (TC), Thông báo (TB), Hướng dẫn (HD), Chương trình (Ctr), Kế hoạch (KH), Phương án (PA), Đề án (ĐA), Dự án (DA), Báo cáo (BC), Biên bản (BB), Tờ trình (TTr), Hợp đồng (HĐ), Công điện (CĐ), Bản ghi nhớ (BGN), Bản thỏa thuận (BTT), Giấy ủy quyền (GUQ), Giấy mời (GM), Giấy giới thiệu (GGT), Giấy nghỉ phép (GNP), Phiếu gửi (PG), Phiếu chuyển (PC), Phiếu báo (PB), Công văn (CV), Bản sao y (SY), Bản trích sao (TrS), Bản sao lục (SL), Tài liệu khác (TLK).
Bổ sung theo dữ liệu đã bàn giao: **Dự thảo**, **Tờ trình**, **Biên bản** là nhóm phổ biến. Danh mục là cấu hình theo dự án.

## QC-15. Làm sạch dữ liệu (công đoạn chuẩn hóa)
- Bỏ khoảng trắng đầu/cuối, gộp nhiều khoảng trắng thành một, chuẩn Unicode **NFC**.
- Trường IN HOA (tên loại, cơ quan ban hành) chuyển in hoa tự động.
- Số văn bản giữ nguyên chuỗi (không đổi `01` thành `1`).
- Đổi tên file theo QC-03/QC-04, ghi nhật ký cặp *đường dẫn cũ → mới* và trạng thái từng file; cho phép xuất nhật ký ra Excel.

## QC-16. Mục lục chỉnh lý (đầu vào import) — không còn dùng
Từ 08/12/2026 (MG1) hệ thống không nhập và không đọc mục lục chỉnh lý: mã hồ sơ, cây thư mục lấy theo thư mục PDF (QC-03, QC-04), thông tin hồ sơ lấy từ bìa đã nhập. Giao diện "Mục lục hồ sơ" và mục "Phông lưu trữ" của Cài đặt dự án đã gỡ; mã nhập mục lục, bảng `arrangement_*` và cột `project_policies.fonds_code`, `fonds_name`, `catalog_number` (migration 0028) còn giữ, không dùng. File mẫu `docs/standards/Mau_Muc_luc_chinh_ly.xlsx` giữ làm tham khảo.

Cấu trúc thư mục PDF tải lên: `<Năm>\<Hộp>\<Hồ sơ>\*.pdf`, ví dụ `1997\001\0001\*.pdf`; mỗi năm đánh số hộp lại từ 001, nên một hộp là cặp (Năm, Hộp số). Dự án tải theo `<Hộp>\<Hồ sơ>\*.pdf` thì nhập Năm của hồ sơ trong Cài đặt dự án (QC-03). Số hồ sơ đánh liên tục trong cả năm.

---

## Lịch sử thay đổi
| Phiên bản | Ngày | Nội dung |
|---|---|---|
| 0.1 | 04/10/2026 | Bản đầu, chốt tạm theo mẫu đã phân tích và giả định |
| 0.1.1 | 04/10/2026 | Chốt cách áp mặc định, giới hạn nhập, hạn xử lý theo ngày lịch, mã cơ quan bắt buộc ở bước đóng gói |
| 0.2 | 02/12/2026 | Bỏ check nhập liệu vòng 2: bỏ tỷ lệ lấy mẫu 30% (QC-08) và định mức CN-2 (QC-10); check nhập liệu còn một vòng |
| 0.2.1 | 02/12/2026 | Bỏ định mức CS-2 (check scan vòng 2) ở QC-10; check scan còn một vòng (CS-1) |
| 0.3 | 03/12/2026 | Mỗi năm đánh số hộp lại từ 001: QC-16 thêm cột Năm, khóa so khớp (Năm, Hộp số, Hồ sơ số), cấu trúc `<Năm>\<Hộp>\<Hồ sơ>`; QC-03/QC-04 lấy {Năm} là năm của hộp (trước đây năm bắt đầu hồ sơ) |
| 0.3.1 | 03/12/2026 | Hệ số đơn giá QC-07 (giấy xấu) và QC-09 (ngoài giờ, Chủ nhật) không còn cấu hình theo dự án: chi trả tính ngoài phần mềm (đã gỡ phần Chi trả sản lượng). Giá trị hệ số giữ làm tham khảo |
| 0.4 | 05/12/2026 | Thu hẹp phạm vi (04/12/2026): Chỉnh lý, Scan, Check scan làm ngoài phần mềm. QC-10 tách định mức CL, SC-A4/A3, CS-1 sang bảng tham khảo (hệ thống không dùng); QC-06 chỉ còn tham khảo; QC-16 gọi thư mục PDF thay cho thư mục scan |
| 0.4.1 | 05/12/2026 | Người dùng xác nhận số hồ sơ đánh liên tục trong năm: QC-03 ghi rõ; QC-16 chặn mục lục trùng (Năm, Hồ sơ số) giữa các hộp ngay lúc Xem trước (trước đây chỉ phát hiện khi đóng gói, hồ sơ trùng mã bị loại khỏi gói). Mẫu mục lục lên phiên bản 0.3 |
| 0.4.2 | 05/12/2026 | Bỏ hồ sơ xuất khối Đảng (`DANG-HD40`), chỉ giữ khối Nhà nước (`NN-SIP`). QC-01 không còn cấu hình theo dự án: bỏ mục "Chuẩn xuất dữ liệu" khỏi Cài đặt dự án, migration 0022 xóa cột `project_policies.export_profile` |
| (tài liệu) | 09/12/2026 | Cập nhật tài liệu cho khớp mã sau MG1, SN8, XC3; không đổi giá trị `QC_VERSION` trong mã (vẫn v0.4.2). QC-03: số hồ sơ đọc từ tên thư mục, ký hiệu ở Cài đặt dự án, năm từ thư mục Năm hoặc Năm của hồ sơ; QC-04 bỏ cấp THBQ và Mã phông; bộ trường hồ sơ lấy từ bìa; QC-08 ngưỡng lỗi và hạn giữ tính theo bộ hồ sơ; file bìa nhận theo tên chứa BIA không phân biệt hoa thường và dấu; QC-16 không còn dùng |
