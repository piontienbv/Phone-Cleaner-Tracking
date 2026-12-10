# Phone Cleaner — Tracking QA Workbench (`Ver 1.0.4`)

Công cụ Web Local dành cho **QA / Tester** kiểm thử bộ sự kiện Analytics và User Properties của ứng dụng **Phone Cleaner** theo tài liệu `Tracking_Phone Cleaner.xlsx` (Sheet `Ver 1.0.4` + **3 sự kiện MO bổ sung**: `scan_result_param`, `clean_success_param`, `compress_success_param`, đã đồng bộ đầy đủ **17 tính năng** trong `File Explorer` / `Junk Clean` / `App Manager`).

- **Không cần cài đặt thư viện ngoài (`Zero-dependency`):** Chỉ dùng Python 3 có sẵn trên máy, không cần `npm install` hay `pip install`.
- **Tự động cập nhật mỗi lần mở:** Chạy `./run.sh` sẽ tự động `git pull --ff-only` lấy quy tắc/kịch bản mới nhất từ GitHub rồi mới mở giao diện Web trên trình duyệt.

---

## 1. Dành cho Developer — Đẩy công cụ lên GitHub lần đầu

Thư mục này đã là một Git repository độc lập (tách rời hoàn toàn khỏi repo code Android `PhoneCleaner`). Bạn chỉ cần tạo 1 repo trống trên GitHub rồi chạy:

```bash
cd /home/tienbv/StudioProjects/phone-cleaner-tracking-qa
git remote add origin <GITHUB_REPO_URL_CUA_BAN>
git push -u origin main
```

Mỗi khi cập nhật thêm kịch bản hoặc chỉnh sửa đặc tả, bạn chỉ cần `git commit` & `git push` — máy của Tester sẽ **tự động cập nhật** ở lần chạy `./run.sh` tiếp theo.

---

## 2. Dành cho Tester — Cách kéo về và khởi chạy hàng ngày

### Bước 1: Tải về lần đầu tiên
Mở Terminal (macOS / Linux) hoặc **Git Bash** (Windows) và chạy:

```bash
git clone <GITHUB_REPO_URL_CUA_BAN>
cd phone-cleaner-tracking-qa
```

### Bước 2: Khởi chạy mỗi khi test (Tự động cập nhật code mới nhất)
```bash
./run.sh
```
*(Hoặc `bash run.sh` trên Windows Git Bash).*

Script sẽ:
1. Tự động kiểm tra và kéo mã nguồn mới nhất từ GitHub (`git pull --ff-only`; vẫn chạy bình thường nếu máy đang mất mạng).
2. Tự khởi động Web Server tại `http://127.0.0.1:8765` (tự chuyển sang cổng trống kế tiếp nếu cổng `8765` đang bận) và mở trình duyệt.

---

## 3. Các tính năng chính trên giao diện QA Workbench

1. **Chọn Trực Diện 17 Tính Năng (Simulator) & 12 Kịch Bản Chuẩn:**
   - Chọn bất kỳ tính năng nào trong **17 `feature_name`** (có gắn nhãn `[MỚI + DUAL]` cho `image_category`, `file_category`, `video_category`, `duplicate_audio`, `audio_manager` và `[DUAL]` cho `screenshot`) + loại hành động (`Quét có dữ liệu`, `Quét 0 mục`, `Delete`, `Move to Trash`, `Compress`, `Uninstall`).
   - Hiển thị ngay **các bước thao tác trên điện thoại**, **chuỗi Log mong đợi**, và **tự động tick `PASS` / `FAIL`** ngay khi điện thoại bắn sự kiện sau khi bấm **`Đánh dấu mốc & Test`**.
2. **2 Cách Thu Logcat Linh Hoạt:**
   - **Cách 1 — Bắt ADB Trực Tiếp (Khuyến nghị):** Cắm điện thoại bật *USB Debugging* -> bấm **`Bắt ADB Trực Tiếp`**. Tool chỉ đọc tag `TESTERCHECKTRACKING` theo thời gian thực (an toàn tuyệt đối, không can thiệp dữ liệu trên máy).
   - **Cách 2 — Dán Logcat từ Android Studio:** Lọc `TESTERCHECKTRACKING` trong Android Studio, copy các dòng log và bấm **`Dán Logcat`**.
   - Có sẵn nút **`Log Mẫu Demo`** để xem thử toàn bộ tính năng chấm điểm chỉ trong 1 cú click.
3. **Tự Động Chấm Đặc Tả & Cảnh Báo Bắn Trùng (`DUPLICATE`):**
   - Kiểm tra thiếu/thừa tham số, sai kiểu `Int` / `Double`, sai enum, sai ràng buộc chéo (ví dụ `file_category` nén ZIP bắt buộc `compress_quality = none`, hoặc `video_max_quality` bắt buộc `remaining_quota = 0`).
   - Tự phát hiện lỗi **bắn trùng sự kiện trong cửa sổ ngắn (`<= 3s`)** hoặc **`setUserProperty` bắn lặp cùng một giá trị liên tiếp**.
4. **Bảng 7 User Properties & Máy Tính Nhẩm Bucket (`1 GB = 1024 MB`):**
   - Nhập `Tổng bộ nhớ (GB)`, `Bộ nhớ trống (GB)` và `Dung lượng vừa dọn (MB)` để biết chính xác giá trị `storage_free_bucket`, `storage_used_pct`, `space_saved_mb` và `total_cleaned_mb_bucket` app phải trả ra (bao gồm quy tắc `Move to Trash` không cộng dồn vào bucket).
5. **Ma Trận Độ Phủ & Xuất Báo Cáo QA (`.MD` / `.CSV`):**
   - Bảng tổng hợp trực quan tiến độ test đủ 17 tính năng Funnel, 7 nhóm Category Cleaner và 5 luồng Quota; tải báo cáo `.md` hoặc `.csv` trong 1 click để đính kèm ticket.

---

## 4. Chạy bộ Unit Test tự động của Tool

```bash
python3 -m unittest discover -s tests -v
bash run.sh --check
```
