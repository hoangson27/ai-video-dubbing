# Quyết định sau audit và ranh giới Phase 0.1

**Phương án B — Targeted Optimization đã được phê duyệt về kiến trúc.** Phase 0 đo baseline và kiểm chứng; Phase 0.1 sửa F13 và bổ sung baseline thực tế. Từng thay đổi vòng đời model, orchestration, journal, IPC, encoder hoặc backend mặc định cần duyệt ở pha tiếp theo. [Báo cáo Phase 0.1](PHASE_0_1_REPORT.md)

## Đối chiếu với HEAD

HEAD khi bắt đầu là `20b95c84659e60bc65bb4890e35e3f47828e882a`, đúng commit audit. `git diff --stat 20b95c8 HEAD` rỗng. Năm tài liệu audit đã có trong working tree. Chúng được đọc cùng logic hiện tại ở provider, warning workflow, persistence và exporter. Các liên kết dòng trong audit cũ là bằng chứng của commit trước khi thêm instrumentation. [Audit](CODEBASE_AUDIT.md) · [So sánh phương án](OPTIMIZATION_DECISIONS.md) · [Kiến trúc đích](TARGET_ARCHITECTURE.md) · [Kế hoạch triển khai](IMPLEMENTATION_PLAN.md) · [Kế hoạch benchmark](BENCHMARK_PLAN.md)

Giữ Vue/Tauri/Python, một Python process mỗi request và một writer. Ollama là daemon riêng. Giữ manifest atomic, stage checkpoint, voice journal, cache, fingerprint, receipt, full alignment planner và stream copy. Kiến trúc đích dùng phiên model theo stage, translation journal và delta IPC theo job ID, revision, generation và sequence. SQLite, manager toàn máy, worker thường trú và DAG riêng vẫn hoãn. Các safety check, cổng chất lượng và artifact validation là điều kiện bắt buộc cho mọi pha.

## Dịch chính, sửa nhiều đoạn và quantization

Lượt log 128 cue gần nhất ghi tổng HTTP 98,547 s, gồm khoảng **4,040 s load**, **7,266 s prefill** và **85,597 s decode** theo bộ đếm Ollama. Decode chi phối lượt này. Một lượt khác có khoảng 43 s load đầu tiên và prefill rất chậm trong ba yêu cầu đầu. Dịch chính cần đo cold-start, first result, tổng thời gian đến cue cuối, throughput cue/s, tok/s và latency p50/p95 riêng. Dịch sửa nhiều đoạn cần thêm số lần nạp model, số lookup và thời gian giữ model trong mỗi đợt, cùng độ trễ đến từng commit. Không suy từ cold-start outlier rằng preload sẽ tăng throughput. [Bằng chứng lịch sử](CODEBASE_AUDIT.md#chi-tiết-bằng-chứng-định-lượng) · [Baseline Phase 0](BASELINE_RESULTS.md)

Giữ một cue mỗi prompt với policy ngữ cảnh và dịch lại hiện tại trong tối ưu phiên đầu tiên. Phiên chỉ gom các request mà logic hiện tại sẽ thực hiện, cùng thứ tự, context, receipt và ranh giới commit. Tencent hiện công bố **Q4_K_M** bên cạnh **Q8_0**. Đưa Q4_K_M vào benchmark riêng sau khi xác minh GGUF revision/SHA, runner hỗ trợ và được phê duyệt chuẩn bị artifact cô lập. Giữ model production Q8_0. So cùng prompt, seed, giới hạn context, input và GPU policy. Đo load/TTFT nếu harness hỗ trợ, prompt và decode tok/s, p95 per cue, cue/s toàn đợt, VRAM, tên, số, thuật ngữ, phủ định và tỷ lệ yêu cầu sửa. Một tệp GGUF nhỏ hơn chưa chứng minh nhanh hơn trên máy này. [Tệp model do Tencent công bố](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/tree/main) · [Tham số và metrics Ollama](https://docs.ollama.com/api/chat)

## Cổng correctness F13

Trên baseline gốc, auto warning gọi cùng `retranslate_segment` với thao tác thay bản dịch của người dùng. Source repair 1:1 có thể ghi qua `edit_source()` trên cue có `source_manual`. Phase 0.1 tách quyền đặt dữ liệu, kiểm tra manual flags, take và input revision trước apply. Cụm ASR xung đột ở lại review, trong khi cụm độc lập vẫn sửa được. Hai test F13 chạy PASS dưới dạng test thường. [Chi tiết bản sửa](F13_FIX_REPORT.md) · [Hồi quy](REGRESSION_TEST_REPORT.md)

Mọi thay đổi orchestration sau này phải tiếp tục đi qua guard F13 và các checkpoint hiện có. Các test pause/resume, resegment, candidate đến muộn và take đã xác nhận là điều kiện bắt buộc của bản thay đổi tiếp theo.

## Hợp đồng durability trước khi thiết kế journal dịch

Đã có một writer và voice journal dùng `fsync` cho append. Helper manifest hiện atomic replace và retry Windows khi file bị giữ. Đổi tên nguyên tử đảm bảo người đọc thấy một phiên bản file hoàn chỉnh, còn độ bền qua mất điện cần điều kiện riêng. Phase 0 chưa viết journal dịch, chưa thay semantics của manifest. [jobs.py](../../engine/dubbing/jobs.py) · [Kiến trúc đích](TARGET_ARCHITECTURE.md)

| Tình huống | Điều kiện bắt buộc của Phase 4 |
|---|---|
| Commit một phản hồi | Một record có schema, job ID, generation, revision, sequence tăng đơn điệu, identity/ràng buộc cue và kết quả. Ghi dưới lock, flush và hoàn tất ranh giới bền đã xác định trước khi báo commit cho UI. Write fail/disk full chưa xác nhận record và không chạy bước dựa trên record đó. |
| Replay và tail dở | Xác minh định dạng, ID, sequence, generation/revision. Replay đúng một lần theo seq đã áp dụng. Bỏ hoặc cắt phần đuôi chưa hoàn chỉnh chỉ tại lần ghi có lock. Record đầy đủ nhưng sai không bị bỏ im lặng. Trùng seq khác dữ liệu hoặc gap bất ngờ trả lỗi phục hồi có chẩn đoán. |
| Compaction và mất điện | Snapshot ghi seq cao nhất đã áp dụng bằng tệp tạm cùng volume. Đồng bộ dữ liệu, replace và xác minh cơ chế bền của metadata/thư mục trên NTFS. Windows atomic rename riêng lẻ không đủ. Nếu chưa chứng minh power-loss boundary, giữ journal cũ có thể phát lại. Rotate/delete chỉ sau khi snapshot bền và có thể mở lại. |
| Crash giữa replace và rotation | Snapshot mới cùng journal cũ replay bằng generation/seq, bỏ record đã áp dụng. Snapshot cũ còn có journal phù hợp để replay. Giữ ít nhất một thế hệ có thể phục hồi qua quá trình chuyển. Tách fault injection kill-process và thử mất điện/volume, báo riêng từng mức đảm bảo. |
| Windows khóa file hoặc disk full | Giới hạn retry cho lỗi sharing phù hợp. Không tăng generation, dọn log hoặc báo thành công khi ghi/flush/replace thất bại. Giữ snapshot và journal có thể phục hồi, thử lại hoặc yêu cầu người dùng giải phóng dung lượng theo lỗi thực. |
| Mở bằng bản cũ và UI | Reader mới mở dự án JSON/cue cũ. Trước downgrade, flush snapshot và artifact tương thích từ journal có xác minh. Nếu chưa flush, giữ dự án và hướng phục hồi, tránh ghi bằng bản cũ. Delta đi sau durable commit, bảo vệ draft dirty và dùng snapshot khi gap. |

## Lifecycle và source preparation

Phase 1 cần owner theo stage/request, lazy init, identity tốt, đóng iterator trước unload, cleanup qua thành công/exception/cancel, fallback riêng cho lỗi CUDA không khả dụng và lỗi OOM. Đo VRAM/RSS bằng mẫu trước/sau và thời điểm cleanup. `unload_model` hoặc GC chỉ là sự kiện của code. Không dùng chúng làm bằng chứng VRAM đã rảnh. Vẫn chạy lần lượt các model nặng theo mặc định.

Source preparation có mẫu 691,6 s từ timestamp của file, tách khỏi đồng hồ chính. Giữ code xử lý nguồn, chỉ thêm timer quanh entry point hiện có. Báo cửa sổ E2E và in-scope riêng cho fixture có kết quả. Mở **research backlog độc lập** cho chi phí filter xóa chữ, phần chờ trước ASR và phương án hợp nhất render. Bất kỳ thay đổi luồng nhập nào đều cần một lượt duyệt khác. [Kế hoạch và thứ tự mới](IMPLEMENTATION_PLAN.md#thứ-tự-đã-cập-nhật-sau-final-review)

## Phạm vi đề xuất cho Phase 1

1. **Whisper GO** cho phiên ASR + source repair trong cùng request sau khi được duyệt. Baseline thật xác nhận ba cửa sổ nạp model ba lần. Giữ identity/decoder và dừng phiên trước pha cần VRAM tiếp theo.
2. **Hy-MT CONDITIONAL GO**. Daemon cô lập đã xác nhận cold/warm, dịch chính và bốn lượt warning tự động. Trước rollout, lặp benchmark có cue dài và đủ mẫu p95, đối chiếu quyền sở hữu/release trên daemon, giữ prompt/context và các checkpoint theo cue.
3. **VieNeu CONDITIONAL GO**. Baseline ONNX nhiều pass đã xác nhận init lặp và reuse trial thật. Đo thêm overflow với Hy-MT live và trial bị từ chối trước khi đổi scope VieNeu. CUDA TTS và NVENC A/B vẫn thuộc Phase 3.
4. Mỗi provider cần số load giảm, output và checkpoints tương thích, cancel/retry đúng, peak VRAM/RAM được đo và tỷ lệ OOM giữ trong ngưỡng hiện có. Rollback về cách tạo/release provider hiện tại, xử lý tiếp từ các cue và artifacts đã lưu. [Điều kiện chi tiết](PHASE_1_READINESS.md)

## Phase 2A — Quyết định rollout

**CONDITIONAL GO cho opt-in.** Đặt `AIVD_VOICE_JOURNAL_NOOP_SKIP=1` để bật. Đường mặc định tiếp tục append theo cue. Gate baseline, correctness, durability qua process crash/fault injection và performance đã đạt. D0 giảm median 39,55% với 92/92 append dư thừa được bỏ và đủ 128 WAV được kiểm. Rollback bằng `0` hoặc bỏ biến đã chạy trên chính bản sao đi qua tối ưu. Bằng chứng hiệu năng giới hạn trong lượt synthesize dùng lại WAV, và kiểm độ bền khi mất điện ở trạng thái NOT_RUN. Phương án kiến trúc B tiếp tục áp dụng. [Benchmark](PHASE_2A_BENCHMARK_RESULTS.md) · [Hồi quy](PHASE_2A_REGRESSION_REPORT.md)

## Phase 2B — Quyết định rollout

| Thành phần | Quyết định |
|---|---|
| Preview alignment planner | **CONDITIONAL GO** cùng speech memo trên workload nhiều cue. 132/133 execution được bỏ ở 1.300 cue. Planner-only giảm chi phí planner sau key/copy, wall giảm khoảng 8,1% so với median A trong một lượt thăm dò. |
| Speech projection trong full view | **CONDITIONAL GO** opt-in. Lượt B chính giảm speech projection từ 17,185 xuống 5,417 s trên 1.300 cue. Cue phụ thuộc manual WAV, override hoặc detector uncertain dùng reference. |
| Cache measurement bổ sung | **KEEP** validation và LRU hiện có. |
| Cache warning collection/candidate | **KEEP** workflow và full reference. |

Hai selector bật cùng nhau cho median 55,934 → 39,435 s trên 1.300 cue. D0 4,542 → 4,369 s, dưới ngưỡng 10%. Rollback chạy lại reference trên cùng project bằng hai selector `0`. Bằng chứng hiệu năng thuộc các request đã đo. Phase 2C cần bằng chứng mới về pipeline execution hoặc phép dựng view còn lặp, và quyết định Phase 3 theo phạm vi đã phê duyệt riêng. [Benchmark Phase 2B](PHASE_2B_BENCHMARK_RESULTS.md) · [ADR](ALIGNMENT_MEASUREMENT_REUSE_DESIGN.md) · [Hồi quy](PHASE_2B_REGRESSION_REPORT.md)

## Phase 3A — H.264 NVENC

**CONDITIONAL GO để xem xét opt-in ở Phase 5.** Bundled FFmpeg 9.0.2 đã encode thật trên RTX 3050. P3 CQ28 trên D0 1080×1920, hard subtitles và elastic, giảm median 130,978 → 68,334 giây qua ba cặp với size tăng 2,01%. VMAF giảm 0,266 trên 33 frame đo, đủ cổng chốt trước, và toàn bộ PTS cùng decoded audio hash khớp A/B. Fixture VFR xoay đạt quality gate với CQ26. [Benchmark](PHASE_3A_BENCHMARK_RESULTS.md)

Ưu tiên stream copy khi container và video stream tương thích. Đường render có thể thử NVENC cho nhóm đã đạt benchmark sau probe binary/driver, quality và resource handoff. Duy trì libx264 cho cấu hình ngoài nhóm hoặc fallback đã phân loại. 4K và NVENC khi Hy-MT còn resident **NOT_RUN**. Phase 3A bàn giao thiết kế, chưa xây encoder policy production. [Chiến lược và fallback](NVENC_ENCODING_STRATEGY.md)
