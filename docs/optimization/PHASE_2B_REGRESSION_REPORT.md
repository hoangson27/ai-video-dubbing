# Phase 2B — Hồi quy và đối chiếu reference

| Phép kiểm | Kết quả |
|---|---|
| Python toàn bộ với hai selector Phase 2B và selector Phase 2A bật | **PASS** · 595 PASS trên 600, 5 SKIPPED, 0 lỗi. Gồm F13, Phase 1A/1B/1C/2A, export FFmpeg và các bài test A/V hiện có. [Python log](../../.verification/phase2b-python.log) |
| Skip của suite mặc định | **SKIPPED** · Hai live E2E thiếu fixture EN/ZH và ba ca file/directory link bị giới hạn bởi host. [Python log](../../.verification/phase2b-python.log) |
| Focused planner, WAV, F13, VieNeu và journal | **PASS** · 47/47, gồm 8 test Phase 2B. [Focused log](../../.verification/phase2b-focused.log) |
| Frontend | **PASS** · 241/241. [UI log](../../.verification/phase2b-ui.log) |
| D0 full view ở cùng path | **PASS** · Mọi field khớp ở ba lần gọi, gồm key của override, với 2 planner hit và 254 speech hit. [Payload parity](../../.verification/phase2b-d0-view-parity.log) |
| Overflow và reopen | **PASS** · 11/11 lượt khớp accepted/rejected trial, WAV, timing receipt, warning state và số init/inference. [Overflow parity](../../.verification/phase2b-overflow-parity.log) |

Baseline snapshot được đối chiếu lại đủ 40 file. Hai manifest project thật được theo dõi có SHA-256 khớp trước và sau. Các lượt benchmark và fault/regression chạy trong scratch. [Kiểm source](../../.verification/phase2b-source.log) · [Đối chiếu project](../../.verification/phase2b-report-verification.log)

## Planner và invalidation

| Tình huống | Kiểm thử |
|---|---|
| Cùng input, ownership | So mọi field cached preview với full reference, sửa report trả ra rồi kiểm lần kế tiếp. [Parity](../../engine/tests/test_projection_reuse.py#L44) |
| Order, cue timing, duration, measurement, voice/speed, selected take, manual và fit constraints | Từng ca đổi input chạy full planner và đối chiếu reference. [Dependency matrix test](../../engine/tests/test_projection_reuse.py#L58) |
| Elastic và timing receipt | Thay elastic option, tiếp tục chiếu receipt mới. Thiếu selected WAV bỏ measurement khỏi bản chiếu và tính lại. Fixture elastic render thật kiểm receipt và dubbed WAV. [Timing and elastic](../../engine/tests/test_projection_reuse.py#L87) · [Harness](../../scripts/benchmark-phase2b.py) |
| Lỗi và dữ liệu cũ | Hai lần planner lỗi đều chạy reference. Measurement có tuple giữ đúng kiểu qua fallback. [Exception](../../engine/tests/test_projection_reuse.py#L106) |
| Scope, isolation và rollback | Project khác và request mới tính lại. Nested rollback đi qua reference và trả lại scope cha khi thoát. [Scope](../../engine/tests/test_projection_reuse.py#L124) |
| Speech receipt và view state | Manual translation và normalizer receipt đổi cập nhật kết quả. Progress, warning budget, warning message, export history và selected manual WAV đều đọc lại. [Speech assessment](../../engine/tests/test_projection_reuse.py#L142) · [Real view](../../engine/tests/test_projection_reuse.py#L166) |
| Detector lỗi tạm thời | Lượt assessment đầu trả language uncertain. Lượt sau tính lại, và chỉ cache kết quả có bằng chứng. [Detector test](../../engine/tests/test_projection_reuse.py#L202) |

## WAV, warning và recovery

`measure_audio()` tiếp tục stat/resolve và xác minh định dạng, frames và SHA-256 PCM theo identity hiện có. Existing tests bao phủ WAV thiếu hoặc hỏng, WAV đổi nội dung, receipt cũ/sai, manual take và reopen. Preview dùng evidence đã lưu. Các stage kiểm artifact trước khi commit kết quả mới. [Measurement](../../engine/dubbing/speech_timing.py#L29) · [TTS validation](../../engine/dubbing/stages.py#L655) · [Alignment verification](../../engine/dubbing/timing_workflow.py#L117) · [WAV tests](../../engine/tests/test_speech_timing.py) · [Hồi quy Phase 2A](PHASE_2A_REGRESSION_REPORT.md)

Controlled overflow gọi `resolve_warnings()`, dùng VieNeu ONNX CPU thật và phản hồi rút gọn cố định. Harness kiểm một trial bị loại và một trial được áp dụng. Thiết kế giữ warning state, retry budget và quyết định trial trong workflow hiện hành. Pause/resume và selector Phase 2A được đo với hai nhánh, còn cancel và journal replay nằm trong regression suite. [Workflow warning](../../engine/dubbing/warning_resolution.py#L257) · [Harness overflow](../../scripts/benchmark-phase2b.py) · [Suite VieNeu](../../engine/tests/test_vieneu_session.py#L120) · [Suite journal](../../engine/tests/test_voice_journal_noop.py)
