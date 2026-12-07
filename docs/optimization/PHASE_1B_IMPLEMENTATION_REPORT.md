# Phase 1B — Vòng đời phiên dịch Hy-MT

Base commit `20b95c84659e60bc65bb4890e35e3f47828e882a`. Baseline chạy từ snapshot working tree sau Phase 1A. Gate 1B.0 xác minh Q8_0, Ollama `0.40.16`, cấu hình GPU hiện hành và quyền benchmark trên daemon, cổng và model store riêng. Thời hạn giữ model, kiểm digest và quyền unload được xử lý trong scope Python theo pha dịch. [Thiết kế](HYMT_SESSION_DESIGN.md) · [Benchmark A/B và rollback](PHASE_1B_BENCHMARK_RESULTS.md) · [Hồi quy](PHASE_1B_REGRESSION_REPORT.md)

## Kiến trúc trước và sau

| Luồng | Trước | Phase 1B |
|---|---|---|
| Dịch chính | Một `OllamaTranslator.translate` giữ residency cho cả lượt. `/api/tags` dùng ở stage và provider. GPU verification chạy sau vòng dịch. | Vẫn giữ một model khi cấu hình runner tương thích. Scope kiểm digest, thế hệ listener và residency trước mỗi lần callback commit. [`stages.py:_stage_translate, dòng 444`](../../engine/dubbing/stages.py#L444) · [`providers.py:OllamaTranslator.translate, dòng 708`](../../engine/dubbing/providers.py#L708) |
| Warning / dịch lại / selected repair | Mỗi cue warning gọi đường dịch lại độc lập, tra cứu nhiều lần và phát lệnh unload ngay cuối lời gọi. | Một outer scope opt-in giữ residency và metadata qua các cue hợp lệ, mỗi callback vẫn commit ngay. Scope một lời gọi dùng cho thao tác độc lập và rollback. [`warning_resolution.py:_repair_warning_translations, dòng 179`](../../engine/dubbing/warning_resolution.py#L179) · [`project_edits.py:_segment_action, dòng 382`](../../engine/dubbing/project_edits.py#L382) · [`text_workflow.py:_repair_translations, dòng 86`](../../engine/dubbing/text_workflow.py#L86) |
| Transport và daemon | Python mở HTTP connection riêng cho mỗi request. Native quản lý process đã tạo và kiểm PID cổng dev. | Giữ transport, process lifecycle và native ownership. Mặc định dùng TTL hữu hạn trên daemon dùng chung. Cleanup chủ động chỉ dành cho lease độc quyền đã xác minh và model được nạp bởi scope đó. [`providers.py:_ollama_request, dòng 514`](../../engine/dubbing/providers.py#L514) · [`ollama_session.py:TranslationSession.close`](../../engine/dubbing/ollama_session.py#L190) · [`dependencies.rs:owned_ollama_alive`](../../src-tauri/src/engine/dependencies.rs#L99) |
| Context và tài nguyên | Hy-MT dịch một cue mỗi prompt. Context sửa lấy theo các cue lân cận với thứ tự hiện hành. | Giữ nguyên template, thứ tự, profile, context và thông số generation. Ranh giới Phase 1A đóng Whisper trước bước dịch, còn scope dịch đóng trước bước xử lý giọng. [`hy_mt.py:payload, dòng 14`](../../engine/dubbing/hy_mt.py#L14) · [`providers.py:context_for, dòng 768`](../../engine/dubbing/providers.py#L768) · [`stages.py:run_one, dòng 259`](../../engine/dubbing/stages.py#L259) |

## File đã thay đổi

| Phạm vi | File |
|---|---|
| Phiên và kiểm tiến trình listener | [`ollama_session.py:listener_identity, dòng 18`](../../engine/dubbing/ollama_session.py#L18), [`TranslationSession`](../../engine/dubbing/ollama_session.py#L67) |
| Ownership, khai báo scope và dịch | [`pipeline.py:translation_scope, dòng 124`](../../engine/dubbing/pipeline.py#L124), [`providers.py:_batch, dòng 831`](../../engine/dubbing/providers.py#L831), [`stages.py:effective_translation_identity, dòng 72`](../../engine/dubbing/stages.py#L72) |
| Sửa cảnh báo và lưu từng cue | [`warning_resolution.py:_repair_warning_inputs, dòng 151`](../../engine/dubbing/warning_resolution.py#L151), [`project_edits.py:segment_action, dòng 376`](../../engine/dubbing/project_edits.py#L376), [`text_workflow.py:repair_translations, dòng 82`](../../engine/dubbing/text_workflow.py#L82) |
| Tests | [`test_hymt_session.py:TranslationSessionTests`](../../engine/tests/test_hymt_session.py#L63), [`TranslationHandoffTests`](../../engine/tests/test_hymt_session.py#L259), fixture metadata trong [`test_hy_mt.py`](../../engine/tests/test_hy_mt.py#L202) |
| Harness | [`benchmark-phase1b.py`](../../scripts/benchmark-phase1b.py#L72) và helper daemon cô lập trong [`benchmark-phase0.py:hy_mt_live`](../../scripts/benchmark-phase0.py#L346) |
| Tài liệu | Báo cáo này, thiết kế, benchmark, hồi quy, [kế hoạch](IMPLEMENTATION_PLAN.md), [readiness](PHASE_1_READINESS.md), [baseline](BASELINE_RESULTS.md) và [schema trace](PERFORMANCE_TRACE_SCHEMA.md) |

## Tương thích và phạm vi vận hành

- Khóa `translation-v3`, khóa selected repair, input revision và receipt giữ schema. Metadata hợp lệ cho cùng scope; digest và residency được đối chiếu sát ranh giới commit. Các ca edit F13 tiếp tục bảo vệ nội dung chỉnh tay và take. [`StageRunner.translation_signature, dòng 94`](../../engine/dubbing/stages.py#L94) · [`ProjectEdits.translation_repair_target`](../../engine/dubbing/project_edits.py#L44) · [`TranslationSession.verify_response`](../../engine/dubbing/ollama_session.py#L170)
- `AIVD_HYMT_SESSION_REUSE=1` bật chia sẻ đợt sửa warning. Giá trị `0` hoặc biến trống mở scope cho mỗi lời gọi, giữ checkpoint và chính sách TTL dùng chung. Model nạp bởi lease độc quyền có thể được giải phóng trước các pha sau. Việc sandbox chặn loopback mặc định được xử lý bằng quyền chạy benchmark đã cấp. App, daemon và project thật tiếp tục dùng cấu hình hiện có. [`Engine.translation_scope, dòng 124`](../../engine/dubbing/pipeline.py#L124) · [Ownership và rollback](HYMT_SESSION_DESIGN.md#rollback)
- Scope Phase 1B giữ implementation và settings của Whisper Phase 1A, các thao tác chuẩn bị nguồn, model/prompt dịch và vòng đời VieNeu tại code hiện hành. Baseline của các phần đó được lưu riêng. [Phase 1A](PHASE_1A_IMPLEMENTATION_REPORT.md) · [Readiness](PHASE_1_READINESS.md)

## Correctness gate — FAIL ở kiểm tra chất lượng live

Python **565/570 PASS**, **5 SKIPPED**, 0 FAIL/ERROR và 0 expected failures trên bản cuối, gồm 19 ca mới. Node **241/241 PASS**. F13, Phase 1A, checkpoint, callback commit và cache giữ contract. Kiểm tra tên riêng gồm 5 cặp A/B cho đợt 10 cue. Cùng payload ở cue 9, A giữ “Bác sĩ Lin” trong 5/5 lượt, B trả “Bác sĩ Lý” trong 5/5 lượt. Sự thay đổi chỉ lan vào phần context từ cue 9 của prompt cue 10. Baseline long cũng có lỗi tên riêng có sẵn, được liệt kê riêng. Giữ nguyên tham số sinh và mẫu prompt trong Phase 1B. [Phân tích chất lượng và payload](PHASE_1B_BENCHMARK_RESULTS.md#chất-lượng-và-rollback) · [Hồi quy](PHASE_1B_REGRESSION_REPORT.md)

## Lifecycle gate — PASS theo identity runner và ownership

Đợt 4, 10 và 20 cue cùng context đều nạp một lần ở B. Lượt cache có 0 chat và 0 load. Đợt resume xử lý đúng ba cue còn lại, dùng một phiên mới. Rollback trên daemon độc quyền quay về load/unload theo lời gọi. Daemon dùng chung giữ TTL và model resident có từ trước được bảo toàn. Handoff thật đóng Whisper trước chat và quan sát `/api/ps` rỗng sau unload Hy-MT trong lease độc quyền. [Benchmark](PHASE_1B_BENCHMARK_RESULTS.md) · [`TranslationSession.close:191`](../../engine/dubbing/ollama_session.py#L191)

## Performance gate — PASS cho các đợt context tương thích, FAIL khi context luân phiên

Repair 4 cue giảm **56,8%**, repair 10 cue giảm **71,1%** theo median. Cặp 20 cue dùng context 2.048 giảm **76,0%**. Với 20 cue đổi giữa context 2.048 và 4.096, load giảm 20 → 17 nhưng wall tăng **8,1%**, nên workload này trượt ngưỡng cải thiện. Main 20 cue tăng **4,3%**, dưới ngưỡng non-regression, và giữ một load. A/B chủ đạo giữ số chat và số commit, sampled VRAM nằm dưới 6.144 MiB. [Chỉ số, tải nền và ngưỡng](PHASE_1B_BENCHMARK_RESULTS.md)

## Rollout readiness — CONDITIONAL GO

Cho phép thử opt-in. Giữ vòng đời theo lời gọi cho warning mặc định trước khi cổng tên riêng và workload đổi context đạt. Kết quả khác biệt live chưa xác định được cơ chế cụ thể trong runner. Rollback giữ an toàn ownership, nên daemon dùng chung có thể giữ model warm theo TTL qua các scope riêng. Phase 1B dừng tại đây. Phase 1C cần duyệt riêng, baseline trial thật/ONNX nhiều pass, cache và xác minh handoff tài nguyên theo loại daemon. [Rollback](HYMT_SESSION_DESIGN.md#rollback) · [Điều kiện Phase 1C](PHASE_1_READINESS.md#điều-kiện-mở-phase-1c)
