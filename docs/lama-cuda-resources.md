# Gói LaMa CUDA

Trong HaizFlow, mở **Cài đặt → Gói tài nguyên → LaMa CUDA · Xóa sub bằng GPU NVIDIA** để cài bộ xử lý. Cài thêm **LaMa · Xóa sub, logo, watermark video** và các gói phụ thuộc được hiển thị. Gói CUDA và model LaMa được tải riêng, không nằm trong EXE portable.

Gói CUDA tải các wheel Windows x64 đã ghim phiên bản và SHA-256 từ PyPI. Bộ cài chỉ giữ thư viện cần dùng sau khi giải nén. Driver NVIDIA tương thích CUDA 12 phải được cài trên Windows. Máy không có GPU tương thích có thể dùng các chế độ khác theo khả năng của ứng dụng.

Nguồn thư viện gồm [ONNX Runtime GPU](https://pypi.org/project/onnxruntime-gpu/1.23.2/), [CUDA Runtime](https://pypi.org/project/nvidia-cuda-runtime-cu12/12.8.90/), [cuBLAS](https://pypi.org/project/nvidia-cublas-cu12/12.8.4.1/), [cuFFT](https://pypi.org/project/nvidia-cufft-cu12/11.3.3.83/) và [cuDNN](https://pypi.org/project/nvidia-cudnn-cu12/9.10.2.21/). Xem [yêu cầu CUDA của ONNX Runtime](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html).

Nếu LaMa báo thiếu tệp hoặc sai kích thước, mở Gói tài nguyên và cài hoặc sửa model LaMa. HaizFlow kiểm tra kích thước và SHA-256 trước khi sử dụng. Khi chuyển thư mục tài nguyên, chọn **Dùng gói tài nguyên đã cài** để liên kết lại.

Bộ xử lý HY-MT2 được liên kết với cùng thư mục tài nguyên của Core khi khởi chạy. Điều này cho phép dùng lại model dịch đã cài với các bộ xử lý cũ.

## Dựng bản portable

Trên Windows x64 với môi trường Python 3.13 và các phụ thuộc Core đã cài, chuẩn bị FFmpeg, FFprobe và hai model nhận diện người nói theo hướng dẫn dựng ứng dụng hiện có. Đặt `HAIZFLOW_PORTABLE_FFMPEG_DIR` và `HAIZFLOW_PORTABLE_SPEAKER_DIR` tới các thư mục tương ứng nếu chúng nằm ngoài vị trí mặc định. Chạy `python -m PyInstaller --noconfirm scripts/HaizFlowCore-resource-links.spec` từ thư mục gốc. Giữ nguyên toàn bộ thư mục `dist/HaizFlowCore` khi sao chép.
