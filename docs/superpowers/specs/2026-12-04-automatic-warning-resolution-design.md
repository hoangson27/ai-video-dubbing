# Xử lý tự động cảnh báo

Ngày 04/12/2026. Người dùng yêu cầu đổi tên tùy chọn và tự xử lý tất cả nhóm warning, đã xác nhận: **Có, tự áp dụng và giữ lịch sử để hoàn tác**. Quyết định này thay yêu cầu trước đó phải duyệt lời rút gọn khi tùy chọn tự động đang bật. Khi tắt, các thao tác biên tập/duyệt hiện hành giữ nguyên.

## Luồng đã chọn

Đổi checkbox trước tạo giọng thành **Xử lý tự động cảnh báo**, mặc định bật ở dự án mới. Thêm `auto_resolve_warnings`; nếu chưa có field, dùng lựa chọn `fit_speech_to_cues` hiện có (manifest lịch sử bỏ trống cả hai vẫn tắt). Chế độ tự động bao gồm căn audio. Không chỉ đổi nhãn của tính năng căn thời gian.

Tự thử sửa từng loại có giới hạn, kiểm tra bằng validator hiện hành rồi báo số đã sửa/còn lại. Cách xóa tất cả warning vô điều kiện bị loại vì không sửa dữ liệu. Cách chỉ tạo đề xuất bị loại trong chế độ này vì người dùng đã chọn tự áp dụng. Không hứa model luôn sửa được mọi trường hợp; mọi mục không sửa/xác minh được có trạng thái và lý do cụ thể, không coi là thành công.

1. Lưu snapshot portable của trạng thái trước đợt sửa, giữ các tệp/take/export cũ; checkpoint trước và sau từng thay đổi. Cho hoàn tác bằng ID đợt sửa do job sở hữu.
2. Thu thập toàn bộ source/content/timing issues hiện hành, kể cả advisory; pending chưa dịch và WAV lỗi cũng được xử lý. Thông tin căn và lịch sử log không bị biến thành lỗi nội dung.
3. Với ASR chưa chắc chắn/biên khối/mốc chồng hoặc không có slot, nhận dạng lại cửa sổ nguồn bằng model đã cài, lấy confidence/word timing. Chỉ đổi chữ/mốc khi có bằng chứng hợp lệ và mapping ổn định; trường hợp mơ hồ được ghi không sửa được. Giữ ID và lưu toàn bộ trước sửa. Không cắt audio hoặc đoán mốc theo tỷ lệ số từ.
4. Dịch lại các đoạn có vấn đề nội dung bằng adapter hiện có, dùng thuật ngữ/ngữ cảnh đã xác nhận. Có thể thay bản sửa tay trong chế độ được ủy quyền, sau snapshot. Không đánh dấu một số/ý nghĩa đúng chỉ vì model trả lại một chuỗi.
5. Xử lý lời đã duyệt hết hạn bằng đánh giá lại theo ngữ cảnh hiện tại. Cấu hình cách đọc không suy ra được, model/normalizer thiếu hoặc số liệu còn khác phải ghi lý do còn lại. Bản thu không hợp lệ/không khớp chuyển sang TTS, giữ bản thu cũ trong lịch sử.
6. Tạo/tạo lại giọng phần liên quan. Căn bằng planner hiện có (gap .75s, max1.3x, nhóm ≤6 cue/12s). Với overflow còn lại, tự đề xuất và áp dụng lời rút gọn vượt kiểm tra số/đơn vị/tên/phủ định/normalizer; giới hạn tối đa 2 ứng viên mỗi cue mỗi đợt, đo lại sau tạo giọng. Không tái thử vô hạn hoặc dùng WAV bị cắt.
7. Revalidate đầy đủ. Lỗi chắc chắn vẫn chặn xuất, advisory còn lại hiển thị đúng. Đợt sửa lưu các mục đã sửa/không sửa được và nguyên nhân. Mở/list không chạy sửa/model/ghi dữ liệu.

## Giao diện và API

`resolve_warnings` nhận `job_id`, trả Job cập nhật, có pause/cancel. `restore_warning_resolution` nhận `job_id`, `resolution_id`; chỉ đọc snapshot thuộc lịch sử job. Không nhận đường dẫn tùy ý. Snapshot ID trong lịch sử có thể hoàn tác; hoàn tác không xóa tệp mới hoặc bản xuất cũ, không phục hồi cancel marker/timer đang chạy.

Job `warning_resolution`: `{version,id,state,phase,summary,items,snapshot_id,created,finished?}`. Summary `{total,fixed,remaining,attempted,blocked}` là số mục cảnh báo (khác số cue hiện có). Item `{segment_id?,code,status:pending|fixed|unresolved,reason,action?}`. `warning_resolution_history` giữ metadata các đợt, snapshot path do backend sở hữu và trạng thái khôi phục.

Checkbox lưu cả master flag và fit flag để tương thích. Khi có lời nguồn, bật có thể chủ động chạy `resolve_warnings`; chưa có lời chỉ lưu. Nút **Xử lý cảnh báo ngay**, kết quả compact và chi tiết có phân trang; nút **Hoàn tác đợt xử lý**. TTS/align trong luồng tự động gọi cùng orchestrator ở điểm phù hợp, không bị UI chặn bởi những lỗi mà chính luồng cần thử sửa. Export vẫn dùng gate thật.

## Bảo toàn và giới hạn

Không thêm dependency/cloud, không tải model ngầm. Giữ lịch sử raw response và snapshot. Pause/cancel lưu kết quả đã nhận trước khi dừng. Không sửa dữ liệu dự án người dùng trong thử nghiệm: dùng fixture và clone cho live smoke. Tất cả ngôn ngữ nguồn đi qua model đa ngôn ngữ hiện có, không fix cứng Anh/Pháp. Không sửa GPU/đĩa/quyền truy cập bằng cách che cảnh báo; fallback CPU hiện hữu là cách xử lý vận hành, lịch sử log được giữ.

## Nghiệm thu

Tất cả mã cảnh báo có handler hoặc lý do không thể tự sửa. Tests về snapshot/restore/portable paths, false/legacy defaults, input changes invalidating progress, pause/cancel/no repeated model loop, source mapping and confidence, manual take preservation, quantity/name guards, post-TTS overflow verification và mọi đường publish. Full Python/UI/build/native khi thay bridge. Live smoke trên clone và công bố giới hạn đúng nghĩa/nghe.
