# Phase 1C — Hồi quy VieNeu ONNX CPU

| Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|
| Python toàn bộ | **PASS** | 580 test, 575 PASS, 5 SKIPPED, 0 FAIL/ERROR, trong 182,076 s. Dùng `tempfile.tempdir` trong `.verification` để tránh lỗi đổi hoa/thường của đường dẫn sandbox Windows. [Log Python](../../.verification/phase1c-python.log) |
| Python tập trung | **PASS** | 65/65 ca gồm tám ca mới, Hy-MT, Whisper, F13, warning resolution và TTS resume. [Log tập trung](../../.verification/phase1c-focused.log) |
| Frontend | **PASS** | 241/241. [Log frontend](../../.verification/phase1c-ui.log) |
| Giới hạn fixture mặc định | **SKIPPED** | Hai live E2E thiếu fixture EN/ZH và ba test liên kết tệp/thư mục do host giới hạn. Controlled ONNX CPU và live Hy-MT riêng đã chạy. [Log Python](../../.verification/phase1c-python.log) |
| Stress ngoài cấu hình đích | **NOT_RUN** | CUDA TTS, OOM vật lý, nghe mù độc lập và tái sinh cold toàn bộ D0. |

## Coverage và kết quả

- **Lazy, borrow, close, identity và lỗi.** Ca mới xác minh chưa tạo model khi mượn, voice được chuyển đúng mỗi lượt, provider tạo mới khi đổi WAV signature/codec revision, close idempotent, đóng provider lỗi rồi cho infer sau nạp lại và giữ lỗi gốc nếu close lỗi. `Engine` không mượn CPU session ở AUTO/GPU/rollback. [Unit tests](../../engine/tests/test_vieneu_session.py#L30) · [Selector](../../engine/tests/test_vieneu_session.py#L192)
- **Trial, timing và rollback.** Một trial bị loại giữ nguyên audio cũ và receipt, lần sau phù hợp giữ chính WAV đã đo, không sinh lại khi reopen với selector tắt. Controlled A/B giữ hai attempt, một trial được chọn và cùng hash WAV. Bài live khung chặt giữ cùng số lần thử và dừng review ở cả A/B. [Hồi quy trial](../../engine/tests/test_vieneu_session.py#L120) · [Benchmark](PHASE_1C_BENCHMARK_RESULTS.md#live-hy-mt-và-handoff)
- **Audio và dữ liệu tay.** Test đổi voice/speed/spoken text bảo toàn per-cue voice và làm mới WAV key trên cùng model. Test manual source, manual translation và confirmed take giữ bytes và 0 load. WAV thật mono PCM 16-bit 48 kHz, không clip tại canary và các cặp controlled khớp hash. SDK của app gọi preset từng inference. Ref audio tùy chỉnh không được truyền trong pipeline production hiện tại. [Voice/speed](../../engine/tests/test_vieneu_session.py#L203) · [Manual take](../../engine/tests/test_vieneu_session.py#L220) · [Audio](PHASE_1C_BENCHMARK_RESULTS.md#chất-lượng-audio-và-d0)
- **Recovery.** Cancel và pause đóng scope. Resume/reopen giữ checkpoint cũ, chỉ sinh cue thiếu. Fixture pause/resume A, B và rollback C đều giữ hash cue đã commit, 1 init và 1 inference mỗi request có miss. `Jobs.save_segment_progress` và voice journal giữ format. [Test recovery](../../engine/tests/test_vieneu_session.py#L157) · [Pause/resume B](../../.verification/phase1c-vieneu/compare/resume-1-B/summary.json) · [Journal](../../engine/dubbing/jobs.py#L308)
- **Phase 1A/1B và F13.** Các bộ hồi quy trước chạy lại. Hai policy live giữ được handoff. Phase 1C không sửa payload, sampling, ownership/selector Hy-MT hay giải quyết lỗi chất lượng Phase 1B.1. [Handoff](PHASE_1C_BENCHMARK_RESULTS.md#live-hy-mt-và-handoff) · [Quyết định Phase 1B.1](PHASE_1B_1_REPORT.md)

SHA-256 `project.json` thực trước/sau là `95E4EB3B04C4B91E026CB0DA69CF613B45419E428ABDFBE5F4D3CBE8F9295EC7`. Snapshot Phase 1B.1 và lịch sử thay đổi được giữ. [Snapshot runtime](../../.verification/phase1c-baseline-engine/snapshot.json)
