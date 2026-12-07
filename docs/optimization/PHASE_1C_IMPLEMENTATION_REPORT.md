# Phase 1C — Vòng đời phiên VieNeu ONNX CPU

**CONDITIONAL GO cho opt-in CPU.** Giữ kiến trúc B. Scope qua synth, trial và nhóm lời đọc trong một request giảm init mà giữ nguyên quy tắc tạo, đo, chọn và lưu WAV. Để thử, chọn CPU cho **Tạo giọng** và đặt `AIVD_VIENEU_SESSION_REUSE=1` trước khi mở app. Unset hoặc `0` quay về lifecycle cũ từ request tiếp theo. [Thiết kế](VIENEU_SESSION_DESIGN.md) · [Benchmark](PHASE_1C_BENCHMARK_RESULTS.md)

| Gate | Kết quả | Bằng chứng |
|---|---|---|
| Baseline 1C.0 | **PASS** | Một request với hai vòng trial có 3 init, 4 infer. Live baseline cũng có nhiều lượt init. Tất cả trước đổi runtime. [Gate](PHASE_1C_BENCHMARK_RESULTS.md#gate-1c0) |
| Correctness | **PASS** | Checkpoint, receipt, resume, manual source, bản dịch tay, take đã xác nhận, F13, Phase 1A và Phase 1B qua hồi quy. [Kết quả test](PHASE_1C_REGRESSION_REPORT.md) |
| Audio quality | **PASS trong controlled fixture** | 25 cặp pass và canary đổi voice/speed khớp WAV. Live chấp nhận hoặc từ chối theo cùng planner. Kết quả live thay đổi length theo sampling và chưa có nghe độc lập. [Audio quality](PHASE_1C_BENCHMARK_RESULTS.md#chất-lượng-audio-và-d0) |
| Lifecycle | **PASS** | 1 init trong scope tương thích, 0 init và infer khi full cache. Owner đóng trên success, pause, cancel, exception, đổi identity và trước mux. AUTO/GPU duy trì khởi tạo theo pass. [Ownership](VIENEU_SESSION_DESIGN.md#owner-và-borrower) |
| Performance | **PASS trên fixture đã đo** | Overflow median **13,366 → 8,748 s**, giảm **34,6%**. Peak working set median **3.513 → 1.334 MiB**. Cold hai cue tăng 1,1%, trong ngưỡng. Live shortening không chậm bất lợi trong các cặp đã đo. [Controlled A/B](PHASE_1C_BENCHMARK_RESULTS.md#controlled-ab-onnx-cpu) |
| Rollout | **CONDITIONAL GO** | Opt-in cho ONNX CPU trên cấu hình đã thử. Live còn ít mẫu, D0 chỉ kiểm warm artifact và phạm vi audio độc lập còn giới hạn. Rollback C qua overflow và resume. [Readiness](PHASE_1_READINESS.md#vieneu) |

## Trước và sau

Trước Phase 1C, `stage_synthesize()`, `_fit_warning_speech()` và `prepare_speech_groups()` đều giữ một provider cục bộ rồi nạp lại ở lần gọi kế tiếp có miss. Request chạy nhiều lượt tạo giọng có thể giữ lại vùng nhớ đã cấp phát của các ORT instance trước trong working set. Sau thay đổi, các helper mượn từ `Engine` khi opt-in CPU. Instance vẫn được tạo muộn ở lần gọi inference đầu, dùng lại khi binding tương thích và giải phóng qua owner. Các path AUTO/GPU và preview standalone đi qua cơ chế cũ. [Synthesize](../../engine/dubbing/stages.py#L635) · [Trial](../../engine/dubbing/warning_resolution.py#L257) · [Speech group](../../engine/dubbing/timing_workflow.py#L156) · [Owner](../../engine/dubbing/pipeline.py#L153) · [Preview](../../engine/dubbing/pipeline.py#L395)

## File thay đổi

- `engine/dubbing/vieneu_session.py` giữ binding, tái sử dụng, invalidate khi provider lỗi và cleanup idempotent. `engine/dubbing/providers.py` bổ sung `VieNeuSpeech.close()` gọi SDK. [Session](../../engine/dubbing/vieneu_session.py#L39) · [Close](../../engine/dubbing/providers.py#L1133)
- `pipeline.py` sở hữu scope. `stages.py`, `warning_resolution.py`, `timing_workflow.py` và `project_edits.py` đổi điểm lấy provider, giữ consent manual, cache, waveform, duration và phương án timing. [Owner](../../engine/dubbing/pipeline.py#L153) · [Cấp provider](../../engine/dubbing/stages.py#L559) · [Regen](../../engine/dubbing/project_edits.py#L390)
- `engine/tests/test_vieneu_session.py` bổ sung tám ca độc lập GPU/network. `scripts/benchmark-phase1c.py` chạy controlled/standalone/live và kiểm D0 từ bản sao chọn lọc. Bốn báo cáo Phase 1C và các tài liệu roadmap, readiness, baseline, trace schema được cập nhật. [Test](../../engine/tests/test_vieneu_session.py) · [Harness](../../scripts/benchmark-phase1c.py)

## Giới hạn và đề xuất Phase 2

Phase 1C giữ nguyên source preparation, chính sách Hy‑MT và alignment. Case ép khung chặt live có hai trial bị từ chối ở mỗi nhánh và cả hai dừng để review. Hy‑MT direct shortening giữ TTL 45s. Helper khác có `keep_alive=0` ngoài session dịch, cần audit ownership riêng trước khi thay đổi. Không có kết luận thu hồi toàn bộ native RAM hoặc headroom cho CUDA TTS. [Handoff](PHASE_1C_BENCHMARK_RESULTS.md#live-hy-mt-và-handoff)

**Phase 2 nên bắt đầu từ các lượt kiểm WAV đã hợp lệ.** Fixture D0 có 128 WAV hit và 0 inference nhưng đi qua 8,30 s wall, trong đó 4,72 s append voice journal trong pass. Cần trace chính xác số ghi journal của cue mà key và measurement giống nhau, rồi thử bỏ riêng bản ghi lặp nếu giữ được recovery, cảnh báo corruption, checkpoint F13 và downgrade. Tiếp theo kiểm số lần dựng full plan giữa nhiều vòng và tỷ lệ fsync trước khi đề xuất thay đổi. Phase 1C kết thúc tại đây. [D0](../../.verification/phase1c-vieneu/warm-d0/warm-d0.trace.json) · [Voice journal](../../engine/dubbing/jobs.py#L308) · [Full planner](../../engine/dubbing/speech_timing.py#L237)
