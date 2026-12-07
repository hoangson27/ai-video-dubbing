# Phase 3A — ADR chọn encoder và fallback

**Phạm vi** — Đề xuất tích hợp pha sau. Ưu tiên đường copy khi hợp lệ, dùng H.264 cho lượt render và giữ nguyên filter/validation production. [Audit](PHASE_3A_REPORT.md) · [Benchmark](PHASE_3A_BENCHMARK_RESULTS.md)

| Quyết định | Điều kiện |
|---|---|
| Stream copy | Audio thay đổi hoặc chỉ xuất subtitle sidecar, không có filter hình/timeline và container nhận codec nguồn. Giữ packet payload, resolution, metadata xoay và cadence nguồn. |
| libx264 | Đường baseline cho render, môi trường chưa xác nhận NVENC, và khi cần mức chất lượng/cỡ đã đo của CPU. |
| NVENC | Chỉ ở đường buộc render, khi binary + driver + GPU encode thật và profile đạt chất lượng, size, sync và headroom của workload. Người dùng cần có đường chọn CPU. |

NVENC encode và NVDEC decode là các phần riêng. Thay encoder không chuyển libass, filter timeline, decode hay audio graph lên GPU. Bản thử dùng cùng CPU graph, còn upload frame vào encoder nằm trong thời gian FFmpeg B. [NVIDIA FFmpeg guidance](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html)

Ứng viên chính đã đo là `h264_nvenc -preset p3 -tune hq -rc vbr -cq 28 -b:v 0 -profile:v high`, giữ pix_fmt và timing flags của renderer. D0 1080×1920 đạt quality gate với size +2,01%. D0 vẫn giữ stream metadata và toàn bộ PTS A/B. Với fixture VFR xoay 90°, CQ26 đạt cổng với size +8,08% và giảm median khoảng 33,4%. Đây là candidate cho nhóm VFR đã đo, cần xác nhận trên nguồn khác trước khi tự chọn profile theo rotation. [Calibration và D0](PHASE_3A_BENCHMARK_RESULTS.md)

## Fallback đề xuất

1. Xác định copy hay render từ graph và container. Nếu render, xác minh codec capability thực tế bằng probe rất ngắn và gắn kết quả với FFmpeg binary/driver trong phạm vi phù hợp.
2. Tạo output tạm riêng cho mỗi lần thử. Chạy encoder NVENC đã được lựa chọn cho format và kích thước. Thu lỗi FFmpeg có cấu trúc với build/driver/encoder options và một mã phân loại.
3. Tối đa một lần sang libx264 với cùng container, filter, audio, captions và timeline, khi có bằng chứng lỗi khởi tạo hoặc chạy encoder NVENC. Xóa hoặc cách ly partial trước lần thử mới.
4. Cancel dừng ngay child hiện tại. Lỗi decode/input, filtergraph, disk full, permission hoặc validation phải báo đúng lỗi. Container fallback chỉ dành cho bằng chứng container không tương thích. Giữ budget để hai dạng fallback không nhân số lần export.
5. Chỉ ghi output history sau validate và publish. Giữ ranh giới pending output, checkpoint, cleanup và ownership của child. Export hoàn thành qua một receipt duy nhất.

[Process và validation](../../engine/dubbing/presentation_media.py#L16) · [Container và output](../../engine/dubbing/stages.py#L743)

Khi tích hợp, cần giữ dòng lỗi gốc ở điểm mở encoder và phân loại trước khi rút gọn stderr cho UI. Một đuôi log báo lỗi gửi frame qua filtergraph hoặc exit code riêng lẻ có thể xuất hiện sau nhiều nguyên nhân. Chỉ retry khi chứng cứ chỉ đúng encoder hoặc container. [Cách lấy stderr hiện tại](../../engine/dubbing/presentation_media.py#L47)

| Bằng chứng lỗi | Hành động đề xuất |
|---|---|
| NVENC không có thiết bị/API, driver không hỗ trợ, GPU resource chưa mở được | Lỗi ứng viên đủ điều kiện fallback CPU một lần. |
| Option preset/RC ngoài khả năng đã probe | Loại cấu hình. Chỉ retry CPU khi lỗi xác định thuộc encoder và output chưa công bố. |
| Filtergraph / dữ liệu input hỏng | Báo lỗi nguyên nhân để sửa nguồn hoặc graph. |
| Disk full / permission | Dọn phần tạm theo contract và trả lỗi I/O. |
| Cancel | Kill/reap child do request sở hữu, dừng cả retry. |
| Validation không đạt | Giữ chẩn đoán về timeline, metadata và artifact. Phân tích riêng trước khi tự chọn retry. |

## Vòng đời tài nguyên

Đo headroom tại ranh giới sau ASR/TTS cleanup, đối chiếu GPU nền và trạng thái daemon Ollama theo lease. Shared daemon giữ TTL và quyền sở hữu hiện tại. Thử nghiệm phase tích hợp cần bao phủ GPU có model còn resident, thay đổi driver/binary, thiết bị khác và model phân giải cao khi được phê duyệt. [Handoff trước mux](../../engine/dubbing/pipeline.py#L168) · [Benchmark tài nguyên](PHASE_3A_BENCHMARK_RESULTS.md)
