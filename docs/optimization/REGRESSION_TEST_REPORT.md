# Kết quả hồi quy Phase 0 và Phase 0.1

## Phase 0.1 — Kiểm tra bản sửa

| Bộ kiểm tra | Trạng thái | Kết quả |
|---|---|---|
| Python toàn bộ engine | PASS | **538 test, 533 PASS, 0 FAIL/ERROR, 5 SKIPPED, 0 expected failures**. Skip gồm 2 live test cần video test EN/ZH và 3 ca hardlink/symlink bị Windows giới hạn. [Log](../../.verification/phase01-python-verified.log) |
| Hai regression F13 | PASS | Chạy dưới dạng test thường. Giữ bản dịch hoặc nguồn tay, cờ manual và cảnh báo chưa xử lý. |
| F13 mở rộng, cache, receipt, pause/resume, cancel, reopen và trace parity | PASS | Suite kiểm tra lựa chọn mixed, candidate đến muộn, take đã xác nhận, resegment an toàn/không an toàn, commit và attempt còn bền sau pause/cancel. [Test F13](../../engine/tests/test_phase0_integrity.py) · [Source repair](../../engine/tests/test_source_repair.py) · [Trace parity](../../engine/tests/test_perf_trace.py) |
| Frontend Node | PASS | **241/241**, 0 lỗi, 0 skip. [Log](../../.verification/phase01-ui.log) |
| D1 output validation sau Phase 0.1 | PASS | Tạo fixture 300 s mới, chạy Whisper thật, import bản dịch fixture, chạy VieNeu/align/mux và re-export bằng `verify_packets=True`. FFprobe xác nhận nguồn và hai bản xuất có cùng 3.600 video packet với SHA-256 danh sách packet khớp. [Summary](../../.verification/p0-d1-cffhmrf6/summary.json) · [Packet validation](../../.verification/p0-d1-cffhmrf6/packet-validation.json) |
| Benchmark provider | PASS trong phạm vi fixture | Hy-MT live cô lập, Whisper CUDA ba cửa sổ, VieNeu ONNX nhiều pass. Đường loopback mặc định vẫn **BLOCKED**, lệnh Hy-MT đã được cấp quyền riêng và chạy thành công. [Baseline](BASELINE_RESULTS.md#baseline-bổ-sung-phase-01) |
| NVENC A/B, Rust, NSIS và live E2E với dịch thật | NOT_RUN | Có case/lệnh NVENC chuẩn bị cho Phase 3. Hai live test Python phụ thuộc dữ liệu ngoài của bộ test và được ghi trong SKIPPED. |

Manifest project thật có cùng SHA-256 trước/sau `95e4eb3b04c4b91e026cb0da69cf613b45419e428abdfbe5f4d3cbe8f9295ec7`. Mọi lệnh đo và kiểm thử có khả năng ghi đều hướng vào fixture trong `.verification`.

## Phase 0 — Kết quả lịch sử trước khi sửa F13

**Trạng thái khi kết thúc Phase 0 gốc: BLOCKED.** Hai lỗi ghi đè bản sửa tay đã tái hiện và sandbox giới hạn loopback trong lượt đó. [Quyết định và cổng Phase 1](FINAL_DECISION.md) · [Số liệu baseline](BASELINE_RESULTS.md)

## Files changed

| Phạm vi | File |
|---|---|
| Trace opt-in và entry point CLI | [perf_trace.py](../../engine/dubbing/perf_trace.py), [__main__.py](../../engine/dubbing/__main__.py) |
| Timer ASR/TTS/dịch và step | [providers.py](../../engine/dubbing/providers.py), [asr_chunks.py](../../engine/dubbing/asr_chunks.py), [source_repair.py](../../engine/dubbing/source_repair.py), [pipeline.py](../../engine/dubbing/pipeline.py), [stages.py](../../engine/dubbing/stages.py), [text_workflow.py](../../engine/dubbing/text_workflow.py) |
| Timer persist, warning, align và export | [jobs.py](../../engine/dubbing/jobs.py), [speech_timing.py](../../engine/dubbing/speech_timing.py), [timing_workflow.py](../../engine/dubbing/timing_workflow.py), [warning_resolution.py](../../engine/dubbing/warning_resolution.py), [elastic_timing.py](../../engine/dubbing/elastic_timing.py), [presentation_media.py](../../engine/dubbing/presentation_media.py) |
| Harness và test | [benchmark-phase0.py](../../scripts/benchmark-phase0.py), [test_perf_trace.py](../../engine/tests/test_perf_trace.py), [test_phase0_integrity.py](../../engine/tests/test_phase0_integrity.py) |
| Tài liệu Phase 0 | [FINAL_DECISION.md](FINAL_DECISION.md), [BASELINE_RESULTS.md](BASELINE_RESULTS.md), [PERFORMANCE_TRACE_SCHEMA.md](PERFORMANCE_TRACE_SCHEMA.md), báo cáo này, [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) và liên kết bổ sung trong [BENCHMARK_PLAN.md](BENCHMARK_PLAN.md) |

Trace chỉ đo luồng gọi hiện tại. Source preparation chỉ có timer ở entry point, với cùng FFmpeg filter và hành vi chọn nguồn. Prompt, models, đường IPC, native/UI và dependency manifest vẫn theo HEAD. Phần fixture và kết quả đo nằm trong `.verification`. Năm báo cáo audit đã có trước nhiệm vụ này, chỉ chỉnh roadmap và liên kết benchmark trong số đó.

## Tests added

| Ca | Trạng thái | Kết quả |
|---|---|---|
| Dịch bình thường với bản sửa tay còn generation warning | PASS | Giữ nguyên text, cờ manual và warning qua rerun. |
| Auto warning với bản dịch đã sửa tay | FAIL đã biết | Khi chạy nghiêm trên HEAD sạch, bản dịch tay bị thay bằng phản hồi fixture và cờ manual mất. Test bảo vệ hiện đánh dấu expected failure. |
| Nhận dạng lại vùng chứa cue source manual | FAIL đã biết | Khi chạy nghiêm trên HEAD sạch, mapping 1:1 thay text đã chỉnh. Test bảo vệ hiện đánh dấu expected failure. |
| Không ánh xạ được cue manual khi resegment | PASS | Báo unresolved và giữ ID, lời gốc, bản dịch. |
| Tự xử lý cảnh báo với take tay đã xác nhận | PASS | Với WAV/receipt đúng, giữ nguyên take, đường dẫn, trạng thái confirmed và bytes. |
| Pause/resume giữa nhiều cue cần sửa | PASS | Sau cue đầu đã commit, pause giữ cue 2; resume chỉ cần một yêu cầu dịch tiếp trong fixture. |
| Cancel/resume giữa nhiều cue cần sửa | PASS | Sau cancel, cue đã commit và bộ đếm attempt còn trên đĩa; resume dùng lại cue đó. |
| Trace giữ stdout contract, byte UTF-8 CRLF và không ghi nội dung | PASS | So bật/tắt trace trên CLI, payload xuất giữ nguyên và trace riêng chỉ chứa số. |
| Timer giữ ngoại lệ và giá trị trả về | PASS | Cả hai lần gọi đều được đếm, ngoại lệ gốc đi qua. |
| Đường dẫn trace giới hạn root và không overwrite | PASS | Từ chối đường dẫn thoát root/tương đối, giữ nguyên file tồn tại. |

## Tests executed

| Bộ kiểm tra | Trạng thái | Kết quả |
|---|---|---|
| Engine Python `unittest discover -s tests -v` | PASS với lỗi đã biết | **529 bài**, 522 đạt, 5 bỏ qua, 2 expected failures, 0 lỗi bất ngờ. Hai live tests và ba ca hardlink/symlink bị bỏ qua theo điều kiện môi trường. Thư mục tạm đã chuẩn hóa trong workspace. [Log cục bộ](../../.verification/phase0-python.log) |
| UI Node toàn bộ `tests/*.test.mjs` | PASS | **241/241** test. [Log cục bộ](../../.verification/phase0-ui.log) |
| Hai contract F13 chạy nghiêm trên bản trích `git archive 20b95c8 engine/dubbing` | FAIL | **2/2** tái hiện lỗi khi bỏ expected-failure trong lần chẩn đoán. Không áp dụng thay đổi lên HEAD thật. [Log cục bộ](../../.verification/phase0-head-strict.log) |
| D0 hard-sub/elastic, re-export bằng libx264 | PASS | Bản xuất mới trên scratch trùng SHA-256 với bản cũ trong cùng project. Hash manifest thật giữ nguyên. |
| D1 synthetic, ASR/TTS/align và re-export copy | PASS | Đủ pipeline với bản dịch import. Cả hai lần xuất giữ cùng danh sách hash 3.600 video packet. |
| Live Hy-MT cold/warm, repair và end-to-end có dịch thật | BLOCKED | Sandbox từ chối socket loopback. Không thay đổi daemon/model phục vụ người dùng. |
| Rust suite, PowerShell installer và xác minh NSIS | NOT_RUN | Lần này không đổi Rust/UI contract hoặc cấu hình installer. Giữ làm cổng khi thay IPC hoặc backend/packaging. |

## Correctness blocker và rủi ro

- F13 là blocker trước khi sửa orchestration cảnh báo. Đường tự sửa cần kiểm tra cờ manual và receipt trước apply, giữ candidate ở review nếu input revision đổi hoặc không có ánh xạ. Hai expected failure ngoài bộ thông thường phải trở thành PASS sau khi có bản sửa được duyệt.
- Xử lý replay journal dịch, fsync/replace và phục hồi sau mất điện là yêu cầu kiến trúc chưa được triển khai. Test lớp voice journal hiện có bảo vệ atomic replace, records dở/khóa file và snapshot compaction. Chúng chưa chứng minh durability khi ngắt điện cho journal mới.
- Số đo GPU là toàn thiết bị và cỡ mẫu hữu hạn. Chưa xác nhận cold/warm Hy-MT live, filter và encode riêng lẻ, process-tree RAM hoặc paint WebView. Output parity đã xác nhận trên fixture chọn lọc, chưa có corpus chất lượng đủ lớn để quyết định GPU/quantization mặc định.

**Điều kiện mở Phase 1** — Người dùng duyệt phạm vi phiên theo stage và phương án bảo vệ F13. Trước khi gom warning, xác nhận hai contract bị lỗi và các ca pause/resume/take tay đều đạt. Benchmark cùng input, model/digest, context và device. Rollback quay lại constructor/unload hiện tại và giữ checkpoints. Xem [FINAL_DECISION.md](FINAL_DECISION.md#phạm-vi-đề-xuất-cho-phase-1).
