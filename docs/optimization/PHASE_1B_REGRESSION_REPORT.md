# Phase 1B — Kiểm thử hồi quy

## Các contract được kiểm tra

| Nhóm | Ca kiểm tra và bằng chứng |
|---|---|
| Lazy, cache và standalone | Phiên rỗng và cache toàn bộ có 0 HTTP trong provider. Standalone giữ mapping, input, context và API. Borrower hoàn tất nhiều lượt trước khi owner close. Một phiên đã đóng từ chối sử dụng lại. [`TranslationSessionTests:83`](../../engine/tests/test_hymt_session.py#L83) · [`test_hy_mt.py:60`](../../engine/tests/test_hy_mt.py#L60) |
| Ownership | Lease độc quyền lạnh chỉ unload một lần. Cờ daemon do app quản lý chưa đủ cấp quyền. Daemon dùng chung, model resident từ trước và alias đổi sau commit đi theo TTL. Lỗi release giữ exception pause gốc. [`test_hymt_session.py:90`](../../engine/tests/test_hymt_session.py#L90) · [`test_hymt_session.py:108`](../../engine/tests/test_hymt_session.py#L108) · [`test_hymt_session.py:159`](../../engine/tests/test_hymt_session.py#L159) |
| Identity và lỗi backend | Đổi digest, alias hoặc thế hệ listener giữa đợt làm candidate dừng trước ghi. Thiếu model/digest, timeout, từ chối kết nối, JSON lỗi, OOM và GPU không xác minh được có ca riêng. CPU/AUTO giữ cách thiết lập options. [`test_hymt_session.py:132`](../../engine/tests/test_hymt_session.py#L132) · [`test_hymt_session.py:166`](../../engine/tests/test_hymt_session.py#L166) · [`test_hymt_session.py:178`](../../engine/tests/test_hymt_session.py#L178) |
| F13 và nội dung | Manual translation, take đã xác nhận và warning unresolved tồn tại khi có phiên scope. Revision đổi sau khi gửi khiến callback từ chối candidate dù model hợp lệ. Phản hồi thiếu vẫn là receipt chẩn đoán. [`test_hymt_session.py:249`](../../engine/tests/test_hymt_session.py#L249) · [`test_hymt_session.py:290`](../../engine/tests/test_hymt_session.py#L290) · [`test_phase0_integrity.py`](../../engine/tests/test_phase0_integrity.py) |
| Pause, resume và checkpoint | Sau một cue durable, close và mở lại phiên; chỉ cue còn thiếu gửi AI. Fixture timeout/cancel kiểm 0 commit và 0 unload nếu server có thể còn chạy. Test hồi quy cũ kiểm cancel sau response, candidate tới muộn và receipt. [`test_hymt_session.py:218`](../../engine/tests/test_hymt_session.py#L218) · [`test_hymt_session.py:327`](../../engine/tests/test_hymt_session.py#L327) · [`test_phase0_integrity.py`](../../engine/tests/test_phase0_integrity.py) |
| Handoff Whisper, TTS và rollback | Stage mock nhận dạng → Whisper close → Hy‑MT chat và release → vào TTS. Benchmark live so marker và `/api/ps`. Ca rollback reopen giữ receipt và dùng lại bản dịch. Toàn suite vẫn chạy kiểm tra Whisper Phase 1A. [`test_hymt_session.py:346`](../../engine/tests/test_hymt_session.py#L346) · [`test_hymt_session.py:358`](../../engine/tests/test_hymt_session.py#L358) · [`test_whisper_session.py`](../../engine/tests/test_whisper_session.py) |

Live benchmark là lệnh opt-in chạy trên daemon Ollama riêng. Unit test kiểm lỗi, quyền và tình huống restart bằng fixture điều khiển. [Kết quả A/B](PHASE_1B_BENCHMARK_RESULTS.md)

## Các bộ test đã chạy

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| Python toàn bộ | PASS | **570 test, 565 PASS, 0 FAIL/ERROR, 0 expected failures**. Gồm **19 ca mới**, test F13 và test Phase 1A. Ca lookup identity với `StageRunner` độc lập đã được sửa và đạt ở bản cuối. [Log cuối](../../.verification/phase1b-python-final.log) · [`StageRunner.current_translation_identity:64`](../../engine/dubbing/stages.py#L64) |
| Test cần fixture live hoặc link đặc biệt của host | SKIPPED | **5** gồm 2 ca live E2E mặc định thiếu fixture EN/ZH và 3 ca symlink/hardlink do host giới hạn. [Log cuối](../../.verification/phase1b-python-final.log) |
| Frontend Node toàn bộ | PASS | **241/241**. [Log Node](../../.verification/phase1b-ui.log) |
| Handoff live và rollback | PASS | Whisper đóng trước chat. Đường độc quyền rời `/api/ps` với 0 model sau pha. Rollback 10 cue giữ đúng 10 request/commit. Shared TTL đo từ trạng thái resident về danh sách rỗng. [Handoff](../../.verification/phase1b-hy-mt/compare/handoff-1-B/summary.json) · [Rollback](../../.verification/phase1b-hy-mt/compare/repair-medium-1-C/summary.json) · [TTL](../../.verification/phase1b-hy-mt/quality/repair-medium-1-S/summary.json) |
| Nghiệm thu chất lượng tên riêng warm | FAIL | 5 cặp 10 cue có cùng payload ở cue 9. A giữ Lin, B trả Lý trong cả 5 lượt. [Đối chiếu](../../.verification/phase1b-hy-mt/quality/parity-summary.json) |
| Quyền loopback của sandbox mặc định | BLOCKED | Các lượt live đã dùng quyền riêng cho daemon cô lập. Trạng thái này thuộc quyền socket mặc định. [Gate Phase 1B.0](HYMT_SESSION_DESIGN.md#cổng-1b0) |
| Restart/đổi digest bằng daemon thật và stress OOM vật lý | NOT_RUN | Các ca restart, đổi digest, invalid response, timeout, CUDA không sẵn có và OOM được kiểm soát bằng fixture. |

SHA-256 manifest dự án thật trước/sau là `95e4eb3b04c4b91e026cb0da69cf613b45419e428abdfbe5f4d3cbe8f9295ec7`. Đối chiếu source tree với snapshot trước Phase 1B xác nhận `hy_mt.py`, chuẩn bị nguồn, Whisper Phase 1A, thuật toán source repair, shortening và vòng đời VieNeu giữ logic trước đó. [Phạm vi triển khai](PHASE_1B_IMPLEMENTATION_REPORT.md#file-đã-thay-đổi)
