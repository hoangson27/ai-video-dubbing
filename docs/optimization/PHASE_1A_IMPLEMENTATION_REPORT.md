# Phase 1A — Tối ưu vòng đời Whisper

Base commit `20b95c84659e60bc65bb4890e35e3f47828e882a`. Baseline A dùng bản sao của working tree sau Phase 0.1, lấy trước khi sửa lifecycle. Benchmark B dùng cùng runtime và media trên code Phase 1A. Phase này giữ phương án B. [Thiết kế](WHISPER_SESSION_DESIGN.md) · [Benchmark A/B](PHASE_1A_BENCHMARK_RESULTS.md) · [Hồi quy](PHASE_1A_REGRESSION_REPORT.md)

## Kiến trúc trước và sau

| Phần | Trước Phase 1A | Sau Phase 1A |
|---|---|---|
| ASR chính | Một `recognize()` tạo một `WhisperModel` và chuyển model đó qua tất cả chunk của cùng lời gọi. | Một phiên Engine có thể dùng model đã nạp trong cùng pha ASR. Kết quả ASR chính vẫn dùng cùng thuật toán chunk và decoder. [`providers._transcribe:312`](../../engine/dubbing/providers.py#L312) · [`ASRChunks.run:190`](../../engine/dubbing/asr_chunks.py#L190) |
| Source repair | Mỗi cửa sổ thiếu receipt gọi `transcribe(detailed=True)` riêng, dẫn tới mỗi cửa sổ thêm một constructor. | Các cửa sổ cùng identity mượn model trong cùng pha. F13 và cache vẫn được kiểm trước inference. [`repair_source_warnings:236`](../../engine/dubbing/source_repair.py#L236) · [`source_repair.py:321`](../../engine/dubbing/source_repair.py#L321) |
| Cleanup | Vòng đời model đi theo đối tượng cục bộ của lời gọi. | Owner đóng phiên trước dịch/giọng và khi request kết thúc. Iterator lazy được đóng trước model. [`Engine.working:150`](../../engine/dubbing/pipeline.py#L150) · [`StageRunner.run_one:251`](../../engine/dubbing/stages.py#L251) · [`WhisperSession.release_model:255`](../../engine/dubbing/providers.py#L255) |
| Fallback và checkpoint | CPU `int8`, CUDA `float16` hoặc `int8_float16` trên turbo khi runtime hỗ trợ. AUTO fallback theo các lỗi CUDA đã nhận diện. | Cùng policy. Sau lỗi CUDA hợp lệ, CPU có thể được giữ qua các cửa sổ cùng identity. Checkpoint đã commit tiếp tục từ chunk kế tiếp. [`providers._cuda_unavailable:197`](../../engine/dubbing/providers.py#L197) · [`providers._transcribe:392`](../../engine/dubbing/providers.py#L392) · [`ASRChunks.run:190`](../../engine/dubbing/asr_chunks.py#L190) |

## File đã thay đổi

| Phạm vi | File và điểm vào |
|---|---|
| Constructor, identity, borrow/release và instrumentation | [`providers.WhisperSession:214`](../../engine/dubbing/providers.py#L214), [`transcribe:303`](../../engine/dubbing/providers.py#L303) |
| Ranh giới request, stage và warning | [`Engine.whisper_for_inference:109`](../../engine/dubbing/pipeline.py#L109), [`Engine.working:150`](../../engine/dubbing/pipeline.py#L150), [`StageRunner.run_one:251`](../../engine/dubbing/stages.py#L251), [`StageRunner.stage_transcribe:361`](../../engine/dubbing/stages.py#L361), [`WarningWorkflow._repair_warning_inputs:151`](../../engine/dubbing/warning_resolution.py#L151) |
| Vòng lặp chunk và đường receipt | [`closing_segments:21`](../../engine/dubbing/asr_chunks.py#L21), [`ASRChunks.run:190`](../../engine/dubbing/asr_chunks.py#L190), [`repair_source_warnings:236`](../../engine/dubbing/source_repair.py#L236) |
| Test và benchmark | [`WhisperSessionTests:16`](../../engine/tests/test_whisper_session.py#L16), [`ASRResumeTests:14`](../../engine/tests/test_asr_resume.py#L14), [`benchmark-phase1a.worker:33`](../../scripts/benchmark-phase1a.py#L33) |
| Tài liệu | Báo cáo này, thiết kế phiên, benchmark, hồi quy, [kế hoạch](IMPLEMENTATION_PLAN.md), [readiness](PHASE_1_READINESS.md), [baseline](BASELINE_RESULTS.md) và [schema trace](PERFORMANCE_TRACE_SCHEMA.md). |

## Correctness gate — PASS

Python 546 PASS trên 551 test, 5 SKIPPED, 0 FAIL/ERROR và 0 expected failures. Frontend Node 241/241 PASS. F13 tiếp tục đạt. A/B khớp SHA-256 media/WAV/model, ID, transcript, warning, timestamp và toàn bộ payload nhận dạng chi tiết. D0 với lịch sử overlap cho 128 cue và 72 mốc từ khớp. Cache và checkpoint vẫn đọc được sau khi bật rollback. Manifest dự án thật giữ nguyên hash trước/sau. [Hồi quy](PHASE_1A_REGRESSION_REPORT.md) · [Đối chiếu](../../.verification/phase1a-whisper/comparison.json)

## Lifecycle gate — PASS

Repair-only ba cửa sổ và ASR ba chunk cộng hai repair đều giảm từ 3 xuống 1 constructor. D0 có bốn repair giảm từ 5 xuống 1. Cache đầy đủ đạt 0 load và 0 inference. Model đóng trước bước dịch trên các trace combined. Pause/resume tiếp tục các chunk còn lại, còn CPU/AUTO giữ device/compute phù hợp và fallback giữa các chunk tiếp tục từ checkpoint. [`Engine.working:150`](../../engine/dubbing/pipeline.py#L150) · [`StageRunner.run_one:251`](../../engine/dubbing/stages.py#L251) · [Số liệu](PHASE_1A_BENCHMARK_RESULTS.md)

## Performance gate — PASS

Median repair-only giảm 30,486 → 16,100 s (47,2%, 5 mẫu mỗi nhánh). Median combined giảm 33,798 → 22,335 s (33,9%, 3 mẫu mỗi nhánh). Peak working set Python giảm khoảng 510 MiB ở cả hai fixture. Peak VRAM lấy mẫu của các nhóm lặp là 4.040 MiB baseline và 4.036 MiB tối ưu; ca resume tối ưu chạm 4.044 MiB trên GPU 6.144 MiB. Số lỗi load và OOM trong các lượt GPU thực đã đo là 0. [Benchmark và điều kiện tải nền](PHASE_1A_BENCHMARK_RESULTS.md)

## Rollout readiness — GO

GO cho Phase 1A trên cấu hình mục tiêu đã kiểm chứng. Số liệu tăng tốc áp dụng cho phạm vi Whisper. P95 chưa có đủ mẫu và peak VRAM là lấy mẫu toàn thiết bị. Giữ selector rollback để mở lại hoặc tiếp tục bằng vòng đời theo từng lời gọi. Phase 1B cần duyệt riêng và vẫn **CONDITIONAL GO**. [Cách rollback](WHISPER_SESSION_DESIGN.md#rollback) · [Điều kiện Phase 1B](PHASE_1_READINESS.md#hy-mt--điều-kiện-mở-phase-1b)

## Tương thích và rủi ro còn lại

- API standalone, checkpoint transcript, cache WAV/ASR, receipt sửa nguồn và bảo vệ bản sửa tay dùng định dạng hiện có. Đường tạo `WhisperModel` giữ các lựa chọn decoder, compute, language và VAD như trước. [`providers.transcribe:303`](../../engine/dubbing/providers.py#L303) · [`StageRunner.stage_key:105`](../../engine/dubbing/stages.py#L105) · [`repair_source_warnings:267`](../../engine/dubbing/source_repair.py#L267)
- Release theo request và ranh giới chuyển provider. Sampler đo toàn thiết bị, Windows có thể giữ CUDA context và VRAM background sau khi gọi unload. Lỗi load, OOM, cancel trong lúc load và fallback sau chunk commit được kiểm bằng fixture kiểm soát; mẫu live dùng GPU thực để đo tài nguyên. [`WhisperSession.release_model:255`](../../engine/dubbing/providers.py#L255) · [`WhisperSessionTests:175`](../../engine/tests/test_whisper_session.py#L175) · [`ASRResumeTests:91`](../../engine/tests/test_asr_resume.py#L91)
- Rollback bằng `AIVD_WHISPER_SESSION_REUSE=0` trên tiến trình cha, sau đó mở lại hoặc tiếp tục từ checkpoint. Selector giữ đường gọi từng model và guard F13. [`Engine.whisper_for_inference:109`](../../engine/dubbing/pipeline.py#L109) · [`WhisperSessionTests:279`](../../engine/tests/test_whisper_session.py#L279)
- Readiness nhà cung cấp dịch vẫn cần scope ownership/release Ollama, cue dài, benchmark riêng cho main và multi-cue repair, p95 khi đủ mẫu và F13 đứng vững. [Điều kiện Phase 1B](PHASE_1_READINESS.md)
