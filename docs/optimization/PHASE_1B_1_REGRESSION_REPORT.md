# Phase 1B.1 — Kiểm thử hồi quy

## Phạm vi kiểm thử

| Contract | Ca kiểm thử |
|---|---|
| Tên riêng, shared daemon và rollback | Fixture giả lập backend có kết quả khác cho Doctor Lin khi runner đã có lịch sử. Hai nhánh giữ prompt và tham số suy luận, TTL lần lượt là `45s` và `10s`. Chỉ lease độc quyền nạp từ lạnh làm chu trình nạp/xả từng cue. Đây là test phạm vi policy. Chất lượng thật đo riêng bằng harness. [Test](../../engine/tests/test_hymt_session.py#L376) |
| Context và thứ tự commit | Ba cue dùng `2048 → 4096 → 2048`, giữ budget, source text nguyên và callback theo đúng thứ tự. [Test](../../engine/tests/test_hymt_session.py#L132) |
| Selector unset, `0` và `1` | Unset/0 đóng scope từng cue khi lease độc quyền. `1` chia scope giữa hai warning cue. Shared daemon cấm forced unload, kể cả có cờ app-managed hoặc model đã resident. [Test selector](../../engine/tests/test_hymt_session.py#L360) · [Test ownership](../../engine/tests/test_hymt_session.py#L108) |
| Checkpoint, cache, receipt, revision | Reopen dùng lại receipt hiện có và không gọi chat. Pause/resume tiếp tục cue chưa commit. Test identity chống alias/digest, restart và đổi device/settings trước commit. [Cache](../../engine/tests/test_hymt_session.py#L439) · [Resume](../../engine/tests/test_hymt_session.py#L341) · [Identity](../../engine/tests/test_hymt_session.py#L146) |
| F13 | Bản dịch tay, lời nguồn tay và take đã xác nhận được bảo vệ. Candidate tới muộn khi revision đổi không được commit. [Manual và take](../../engine/tests/test_hymt_session.py#L304) · [Revision](../../engine/tests/test_hymt_session.py#L325) · [Source repair](../../engine/tests/test_source_repair.py) |
| Cancel và Whisper handoff | Client cancel được xử lý tại ranh giới lưu, không được dùng làm bằng chứng inference server đã ngừng. Whisper đóng trước Hy-MT, Hy-MT đóng scope trước tổng hợp. [Cancel](../../engine/tests/test_hymt_session.py#L232) · [Handoff](../../engine/tests/test_hymt_session.py#L409) · [Phase 1A](../../engine/tests/test_whisper_session.py) |

Unit test suite dùng fake provider và fixture. Chất lượng warm/cold, canary runner và TTS CPU thật dùng harness opt-in, không yêu cầu mạng/GPU cho các unit test mới. Các bài live cũ không có đủ fixture gốc được ghi theo kết quả suite thay vì coi là đã chạy. Stress OOM vật lý, biến thể GPU khác, CUDA TTS và full overflow nhiều pass ở Phase 1C nằm ngoài kiểm tra live của pha này. [Harness](../../scripts/benchmark-phase1b1.py) · [Cổng Phase 1C](PHASE_1_READINESS.md#điều-kiện-mở-phase-1c)

## Kết quả thực thi

| Hạng mục | Trạng thái | Kết quả |
|---|---|---|
| Python toàn bộ | PASS | 572 test, **567 PASS, 5 SKIPPED, 0 FAIL/ERROR**, 410,779 s. Gồm hai ca mới, thêm nhánh unset vào test selector và giữ nguyên các assertion đã có về F13/Whisper. [Log xác minh](../../.verification/phase1b1-python-verified.log) |
| Ca môi trường | SKIPPED | Hai live E2E thiếu fixture EN/ZH, ba ca link hệ thống tệp bị host giới hạn. Các benchmark Hy-MT/VieNeu cô lập đã chạy riêng. [Log xác minh](../../.verification/phase1b1-python-verified.log) |
| Frontend Node | PASS | 241/241, không skipped. [Log](../../.verification/phase1b1-ui.log) |
| Daemon cô lập và rollback scope | PASS | Unset/`0` về scope theo cue, app không unload trên shared. Khôi phục cold ở daemon chung bằng selector là FAIL. [A/B policy](PHASE_1B_1_BENCHMARK_RESULTS.md#production-default-opt-in-và-rollback) |
| Canary runner | PASS | Thay batch ở cùng context tạo lại runner. Replay 2.048 xác nhận đủ token budget và vẫn có lỗi chất lượng. [Canary](HYMT_CONTEXT_STRATEGY.md#luồng-hiện-tại-và-tín-hiệu-reload) |
| VieNeu ONNX/CPU | PASS | Hai WAV hợp lệ, giữ ranh giới close giữa hai provider qua policy độc quyền và TTL. [Handoff](PHASE_1B_1_BENCHMARK_RESULTS.md#ownership-và-bàn-giao-vieneu-onnx-cpu) |
| Translation quality | FAIL | Tên riêng ở fixture 10 cue và nội dung thêm ở mixed-20 của candidate. Corpus 100 cue báo riêng lexical, nghĩa và lỗi baseline. [Chất lượng](HYMT_QUALITY_ROOT_CAUSE.md) |
| Giới hạn live | NOT_RUN | Stress OOM vật lý, restart giữa request với binary thật, CUDA TTS và overflow nhiều pass của Phase 1C. |

Lượt chạy trong thư mục tạm mặc định của sandbox Windows bộc lộ sáu lỗi liên quan tới cách đường dẫn gói `OpenAI.Codex` đổi hoa/thường khi resolve và khi fingerprint. Sáu ca đều đạt khi dùng `tempfile.tempdir` trỏ vào một thư mục tạm trong `.verification`. Suite xác minh dùng cùng test runner và thiết lập thư mục tạm này. Test tên riêng mới cũng được sửa để kiểm TTL `45s` và `10s` riêng trước khi đối chiếu payload suy luận. [Log ở thư mục tạm mặc định](../../.verification/phase1b1-python.log) · [Log suite xác minh](../../.verification/phase1b1-python-verified.log)

HEAD `20b95c84659e60bc65bb4890e35e3f47828e882a`. SHA-256 `project.json` thật trước và sau benchmark là `95e4eb3b04c4b91e026cb0da69cf613b45419e428abdfbe5f4d3cbe8f9295ec7`. Các thay đổi sản xuất của những pha trước vẫn nằm trong working tree. Phase 1B.1 không sửa runtime ứng dụng, project thật, thao tác xóa phụ đề nguồn hoặc options production.
