# Phase 3A — Audit và benchmark xuất H.264

Giữ kiến trúc B. Phase 3A đo encoder trên binary dev/bundled đang dùng, khóa baseline production và thử candidate tại điểm gọi FFmpeg trong harness. Snapshot 41 module Python ở commit `64f79bedd37e263cdddd4ea858a1c237b0dd2927` gồm Phase 2B và bản sửa audio elastic cho đoạn ngắn. [Snapshot](../../.verification/phase3a-baseline-engine/snapshot.json) · [Benchmark](PHASE_3A_BENCHMARK_RESULTS.md)

## Luồng hiện tại

| Bước | File và hàm | Hành vi |
|---|---|---|
| Command export | `pipeline.py`, `Engine.dispatch()` | Vào `Engine.working()` và gọi `export()` theo action. Stage reuse khi synthesize, alignment và artifact còn hợp lệ. [Dispatch](../../engine/dubbing/pipeline.py#L364) · [Export](../../engine/dubbing/stages.py#L811) |
| Handoff | `pipeline.py`, `Engine.stage_mux()` | Đóng VieNeu trước mux. Whisper được đóng sau xử lý warning inputs trước synthesize. Ollama daemon độc lập vẫn theo chính sách phiên dịch hiện hành. [Handoff](../../engine/dubbing/pipeline.py#L168) · [Whisper](../../engine/dubbing/stages.py#L636) |
| Evidence | `stages.py`, `stage_mux()`; `timing_workflow.py`, `alignment_current()` | Kiểm speech/timing, selected và dubbed WAV theo receipt, stage align hợp lệ mới publish. [Stage](../../engine/dubbing/stages.py#L729) · [File verification](../../engine/dubbing/timing_workflow.py#L117) |
| Timeline | `elastic_timing.py`, `ElasticTimeline` | Một map frame audio 48 kHz cho PTS hình, các phần source audio và caption. Chỉ tạo timeline nếu report có spans. [Timeline](../../engine/dubbing/elastic_timing.py#L7) |
| Subtitles | `presentation.py`, `write_subtitles()`; `stages.py`, `publish()` | Xuất sidecar ASS/SRT ở cả hai chế độ. Hard subtitle dùng filter libass, filename cố định trong cwd tạm. Sidecar giữ video có thể copy. [Caption writer](../../engine/dubbing/presentation.py#L104) · [Publish](../../engine/dubbing/stages.py#L743) |
| Builder | `presentation_media.py`, `render_presentation()` | Preview, hard subtitle hoặc elastic yêu cầu render. Full export render dùng libx264 fast/CRF22 yuv420p passthrough. Elastic thêm timebase 1:90000. Với audio-only, copy video stream. [Điều kiện](../../engine/dubbing/presentation_media.py#L141) · [Argv](../../engine/dubbing/presentation_media.py#L210) |
| Audio | `presentation_media.py`, `_elastic_audio()`, `render_presentation()` | Đồng bộ PTS, resample 48 kHz, mix stereo và limiter, AAC 192k. Elastic chia source audio theo spans, dùng atempo và pad/trim chính xác. Pad segment ngắn trước atempo để concat nhận frame và PTS. [Elastic audio](../../engine/dubbing/presentation_media.py#L84) · [Mix](../../engine/dubbing/presentation_media.py#L174) |
| Fallback | `stages.py`, `publish()` | Auto thử MP4 rồi MKV khi mux báo RuntimeError. Cấu hình container cụ thể chỉ chạy container đã chọn. Production chưa có encoder fallback. [Container](../../engine/dubbing/stages.py#L753) |
| Cancel | `presentation_media.py`, `_run()` | Checkpoint khi poll child và trước publish. Kết thúc/reap child do request sở hữu. Cancel truyền lên để dừng, giữ output trước đó. [Process](../../engine/dubbing/presentation_media.py#L16) |
| Validation và cleanup | `presentation_media.py`, `_validate()`; `stages.py`, `publish()` | Probe kích thước, codec, audio, duration, FPS và frame count phù hợp. Chỉ tạo đích bằng exclusive write sau validate. `publish()` ghi pending path trước thử container, dọn temp, đổi tên cùng sidecar và lưu output history sau thành công. [Validation](../../engine/dubbing/presentation_media.py#L63) · [Publish cuối](../../engine/dubbing/stages.py#L789) |

Luồng `Media.mux()` không presentation giữ đường legacy copy video và AAC 160k với validation riêng. Packet payload SHA-256 được lấy từ FFprobe khi bật verify ở nhánh có thể copy. [Legacy mux và packet digest](../../engine/dubbing/media.py#L314)

## Cấu hình được kiểm

- Windows, Intel Core i5-14400F, 16 logical CPU, RTX 3050 6.144 MiB, WDDM driver 610.88, Python 3.11.9.
- `.dev/tools/ffmpeg/bin/ffmpeg.exe` phiên bản 9.0.2 Gyan essentials, SHA-256 `3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec`. Dùng explicit path theo dev profile.
- Build có libx264, h264_nvenc, h264 software decoder, h264_cuvid, FFV1, libass, PSNR, SSIM và libvmaf. Probe riêng encode thật p5/H.264 640×360, 60 frame. FFmpeg trả thành công và decode bằng `-xerror` qua đủ frame.

[Dev profile](../../engine/dubbing/profile.py#L11) · [Tauri dependency paths](../../src-tauri/src/engine/dependencies.rs#L43) · [Capability logs](../../.verification/phase3a-capability)

## Phương pháp

D0 dùng chính prepared MP4 1080×1920, khoảng 351 giây, 128 cue và bốn elastic spans trong archive Phase 0. Harness sao chép sang scratch, rebinding các key của receipt phụ thuộc đường dẫn rồi chạy export từ aligned state. Các short fixtures dùng renderer thật. Đường A giữ toàn bộ argv production. B thay nhóm option encoder tại process boundary, giữ lại graph SHA cùng subtitle, timeline, audio và timing options. [Harness](../../scripts/benchmark-phase3a.py) · [Ngưỡng và số liệu](PHASE_3A_BENCHMARK_RESULTS.md)

## Kết quả và phạm vi đề xuất

| Gate | Kết luận |
|---|---|
| Capability | **PASS** · Bundled FFmpeg gọi NVENC thực và giải mã H.264. |
| Correctness | **PASS** · D0 giữ 10.534 frame, cùng PTS và audio hash. W0 giữ payload packet. W2 flash/tone khớp trong 0,125 ms ở ba mốc. |
| Quality | **PASS** trên D0, W1, W2, W4 ngang và W5. P3 CQ28 **FAIL** ngưỡng PSNR của fixture VFR xoay. P3 CQ26 **PASS** trong năm cặp mới trên chính fixture đó. |
| Performance | **PASS** trên D0, median 130,978 → 68,334 s, −47,83%. Tốc độ raw YUV tăng từ 318 lên 405 frame/s. |
| Rollout | **CONDITIONAL GO** để đánh giá tích hợp Phase 5. Điều kiện là probe thiết bị, profile theo workload, fallback có phân loại và headroom khi daemon còn model. |

Encoder CPU là phần chi phí lớn trong baseline dựa trên giảm CPU time khoảng 88,3% khi đổi riêng video encoder. B tiếp tục chạy software decode, libass, elastic, AAC và mux. Mẫu graph-null giúp định lượng tổng chi phí còn lại trong một lượt, thời gian dao động giữa các lượt nên không trừ trực tiếp để suy thời gian từng thành phần. [D0 và chẩn đoán](PHASE_3A_BENCHMARK_RESULTS.md) · [Hồi quy](PHASE_3A_REGRESSION_REPORT.md)

Giữ libx264 cho workload chưa có bằng chứng quality/headroom và đường fallback nếu nguyên nhân đúng ở encoder. Tích hợp tương lai bắt đầu với NVENC opt-in cho các workload render đã đạt cổng. Ưu tiên stream copy khi chỉ đổi audio hoặc sidecar và container thích hợp. Resource handoff khi có Hy-MT resident và 4K ở trạng thái **NOT_RUN**. [ADR](NVENC_ENCODING_STRATEGY.md)
