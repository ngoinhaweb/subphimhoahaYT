# Không gian Xóa sub

Mở **Xóa sub** trên thanh menu, cạnh **Sản phẩm**. Công cụ mở thành trang trong cửa sổ HaizFlow. Các tab gồm **Xóa sub Hoa Hạ**, **Xóa logo**, **Xóa watermark** và **Trích xuất MP3**. Khi chuyển trang rồi quay lại, phiên làm việc đang mở vẫn được giữ trong ứng dụng.

## Xóa trên video

1. Chọn video hoặc thả MP4 vào vùng nhận tệp.
2. Với phụ đề Hoa Hạ, bộ nhận diện chữ cục bộ đánh dấu vùng trên khung xem trước và tìm vùng theo từng khung khi xuất. Với logo và watermark, ứng dụng tìm các vùng nghi là lớp phủ và thêm vào danh sách.
3. Kiểm tra từng vùng trên ảnh xem trước. Kéo trên ảnh để vẽ vùng mới, kéo vùng hoặc góc dưới phải để điều chỉnh. Có thể thêm, xóa, đặt thời gian và bật theo dõi chuyển động cho từng vùng. Dải thời gian hiển thị khoảng áp dụng của các vùng. Mẫu vùng có thể lưu và mở lại bằng JSON.
4. Chọn **So sánh kết quả** để xem một khung hình qua LaMa. Kéo vạch giữa ảnh để thay đổi tỷ lệ ảnh trước và sau.
5. Chọn đường dẫn đầu ra và **Bắt đầu xóa**. Có thể tạm dừng hoặc hủy. Video nguồn được giữ nguyên.

Với watermark, tùy chọn bảo vệ phụ đề loại vùng phụ đề được nhận diện khỏi mặt nạ xóa. Nhận diện có thể bỏ sót hoặc nhầm cảnh tĩnh thành lớp phủ. Hãy xem lại các vùng trước khi xuất. Theo dõi dựa trên đối sánh mẫu trong phạm vi gần và bỏ qua khung hình có độ tin cậy thấp. Khi cảnh thay đổi lớn hoặc logo biến dạng, hãy chia khoảng thời gian và đặt thêm vùng.

LaMa và bộ nhận diện chữ chạy bằng ONNX trên CPU. Cài hoặc chọn lại kho tài nguyên hiện có trong **Cài đặt → Gói tài nguyên**. Xử lý từng khung hình có thể mất nhiều thời gian và đôi khi gây nhấp nháy nền. Đầu ra MP4 dùng tốc độ khung hình trung bình của nguồn và giữ các luồng âm thanh bằng mã hóa AAC.

## Trích MP3

Thả một hoặc nhiều MP4 vào tab **Trích xuất MP3** hoặc chọn video. FFmpeg lưu MP3 cạnh từng tệp nguồn. Nếu trùng tên, ứng dụng thêm hậu tố số để giữ tệp cũ. Nút **Mở thư mục kết quả** mở thư mục của kết quả cuối cùng.

## Nguồn tham khảo

Giao diện chọn vùng, so sánh và mẫu vùng tham khảo [CleanFrame](https://github.com/xuliang2024/video-watermark-remover). Dịch vụ xử lý LAS trong dự án tham khảo sử dụng thông tin xác thực đám mây; quy trình trên dùng các mô hình cục bộ của HaizFlow.
