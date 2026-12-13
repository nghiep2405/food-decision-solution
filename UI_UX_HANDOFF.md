
# FOOD DECISION SYSTEM
## FINAL UI/UX POLISH & QUALITY ASSURANCE

- Nhóm: 6
- Thành viên thực hiện: Lê Vĩnh Trọng
- MSSV: 25127247
- Ngày: 13/12/2026
- Branch: feature/final-ui-ux-polish
- Base commit: e72a13e

## 1. Mục tiêu

Hoàn thiện giao diện và trải nghiệm người dùng,
cải thiện khả năng sử dụng trên nhiều kích thước
màn hình và sửa các lỗi giao diện đã phát hiện.

Bảo toàn nhận diện thương hiệu, API, Backend,
thuật toán và kết quả thực nghiệm hiện có.

## 2. Các hạng mục nâng cấp

1. Chuẩn hóa CSS nền tảng.
2. Tối ưu trang chủ.
3. Cải thiện tìm kiếm và bộ lọc.
4. Tối ưu bản đồ và chỉ đường.
5. Cải thiện kết quả tìm kiếm.
6. Tối ưu chi tiết quán và thực đơn.
7. Nâng cấp lập kế hoạch ngân sách.
8. Bổ sung lời nhắc kiểm tra số phần ăn (UX-13).
9. Cải thiện Recommendation.
10. Tối ưu xếp hạng và so sánh.
11. Cải thiện Review Reliability.
12. Nâng cấp Feedback Refinement.
13. Hoàn thiện giao diện Admin OCR.

## 3. Các lỗi đã xử lý

### QA-01: Lựa chọn kích cỡ món

Lưu kích cỡ độc lập với số lượng món.
Không tự động chuyển về kích cỡ mặc định
khi người dùng thêm món sau khi chọn kích cỡ.

### QA-02: Ngân sách không hợp lệ

Ẩn kết quả tính toán cũ khi dữ liệu nhập
không hợp lệ.

Chỉ hiển thị lại kết quả khi số người
và ngân sách đều hợp lệ.

### QA-03: Minh bạch dữ liệu đánh giá

Bổ sung chú thích về dữ liệu đánh giá mô phỏng
trên các giao diện phân tích, xếp hạng,
kết quả tìm kiếm và popup bản đồ.

Không sử dụng tín hiệu phân tích để quy kết
hành vi gian lận của nhà hàng.

### QA-04: Thanh lựa chọn quán

Di chuyển thanh lựa chọn trong trang tìm kiếm
để hạn chế che khuất bản đồ và nội dung.

### QA-09: Kiểm thử hồi quy WP4

Bổ sung bốn bài kiểm thử:

- Lưu lựa chọn kích cỡ món.
- Không giữ kết quả ngân sách cũ khi nhập sai.
- Kiểm tra đồng thời số người và ngân sách.
- Bảo toàn trạng thái chưa chắc chắn khi thiếu giá.

## 4. Kết quả kiểm thử

| Hạng mục | Trước | Sau |
|---|---:|---:|
| Frontend Test | 42/42 | 46/46 |
| Backend Test | 176/176 | 176/176 |
| Production Build | PASS | PASS |

Tổng số bài kiểm thử: 222.
Không ghi nhận bài kiểm thử thất bại.

Production Build cuối:
- Vite 7.3.7
- 68 modules transformed
- Build thành công trong 6.21 giây

## 5. Bảo toàn mã nguồn

- Không sửa Backend trong giai đoạn UI/UX.
- Không sửa các file thuật toán hoặc API.
- Không thay đổi bảng màu thương hiệu.
- Có điều chỉnh hai biến hiệu ứng đổ bóng.
- Giữ nguyên lịch sử và kết quả thực nghiệm OSRM.
- Bổ sung file frontend/tests/budget-view.test.js.

## 6. Hạn chế và hướng phát triển

- MapLibre còn cảnh báo chunk lớn hơn 500 kB.
- Backend còn 10 cảnh báo thư viện đã biết.
- Chưa kiểm thử OCR thực tế đầy đủ.
- Chưa kiểm thử trên tất cả thiết bị vật lý.
- Responsive được kiểm tra qua Chrome DevTools
  và đánh giá thủ công.
- Dữ liệu đánh giá mô phỏng không đại diện
  cho trải nghiệm thực tế tại nhà hàng.
- Chưa xác minh nguồn của từng bản ghi đánh giá.
- Unit test chưa bao phủ toàn bộ tương tác DOM
  và các luồng sử dụng trên trình duyệt.

## 7. Hướng dẫn kiểm thử lại

Frontend:

    cd frontend
    npm test
    npm run build

Backend (Windows):

    cd backend
    .venv\Scripts\python.exe -m pytest -q

## 8. Kết luận

Phiên bản nâng cấp cải thiện bố cục,
khả năng đọc, tính minh bạch của dữ liệu
và trải nghiệm tương tác.

Các bộ kiểm thử tự động hiện có đều thành công.

Phiên bản được bàn giao trên nhánh riêng
để các thành viên nhóm rà soát trước khi merge.
