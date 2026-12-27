# LaMa CUDA cho Xóa sub Hoa Hạ

Trong Cài đặt → Gói tài nguyên, cài **LaMa CUDA · Xóa sub bằng GPU NVIDIA**
và model **LaMa · Xóa sub, logo, watermark video**. Model phụ đề OCR được
cài cùng các tài nguyên hỗ trợ. Gói CUDA dùng lại model LaMa hiện có.
Giữ thư mục `offline-resources` cạnh `HaizFlowCore.exe` khi dùng bản Portable.
Sau khi cài, tài nguyên được dùng lại giữa các lần mở ứng dụng.

Chế độ Bằng LaMa của Xóa sub Hoa Hạ yêu cầu CUDA. Nếu không khởi tạo được
GPU, ứng dụng báo lỗi và dừng tác vụ. Xóa logo, watermark và Làm mờ giữ
luồng xử lý riêng. Số bộ xử lý CUDA đồng thời được chọn theo VRAM trống,
tối đa ba. Các khung không nhận diện được phụ đề được chuyển tiếp mà không
chạy LaMa. Video vẫn cần được giải mã và mã hóa đầy đủ.

Tiến độ hiển thị số khung đã ghi, tổng số khung ước tính từ video, tốc độ
gần đây, thời gian còn lại và số khung có phụ đề hoặc được bỏ qua. Tổng số
khung được điều chỉnh khi giải mã hoàn tất. 100% xuất hiện sau khi FFmpeg
hoàn tất tệp đầu ra. Thời gian còn lại có thể thay đổi theo mật độ phụ đề.

## Dựng gói CUDA

Trên Windows x64, chuẩn bị môi trường build PyInstaller của dự án, một
thư mục chứa `onnxruntime-gpu==1.23.2` cho Python 3.13 và thư mục chứa
DLL CUDA 12, cuDNN 9 tương thích. Đặt `LAMA_ORT_ROOT` và
`LAMA_CUDA_DLLS` trỏ đến hai thư mục đó. Đặt `PYTHONPATH` bằng
`LAMA_ORT_ROOT` trong lúc chạy PyInstaller với `scripts/lama-cuda.spec`.
Sau đó chạy `scripts/package-lama-cuda.py` với thư mục LaMaCuda đã build,
thư mục `offline-resources` đích và đường dẫn manifest
`runtime/resource-pack-manifest.json`. Script tạo ZIP và cập nhật SHA-256
trong manifest. Build lại Core sau khi cập nhật manifest.

Kiểm tra quyền phân phối các DLL NVIDIA và thông báo giấy phép tương ứng
trước khi phát hành gói cho bên thứ ba.
