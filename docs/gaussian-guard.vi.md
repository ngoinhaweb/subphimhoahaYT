# Bằng Gaussian Blur

Chế độ trong Xóa sub Hoa Hạ kiểm tra ứng viên ở 20% dưới cùng của khung hình.
Mỗi dải cần có nét chữ sáng với viền tối và được xác nhận ở khung liền kề
trong cùng cảnh. Khi không đủ bằng chứng, khung hình được giữ nguyên.
Vùng chọn thủ công giới hạn vị trí tìm kiếm, không buộc phần mềm che vùng trống.
Các chế độ Làm mờ và Bằng LaMa giữ nguyên cách xử lý.

Chữ trên giấy, biển hoặc vật thể có thể giống phụ đề. Bộ lọc ưu tiên giữ
nguyên cảnh khi không chắc chắn. Vẫn có thể bỏ sót phụ đề hoặc nhận nhầm
chữ trong cảnh. Hãy xem trước ở các cảnh có chữ trước khi xuất toàn bộ.

Video xuất dùng H.264 lossless trên các mặt phẳng YUV gốc, giữ độ sâu
8 hoặc 10 bit và kiểu lấy mẫu 4:2:0, 4:2:2 hoặc 4:4:4 được hỗ trợ.
Âm thanh được sao chép, không mã hóa lại. Vùng che có thể làm thay đổi
mẫu màu chung với điểm ảnh sát mép do lấy mẫu chroma. Tệp kết quả có
thể lớn hơn đáng kể và một số bộ giải mã phần cứng không hỗ trợ H.264 lossless.

Chế độ từ chối xuất khi gặp VFR, HDR PQ/HLG, video xen kẽ, phép xoay
hiển thị hoặc định dạng màu chưa hỗ trợ. Video gốc được giữ nguyên.
Tiến trình kiểm tra dấu thời gian có thể mất thời gian với video dài.
Tài nguyên OCR cần được cài qua Gói tài nguyên như trước.
