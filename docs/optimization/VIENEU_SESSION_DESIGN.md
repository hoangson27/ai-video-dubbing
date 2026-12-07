# Thiết kế phiên VieNeu CPU trong một request

## Quyết định

Phương án B tiếp tục áp dụng. Giữ một instance VieNeu v3 Turbo ONNX/CPU khi có nhiều inference tương thích trong một `Engine.working()`. Bật thử bằng `AIVD_VIENEU_SESSION_REUSE=1` với thiết bị tạo giọng đặt CPU. Unset hoặc `0`, AUTO và GPU giữ lifecycle theo pass. Chọn scope này vì baseline chứng minh nhiều init trong cùng request và app đang dùng một Python process cho mỗi request. Giới hạn trong một pass giữ chi phí lặp ở đường overflow. Worker hay quản lý model toàn cục nằm ngoài kiến trúc Phase 1C. [Cổng baseline](PHASE_1C_BENCHMARK_RESULTS.md#gate-1c0) · [Cờ và owner](../../engine/dubbing/pipeline.py#L153)

## Owner và borrower

| Ranh giới | Hành vi |
|---|---|
| `Engine.working()` | Mở phạm vi xử lý project. Khi cache miss gọi `speech_provider()`, Engine mới tạo session nhẹ. `VieNeuCpuSession.synthesize()` mới tạo provider và provider chỉ nạp SDK khi tới inference. [Engine](../../engine/dubbing/pipeline.py#L201) · [Session](../../engine/dubbing/vieneu_session.py#L39) · [SDK lazy load](../../engine/dubbing/providers.py#L1182) |
| `StageRunner.stage_synthesize()` | Kiểm selected WAV và shared cache theo key trước khi lấy provider. Full cache, WAV manual hợp lệ và nội dung không lời không nạp model. [Synthesize](../../engine/dubbing/stages.py#L635) · [Tạo WAV và silence](../../engine/dubbing/stages.py#L574) |
| `WarningWorkflow._fit_warning_speech()` | Vẫn đo từng candidate. Các vòng mượn instance khi tương thích. Waveform đã đo được chuyển vào vị trí take khi đạt. Nếu bị loại, file nằm trong thư mục tạm đã được dọn. Giữ điều kiện plan và giới hạn hai lần thử. [Trial](../../engine/dubbing/warning_resolution.py#L257) · [Apply](../../engine/dubbing/speech_edits.py#L295) |
| `TimingWorkflow.prepare_speech_groups()` và tái sinh cue | Cache nhóm, quy tắc hợp nhóm, refit và checkpoint cũ. Provider được mượn khi cần inference. [Nhóm](../../engine/dubbing/timing_workflow.py#L156) · [Regenerate](../../engine/dubbing/project_edits.py#L390) |
| Kết thúc hoặc mux | Engine đóng session trước mux, thường hoặc qua `finally`. Pause, cancel và lỗi cũng đóng scope. Borrower gọi `synthesize()` qua session. Khi init/infer/ghi WAV của provider lỗi, session nhả provider trước khi ném lại lỗi và có thể nạp mới khi inference tiếp theo thực sự cần. [Mux và đóng](../../engine/dubbing/pipeline.py#L163) · [Finally](../../engine/dubbing/pipeline.py#L237) · [Release](../../engine/dubbing/vieneu_session.py#L58) |

`VieNeuSpeech.close()` đặt tham chiếu SDK về rỗng rồi gọi `close()` của VieNeu. Trong SDK cài trên máy, `V3TurboVieNeuTTS.close()` đóng stream scheduler nếu có và bỏ các engine references. ONNX lite khởi tạo `InferenceSession` cho prefill, decode, acoustic và codec. Mốc `tts.last_session_release` ghi lúc kết thúc cleanup của app. RAM thực tế được đo bằng process working set và bộ lấy mẫu hệ thống. [Provider close](../../engine/dubbing/providers.py#L1133) · [SDK 3.8.3](https://pypi.org/project/vieneu/3.8.3/) · [Close trong SDK cài đặt](../../.dev/venv/Lib/site-packages/vieneu/v3turbo.py#L831) · [ONNX sessions](../../.dev/venv/Lib/site-packages/vieneu/_v3_turbo_engine/onnx_runtime_lite.py#L158)

## Identity và semantics

`_binding()` lấy backend/device và model path đã resolve, chữ ký `tts_key()` có fingerprint size/mtime/inode của model, ONNX config và preset repo, phiên bản SDK/ORT, fingerprint preset bundle và revision cùng fingerprint codec cache. Mỗi lần borrow đầu pass kiểm identity và đóng provider cũ nếu đổi. Benchmark lưu SHA-256 weights độc lập. Cách kiểm lúc borrow dùng metadata file để tránh đọc lại model lớn theo cue. Điều kiện vận hành là weight ổn định trong một pass. [Binding](../../engine/dubbing/vieneu_session.py#L18) · [TTS key](../../engine/dubbing/stages.py#L550) · [Fingerprint](../../engine/dubbing/jobs.py#L72)

Voice, speed và spoken text thay theo cue, giữ trong WAV cache key và chỉ được chuyển tới inference/retime như trước. SDK chọn preset qua voice truyền trong mỗi lời gọi. App không giữ ref audio/speaker embedding riêng ngoài SDK. Hai preset được đo trên cùng scope hoạt động đúng từng lời gọi. Chuẩn hóa và tham số sampling production giữ nguyên, PCM mono 16-bit 48 kHz đi qua cùng đường validation và đo độ dài. [WAV key](../../engine/dubbing/stages.py#L176) · [VieNeu infer](../../engine/dubbing/providers.py#L1178) · [Preset SDK](../../.dev/venv/Lib/site-packages/vieneu/v3turbo.py#L325) · [WAV validation](../../engine/dubbing/speech_timing.py#L29)

## Bàn giao từ Hy-MT và rollback

Shortening tự động cho model Hy‑MT trực tiếp dựng payload với `keep_alive='45s'`. Đường JSON helper khác dùng `keep_alive=0` ở request sinh kết quả. Cả hai đi ngoài TranslationSession đang quản lý dịch chính. Phase 1C giữ prompt, TTL, selector và lease Hy‑MT. Trên hai policy được mô phỏng bằng daemon riêng, Hy‑MT còn resident ở lượt trial CPU. `keep_alive=0` của helper có thể khiến runner dùng chung hết hạn khi request xong. Vấn đề này thuộc backlog ownership riêng. [Shortening](../../engine/dubbing/speech_edits.py#L227) · [Direct payload](../../engine/dubbing/hy_mt.py#L80) · [Helper payload](../../engine/dubbing/speech_edits.py#L77) · [Handoff live](PHASE_1C_BENCHMARK_RESULTS.md#live-hy-mt-và-handoff)

Unset hoặc đặt `AIVD_VIENEU_SESSION_REUSE=0` trước request mới để quay lại provider theo pass. Cache key, WAV đã chọn, journal, receipt, dữ liệu tay và checkpoint tiếp tục dùng được. Lượt C xác minh cả overflow và pause/resume. [Rollback A/B/C](PHASE_1C_BENCHMARK_RESULTS.md#controlled-ab-onnx-cpu) · [Hồi quy](PHASE_1C_REGRESSION_REPORT.md)
