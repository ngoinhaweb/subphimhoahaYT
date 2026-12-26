# Xóa sub bằng LaMa

Mở **Sản phẩm → Xóa sub**. Trong **Cài đặt → Gói tài nguyên**, cài
**LaMa · Xóa sub, logo, watermark video**. Trình cài dùng lại các gói
đã có và xác minh SHA-256 của mô hình. Gói OCR phụ đề và bộ xử lý ONNX
được cài qua cơ chế phụ thuộc của ứng dụng.

Chọn video và một đường dẫn MP4 mới. Chế độ xóa sub tìm chữ trong nửa
dưới khung hình bằng OCR cục bộ. Chế độ watermark gợi ý chữ xuất hiện
lặp lại tại cùng vị trí bằng OCR. Chế độ logo gợi ý vùng có đường biên
ổn định qua nhiều cảnh. Hãy kiểm tra vùng gợi ý và chỉnh tọa độ trước
khi chạy. Logo hoặc watermark di chuyển cần vùng theo dõi thủ công ở
quy trình khác. Bộ gợi ý không phân biệt chắc chắn logo với cảnh vật.

LaMa chạy trên CPU bằng ONNX Runtime, xử lý từng khung hình, giữ âm
thanh nguồn khi xuất. Kết quả có thể thay đổi giữa các khung hình.
Video tốc độ khung hình biến đổi được chuẩn hóa theo tốc độ trung bình.
Ứng dụng giữ nguyên video nguồn và từ chối ghi đè tệp đầu ra.

Mô hình sử dụng [Carve/LaMa-ONNX](https://huggingface.co/Carve/LaMa-ONNX),
revision c3c0c9e468934d62e79c329e35d82dd09ff8c444. Xem
[LaMa](https://github.com/advimman/lama) và điều khoản trên trang mô hình
trước khi phân phối hoặc sử dụng. Mô hình được tải riêng, không nằm
trong gói EXE.

Các font Google được phân phối kèm giấy phép OFL trong thư mục fonts.
Verdana và Helvetica dùng font có sẵn trên máy nếu có và đủ ký tự.
Khi thiếu font hoặc ký tự, ứng dụng dùng Be Vietnam Pro. Helvetica
không được đóng gói vì giấy phép riêng.
