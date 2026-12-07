# Phase 1A — Kiểm thử hồi quy

Phase 1A bổ sung 13 ca hồi quy. Test mặc định dùng model giả có theo dõi thứ tự constructor, iterator và unload. Benchmark thật là lệnh riêng với model/runtime đã cài trong scratch. [Test lifecycle `WhisperSessionTests:16`](../../engine/tests/test_whisper_session.py#L16) · [Test chunk `ASRResumeTests:14`](../../engine/tests/test_asr_resume.py#L14) · [Benchmark live](PHASE_1A_BENCHMARK_RESULTS.md)

## Những contract được kiểm tra

| Nhóm | Bằng chứng |
|---|---|
| Mượn phiên, lazy và standalone | Tạo phiên chưa gọi constructor. Đổi language và detailed flag vẫn chuyển đúng vào SDK khi mượn cùng model. Borrower giữ phiên sau khi trả kết quả; owner close một lần, từ chối mượn sau khi đóng. Standalone release success và failed inference. [`test_whisper_session.py:92`](../../engine/tests/test_whisper_session.py#L92) · [`test_whisper_session.py:122`](../../engine/tests/test_whisper_session.py#L122) |
| Identity và ranh giới provider | Weight file và mode thay đổi dẫn tới model mới. ASR chính và hai repair dùng chung model. Trace/unit test xác nhận phiên đóng trước translate. Reopen theo đường rollback dùng stage cache, 0 inference. [`test_whisper_session.py:112`](../../engine/tests/test_whisper_session.py#L112) · [`test_whisper_session.py:216`](../../engine/tests/test_whisper_session.py#L216) |
| Cleanup trong lỗi | Iterator được đóng trước unload, kể cả cancel giữa iterator. Lỗi cleanup giữ nguyên lỗi inference/cancel gốc. Close giữa borrow chờ iterator kết thúc. Cancel đến trong load dừng trước decode và release phần đã khởi tạo. [`test_whisper_session.py:133`](../../engine/tests/test_whisper_session.py#L133) · [`test_whisper_session.py:152`](../../engine/tests/test_whisper_session.py#L152) · [`test_whisper_session.py:207`](../../engine/tests/test_whisper_session.py#L207) |
| CPU/GPU/AUTO | CPU INT8, turbo CUDA INT8/FP16, lỗi runtime CUDA, lỗi init và OOM. AUTO fallback sau lỗi CUDA hợp lệ, release CUDA rồi reuse CPU. GPU ép buộc báo lỗi. Ca fallback giữa chunk giữ chunk đã commit và chạy tiếp phần còn lại. [`test_whisper_session.py:159`](../../engine/tests/test_whisper_session.py#L159) · [`test_whisper_session.py:175`](../../engine/tests/test_whisper_session.py#L175) · [`test_asr_resume.py:91`](../../engine/tests/test_asr_resume.py#L91) |
| Cache và recovery | Ba chunk dùng một model, checkpoint đầy đủ trả kết quả với 0 load. Pause/resume chỉ nhận dạng hai chunk còn lại. Cancel sau repair đầu, reopen thấy kết quả đã commit. Resume xử lý hai cửa sổ còn lại; replay receipt dưới rollback có 0 inference. [`test_asr_resume.py:65`](../../engine/tests/test_asr_resume.py#L65) · [`test_asr_resume.py:83`](../../engine/tests/test_asr_resume.py#L83) · [`test_whisper_session.py:238`](../../engine/tests/test_whisper_session.py#L238) |
| Correctness F13 và output | Các test Phase 0.1 giữ manual source/translation, confirmed take và warning unresolved. Ca mới kiểm 0 inference khi cửa sổ chỉ chứa cue bảo vệ. Benchmark đối chiếu SHA nguồn/WAV/model, transcript, cue ID, warning và receipt chi tiết. [`test_phase0_integrity.py:46`](../../engine/tests/test_phase0_integrity.py#L46) · [`test_source_repair.py`](../../engine/tests/test_source_repair.py) · [Parity benchmark](../../.verification/phase1a-whisper/comparison.json) |
| Rollback | Selector `0` chạy ba constructor cho ba cửa sổ và trả cùng nội dung/ID/timestamp. Reopen và repair receipt dùng được sau khi tắt selector. [`test_whisper_session.py:280`](../../engine/tests/test_whisper_session.py#L280) · [Lượt rollback thật](../../.verification/phase1a-whisper/runs/rollback-repair-1/summary.json) |

## Kết quả các bộ kiểm tra

| Kiểm tra | Trạng thái | Kết quả |
|---|---|---|
| Python `unittest discover -s tests -v` | PASS | **551 test, 546 PASS, 0 FAIL/ERROR, 0 expected failures**, gồm 13 ca mới và toàn bộ regression F13. [Log Python](../../.verification/phase1a-python.log) |
| Skip của Python | SKIPPED | **5**, gồm 2 ca live E2E dựa trên biến `DUBBING_TEST_EN/ZH` và 3 ca hardlink/symlink bị giới hạn bởi host. [Log Python](../../.verification/phase1a-python.log) |
| Frontend Node | PASS | **241/241**, 0 skip, 0 lỗi. [Log Node](../../.verification/phase1a-ui.log) |
| Live A/B Whisper CUDA và CPU | PASS | Repair-only, ASR kèm repair, cache, pause/resume, clip nhiều cue, CPU/AUTO và rollback có artifact/trace đối chiếu. [Kết quả](PHASE_1A_BENCHMARK_RESULTS.md) |
| Benchmark cần dữ liệu hoặc runtime bị chặn | BLOCKED | 0 đối với kiểm tra Whisper đã lên kế hoạch. Hai live test E2E mặc định được tính trong SKIPPED ở trên. |
| p95, stress OOM phần cứng và live E2E có Hy-MT/VieNeu | NOT_RUN | OOM và lỗi CUDA được kiểm bằng fixture điều khiển. Hiệu năng các provider khác thuộc pha riêng. |

`git diff --check` đạt. SHA-256 manifest dự án thật trước và sau Phase 1A đều là `95e4eb3b04c4b91e026cb0da69cf613b45419e428abdfbe5f4d3cbe8f9295ec7`. Harness sử dụng project/receipt mới dưới `.verification`. [Harness `worker:33`](../../scripts/benchmark-phase1a.py#L33)
