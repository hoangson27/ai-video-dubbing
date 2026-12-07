# Phase 3A — Hồi quy export và A/V

Harness dùng chính renderer của engine. B thay option video encoder ở process boundary, giữ production validation và cách công bố output. Media và manifest dùng cho export là bản sao scratch. [Harness](../../scripts/benchmark-phase3a.py#L136) · [Renderer](../../engine/dubbing/presentation_media.py#L106)

| Hợp đồng | Phép kiểm |
|---|---|
| Stream copy | W0 so SHA-256 payload video packet của source và output. Không đưa NVENC vào nhánh này. [Packet digest](../../engine/dubbing/media.py#L342) |
| Hard subtitle | A/B giữ SHA-256 ASS và toàn filter graph. So frame tại ba vị trí với lossless reference sau burn. [Chất lượng](PHASE_3A_BENCHMARK_RESULTS.md) |
| Elastic | So toàn bộ PTS với map 48 kHz và so A/B. Phân biệt mốc frame hình, thời lượng audio và container. [Timeline](../../engine/dubbing/elastic_timing.py#L7) |
| A/V sync | W2 có marker hình và tone ở đầu, giữa và cuối. D0 đối chiếu decoded PCM SHA-256, PTS và timing map của CPU reference. [Kiểm timestamp, metadata và markers](../../scripts/benchmark-phase3a.py#L442) |
| VFR và rotation | Fixture coded landscape có rotation và frame interval thay đổi. Phép kiểm gồm kích thước display, frame count/cadence, SAR/DAR, pixel format và color metadata. [Fixture](../../scripts/benchmark-phase3a.py#L263) |
| Container | So MP4 trên workload chính, bổ sung MKV cho hard subtitles. Production keep test container fallback. [Publish](../../engine/dubbing/stages.py#L753) |
| Failure và cleanup | Fault harness chạy encoder thiếu, option sai, GPU index không hợp lệ, cancel giữa encode và output hỏng. [Fault harness](../../scripts/benchmark-phase3a.py#L605) |

## Bằng chứng trên D0

Cặp đầu có 10.534 frame, 128 ASS dialogue và ba slot grouped. Full decode bằng `-xerror` qua cả hình và audio. PTS video ở đầu/giữa/cuối là 0,000000 / 178,845956 / 355,936144 giây ở cả hai encoder. Sai lệch PTS A/B lớn nhất bằng 0. Sai lệch với map elastic khoảng 17 µs. Video dài 355,969478 s, audio dài 355,969479 s, decoded audio hash giống nhau. Cùng 1080×1920, yuv420p, SAR 1:1, DAR 9:16, bt709 và không còn metadata rotation ở output render. [D0 validation](../../.verification/phase3a/quality-d0.json)

ASS D0 trùng SHA-256 với ASS xuất đã lưu của fixture. W2 đo marker hình/tone ở 0,600, 5,450 và 10,025 s. Chênh lớn nhất 0,125 ms trên fixture tổng hợp, cho cùng kết quả ở A và B. VFR 180 frame giữ nguyên toàn bộ PTS khi output xoay vật lý sang 1080×1920. FFprobe báo `avg_frame_rate` 18,0 so với khoảng 18,06 fps, còn cadence theo từng packet giống nhau. [D0](../../.verification/phase3a/quality-d0.json) · [W2 markers](../../.verification/phase3a/quality-W2.json) · [VFR](../../.verification/phase3a/quality-W4-rotation.json)

Từng encoder cho MP4 byte-identical qua ba lượt D0, nên full decode đã kiểm trên cặp đầu áp dụng cho đúng dữ liệu của hai lượt sau. W0 khớp payload video cả năm lượt. 41 file runtime Python và hai manifest project thật được theo dõi đều khớp hash snapshot đầu pha. [Hash và provenance](../../.verification/phase3a-parity.log)

Kiểm bằng hình tại ba mốc D0 cho thấy cùng bố cục, dấu, viền chữ và vùng tối. W5 giữ chi tiết hình học, chữ nhỏ và các vạch chuyển động ở các frame mẫu. NVENC làm mượt một phần nhiễu mịn trên nền màu W5. Hình cắt phụ đề đặt A bên trái, B bên phải. Hình tổng quan đặt A hàng trên, B hàng dưới. Các crop chỉ để xem vùng chữ. [Ảnh D0](../../.verification/phase3a/visual-d0/overview.png) · [Crop chữ D0](../../.verification/phase3a/visual-d0/captions.png) · [Crop W5](../../.verification/phase3a/visual-W5/captions.png)

## W6 — lỗi FFmpeg và cancel

| Cutpoint | Kết quả |
|---|---|
| Encoder không tồn tại | **PASS** · FFmpeg trả exit lỗi, chỉ một attempt renderer, không có output publish. |
| Preset ngoài phạm vi | **PASS** · FFmpeg từ chối `p99` ngay lúc nhận option. |
| GPU không khả dụng | **PASS** · Chỉ định GPU index không tồn tại, encoder trả lỗi mở thiết bị, renderer dọn scratch. |
| Cancel | **PASS** · Marker được phát ở frame 1, child đang chạy bị terminate và reap. |
| FFmpeg báo thành công nhưng output hỏng | **PASS** · Làm hỏng output staged sau exit 0, FFprobe từ chối ở cổng validation. |

Mỗi cutpoint giữ đúng một child và không còn file output publish hay thư mục `.presentation-*`. GPU unavailable là fault nhắm index sai, tránh chủ động gây thiếu VRAM. [Kết quả W6](../../.verification/phase3a/W6.json)

## Suite toàn bộ

| Suite | Kết quả |
|---|---|
| Python | **PASS** · 595 PASS / 600, 5 SKIPPED, 0 lỗi. Gồm F13, Phase 1A/1B/1C/2A/2B, stream copy, container fallback, short atempo, A/V và export cleanup. Chạy với các selector Phase 2A và 2B bật. [Python log](../../.verification/phase3a-python.log) |
| Frontend | **PASS** · 241/241. [UI log](../../.verification/phase3a-ui.log) |
| Giới hạn suite | **SKIPPED** · Hai live E2E thiếu fixture EN/ZH, ba ca file/directory link bị giới hạn bởi host. [Python log](../../.verification/phase3a-python.log) |
| NVENC VFR CQ26 | **PASS** · Same PTS, audio, frame count và rotation policy qua reference. [QA CQ26](../../.verification/phase3a/quality-W4-tune.json) |
