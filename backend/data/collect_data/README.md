# Thu thập dữ liệu quán ăn Quận 1 và Quận 5

Thư mục này thực hiện Giai đoạn 1–8 của `plan_data.md`. Dataset hoàn chỉnh được
đóng gói riêng tại `backend/data/datasets/q1-q5-2026`; fixture development mặc
định trong `backend/data/raw` và `backend/data/processed` không bị ghi đè.

## Nguồn và phạm vi

- Nominatim chỉ được gọi hai lần để lấy polygon lịch sử của Quận 1 và Quận 5.
- POI không được lấy từ Nominatim.
- POI được tải từ OpenStreetMap Map API, lọc cục bộ theo polygon và các tag
  `amenity=restaurant|fast_food`.
- Raw response được cache dưới dạng `.osm.gz` để không tải lại.
- Attribution bắt buộc: `© OpenStreetMap contributors` — dữ liệu ODbL.

Public Overpass không được dùng trong lần thu thập này vì các instance thử nghiệm
đang lỗi hoặc từ chối truy cập. Query Overpass chuẩn vẫn được lưu tại
`queries/q1_q5_restaurants.overpass` để dùng lại khi dịch vụ hoạt động.

## Chạy lại

Từ thư mục `backend`:

```powershell
.\.venv\Scripts\python.exe data\collect_data\collect_osm_candidates.py
.\.venv\Scripts\python.exe data\collect_data\select_shortlist.py
.\.venv\Scripts\python.exe data\collect_data\normalize_restaurants.py
.\.venv\Scripts\python.exe data\collect_data\validate_menu_assets.py
.\.venv\Scripts\python.exe data\collect_data\run_visual_ocr.py
.\.venv\Scripts\python.exe data\collect_data\apply_menu_verification.py
.\.venv\Scripts\python.exe data\collect_data\generate_review_fixtures.py
.\.venv\Scripts\python.exe data\collect_data\validate_review_fixtures.py
.\.venv\Scripts\python.exe data\collect_data\smoke_test_review_service.py
.\.venv\Scripts\python.exe data\collect_data\package_runtime_dataset.py
.\.venv\Scripts\python.exe -m app.data.seed_db --fixture-root data\datasets\q1-q5-2026 --reset
.\.venv\Scripts\python.exe data\collect_data\validate_seeded_dataset.py
.\.venv\Scripts\python.exe data\collect_data\smoke_test_final_dataset_api.py
.\.venv\Scripts\python.exe -m pytest --basetemp ".tmp\pytest-final-data"
```

Batch OCR không ghi đè ảnh gốc, không lưu API key vào output và tự bỏ qua kết
quả đã thành công khi checksum, model và prompt còn phù hợp. Xem
`stage_5_ocr_report.md` và `processed/menus/normalized_menus.json`.

Review ở Giai đoạn 6 là `synthetic_evaluation_fixture`, chỉ dùng để test/demo
Review Reliability. Xem `stage_6_review_data_report.md`; không trình bày các bản
ghi này như đánh giá khách hàng thật.

Không dùng `--refresh` nếu không cần cập nhật dữ liệu, vì raw response hiện tại đã
được cache.

Để tải lại toàn bộ nguồn:

```powershell
.\.venv\Scripts\python.exe data\collect_data\collect_osm_candidates.py --refresh
```

## Output để review

```text
raw/boundaries/                       # raw Nominatim boundary responses
raw/osm_map_tiles/                    # raw OSM Map API responses, gzip
q1_q5_osm_candidates_raw.json         # ứng viên giữ tags nguồn
q1_q5_osm_candidates.csv              # danh sách dễ kiểm tra
shortlist_20.json                      # 10 quán/quận được đề xuất
restaurant_collection_manifest.csv    # manifest cho bước kiểm tra thủ công
stage_1_2_report.md                    # thống kê và bảng review
processed/restaurants.json             # output Giai đoạn 3, chưa promote vào runtime
processed/source_evidence.json         # nguồn bổ sung ngoài source_url chính
processed/stage_3_normalization_report.md
menu_asset_manifest.csv                # một asset menu dự kiến cho mỗi quán
raw/menu-assets/district-1/            # ảnh menu Quận 1 do nhóm cung cấp
raw/menu-assets/district-5/            # ảnh menu Quận 5 do nhóm cung cấp
processed/menu_asset_validation.json   # kết quả kiểm tra ảnh/checksum
stage_4_menu_collection_report.md      # nguồn đã tìm và phần cần hỗ trợ
processed/stage_7_database_validation.json # kiểm tra SQLite
processed/stage_7_api_smoke.json       # evidence route/service offline
stage_7_8_report.md                    # kết luận seed, test và bàn giao
```

## Quy tắc menu asset

- Mỗi quán chỉ thu thập một trang menu cho đợt dữ liệu đầu tiên.
- Chỉ dùng JPEG, PNG hoặc WebP, tối đa 10 MB.
- Không tải lại ảnh từ nền tảng bên thứ ba khi chưa có quyền sử dụng.
- `permission_status=cleared` và `manual_check=approved` là bắt buộc trước khi đưa
  ảnh vào OCR chính thức.
- Chạy validator với `--strict` để kiểm tra Definition of Done của Giai đoạn 4.

## Ý nghĩa trạng thái

Shortlist chỉ là đề xuất dựa trên dữ liệu OSM. Tất cả bản ghi được đặt:

```text
data_status=unverified
review_status=needs_user_review
```

Một URL website/Facebook trong OSM là đầu mối kiểm tra, chưa đủ để tự động nâng
thành `verified`. Người review cần xác nhận quán còn hoạt động, đúng chi nhánh và
có menu phù hợp trước khi chuyển sang Giai đoạn 3.

