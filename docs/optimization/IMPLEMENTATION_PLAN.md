# Kế hoạch triển khai tối ưu theo thứ tự

## G. Implementation Roadmap

Phương án B đã được phê duyệt về định hướng. Phase 0 bổ sung trace và Phase 0.1 sửa F13, đo thêm provider và cập nhật cổng nghiệm thu. Các pha kế tiếp cần review và phê duyệt riêng. Bước xóa phụ đề lúc nhập là điều kiện cố định của fixture và mục research độc lập. Cột files affected là dự kiến cho lượt coding được duyệt tiếp theo.

### Thứ tự đã cập nhật sau final review

| Phase | Công việc | Điều kiện đi tiếp |
|---|---|---|
| 0 | Baseline và kiểm chứng correctness | Trace, harness và baseline gốc. [Baseline](BASELINE_RESULTS.md) |
| 0.1 | Sửa F13 và đo provider còn thiếu | Hai test F13 đã về test thường. Đã đo Whisper nhiều window, Hy-MT live cô lập, VieNeu ONNX nhiều pass. [Báo cáo Phase 0.1](PHASE_0_1_REPORT.md) · [Hồi quy](REGRESSION_TEST_REPORT.md) |
| 1A | Vòng đời Whisper theo pha ASR liền kề | Đã triển khai session theo request, giới hạn tới handoff sang dịch/giọng, có rollback. [Triển khai](PHASE_1A_IMPLEMENTATION_REPORT.md) · [Benchmark](PHASE_1A_BENCHMARK_RESULTS.md) |
| 1B | Vòng đời Hy-MT | Đã triển khai **opt-in**. **CONDITIONAL GO** cho thử nghiệm, giữ rollout mặc định theo từng lời gọi. Cổng chất lượng tên riêng và workload đổi context cần đánh giá riêng. [Báo cáo Phase 1B](PHASE_1B_IMPLEMENTATION_REPORT.md) · [Benchmark](PHASE_1B_BENCHMARK_RESULTS.md) |
| 1B.1 | Chất lượng Hy-MT, context runner và rollback | **NO GO** cho bật mặc định. Giữ opt-in để kiểm tra có review và giữ dynamic context. Rollback scope của warning trên daemon chung giữ chính sách TTL. [Quyết định Phase 1B.1](PHASE_1B_1_REPORT.md) |
| 1C | Vòng đời VieNeu | **CONDITIONAL GO cho opt-in CPU**. Controlled overflow giảm 34,6% và 3 → 1 init. Live đã kiểm trial được chọn/bị loại, rollback và tài nguyên. [Phase 1C](PHASE_1C_IMPLEMENTATION_REPORT.md) |
| 2 | Bỏ công việc lặp | Chờ duyệt. Trace D0 ghi 4,72 s append voice journal trong pass có 128 selected WAV hit. Ưu tiên xác minh khả năng bỏ lượt ghi lặp, giữ đầy đủ validation và recovery. [D0](PHASE_1C_BENCHMARK_RESULTS.md#chất-lượng-audio-và-d0) |
| 3 | Benchmark CUDA TTS và NVENC độc lập | Có GPU/runtime thử nghiệm được phê duyệt và cùng chất lượng đầu ra. |
| 4 | Translation journal và delta IPC | Thiết kế durability, replay, disk full, lock và downgrade đạt gate. |
| 5 | Tích hợp GPU vào production | Dựa trên kết quả Phase 3 cùng test đóng gói, fallback và output quality. |
| 6 | Tối ưu nâng cao theo profiling | Chỉ mở việc theo dữ liệu sau rollout. |

Các ưu tiên dưới đây mô tả tác động và phạm vi. Bảng phase mới quyết định thứ tự triển khai.

| Priority | Task | Files affected | Dependencies | Complexity | Expected benefit | Acceptance criteria |
|---|---|---|---|---|---|---|
| P0 | Chụp baseline và thêm instrumentation sau phê duyệt | `timing.py`, `pipeline.py`, `providers.py`, `stages.py`, `presentation_media.py`, `src-tauri/src/engine.rs`, benchmark harness | Fixture D0–D6, xác nhận binary/model, scratch | Vừa | Tách cold start, synth, alignment, encode, I/O và IPC | M0 đầy đủ. Timing tổng và stage có ranh giới ổn định, metadata đầy đủ, không ghi prompt/lời thoại vào trace mới. |
| P0 | Bảo vệ hồi quy của luồng hiện tại | `engine/tests/test_workflow.py`, `test_warning_resolution.py`, `test_hy_mt.py`, `test_voice_journal.py`, `test_timing_integration.py`, `test_presentation_media.py`, `tests/workflow.test.mjs` và test lỗi tương ứng | Baseline | Vừa | Phát hiện mất checkpoint, mốc sai hoặc thay đổi chất lượng trước khi phát hành | Test giữ ID/manual, khóa Windows, dừng model, VFR/rotation, elastic, output cũ, kết hợp sửa nhiều tùy chọn. Golden cases ghi từ bản trước tối ưu. |
| P1 | Dùng phiên Whisper cho ASR–repair và phiên VieNeu trong pha TTS | `pipeline.py`, `providers.py`, `asr_chunks.py`, `source_repair.py`, `stages.py`, `timing_workflow.py`, `warning_resolution.py` | P0 và test thiết bị | Vừa | Bớt model load giữa các vùng sửa và vòng candidate, bỏ lượt synth chỉ duyệt lại khi đã có receipt đủ | M1. Cùng decode settings, bỏ load ở cache hit, đo load/release, giảm count trong fixture nhiều vùng, giữ fallback và cache resume. |
| P1 | Gom dịch sửa, rà cảnh báo theo đợt và loại lượt dùng model thừa | `providers.py`, `text_workflow.py`, `project_edits.py`, `warning_resolution.py`, `speech_edits.py` | P0, scope phiên P1 | Vừa–cao | Bớt unload/tags/model reload, giữ công việc chỉ quanh lỗi cần sửa | M2/M5. Giữ prompt/context và checkpoint theo ID, manual song hành, bounded budget sau resume, WAV thử đạt vẫn là WAV đã chọn. |
| P1 | Journal dịch, materialize theo đợt, delta IPC và draft hòa giải theo ID | `jobs.py`, `stages.py`, `text_workflow.py`, `pipeline.py`, `__main__.py`, `src-tauri/src/engine.rs`, `src/App.vue`, `src/workflow.ts` | P0, định nghĩa journal/seq, test tương thích | Cao | Giảm ghi và xử lý snapshot tỷ lệ theo N, giảm IPC trên video nhiều cue | M3. Ra mắt journal và delta độc lập. Tách checkpoint bền khỏi throttle UI. So với snapshot baseline ở 2.696–10.000 cue. |
| P1 | Benchmark chọn CUDA TTS và NVENC, triển khai tùy chọn nếu đạt | `providers.py`, `stages.py`, `timing_workflow.py`, `presentation_media.py`, software setup/settings và test theo kết quả | P0 + test scope phiên. Asset CUDA được chuẩn bị ở môi trường thử khi được phê duyệt | Vừa–cao | Tăng tốc hai pha có bằng chứng tốn thời gian. Giữ bản mặc định dùng được trên Windows phổ thông | M4/M6/M7. Tách tùy chọn TTS/encoder và fallback. Giữ CPU default khi chưa đạt điều kiện rollout. |
| P2 | Xử lý gia tăng sâu hơn cho align/re-export, trực tiếp đọc lát PCM, thử ASR batch/precision hoặc HTTP connection reuse | `speech_timing.py`, `elastic_timing.py`, `alignment.py`, `presentation_media.py`, `asr_chunks.py`, `providers.py` theo bằng chứng | P0/P1, profiler xác nhận phần chi phối | Vừa–cao | Giảm quét và render lại ở workload dài hoặc sửa một cue | Có A/B, full plan đối chiếu, cùng quality gate. Bật từng thay đổi độc lập sau khi đo lợi E2E. |
| P3 | SQLite WAL, model manager toàn máy, worker thường trú, giao diện virtual scroll, song song nhiều model | Chỉ mở ADR nếu có số liệu mới | P1/P2 đã đạt trần hoặc có yêu cầu nhiều job/truy vấn khác | Cao | Chưa rõ trên workload hiện tại | Chỉ xem xét khi benchmark cho thấy điểm nghẽn kiến trúc còn lại và bản thiết kế tương thích chi phí phân phối. |

### Bàn giao cho coding agent sau khi được phê duyệt

1. **Chốt baseline và cổng hồi quy.** Dùng [benchmark plan](BENCHMARK_PLAN.md) với project scratch. Tách thời gian trong scope khỏi chuẩn bị nguồn. Chạy M0 và kiểm thử hiện có trước. Nếu thêm timer, giữ đồng hồ UI tương thích và lưu các timer con phía sau cờ đo độc lập. Đánh dấu cold/warm, nguồn dữ liệu và revision trong kết quả.
2. **Phase 1A đã triển khai `WhisperSession` bên dưới API `transcribe()`.** `ASRChunks.run` tiếp tục làm việc với model của lượt đó. Stage ASR và source repair mượn cùng phiên Engine tới bước chuyển provider. Mốc nghiệm thu, số liệu lặp, quyền sở hữu và rollback nằm trong báo cáo riêng. [Thiết kế](WHISPER_SESSION_DESIGN.md) · [Hồi quy](PHASE_1A_REGRESSION_REPORT.md)
3. **Gom đợt sửa và giảm lượt quét.** Tách việc xác định ID được phép sửa khỏi gọi model và commit. Dùng selection đã có để reuse một phiên. Giữ đúng ngữ cảnh từng ID và merge kết quả đã có theo thứ tự. Giới hạn số attempt, lưu trạng thái started/committed để nhận diện attempt bị ngắt. Dùng mismatch và receipt để chọn tập TTS thiếu. Khi chỉ kiểm tra WAV đã đủ, giữ phép xác minh nhưng tránh tạo lại hoặc ghi journal cho dòng không thay đổi. Tái sử dụng VieNeu trong cùng phase, đưa CUDA cleanup và fallback vào scope rõ. Dừng ở M2/M5.
4. **Benchmark backend độc lập.** Đo CUDA TTS từng batch size trên cùng preset, text và runtime rồi so với ONNX. Đo NVENC với cùng filter graph trên D0/D6. Tách kết quả đo khỏi việc đổi mặc định, ghi rõ runtime, receipt, chất lượng, VRAM và thiết bị thực tế. Dừng Phase 3 ở kết quả M4/M6 và quyết định có đủ căn cứ để tích hợp sau.
5. **Journal trước, delta sau.** Thêm journal reader/writer cho translate với generation/sequence phù hợp `Jobs.save`, fsync theo phản hồi, recover tail và merge. Test crash trước/sau từng điểm commit, dữ liệu cũ chỉ đọc và snapshot flush về định dạng cũ. Sau khi writer ổn mới đổi cadence materialize và publish. Thêm delta có version, Rust forward và UI reducer hợp nhất theo ID. Khi gap hoặc đổi tập ID thì gửi lại snapshot. Giữ draft dirty và đường fallback snapshot cho reader hiện hữu. Dừng ở M3.
6. **Chỉ tích hợp GPU production khi benchmark đạt.** Lưu thông tin backend thực tế để tách benchmark và các lượt ép thiết bị, giữ cache cũ có receipt hợp lệ. Kiểm tra khả năng encode ở lúc cần, fallback có giới hạn, thử installer trên máy CPU, máy GPU và resume khi thiếu tệp model. Dừng ở M7. Mỗi tùy chọn có kiểm tra rollback trước khi phối hợp đo E2E.
7. **Quyết định vòng sau dựa trên trace.** Chỉ mở P2 nếu profiler thấy đúng tác vụ còn nặng. Đối chiếu số đo trước khi thay chuẩn ASR, planner cục bộ, cache mix/video hoặc heuristic batching. Mỗi thử nghiệm thay đổi một yếu tố và có cờ tắt.

## I. Regression Risks

| Rủi ro | Tình huống gọi ra | Bảo vệ và kiểm thử |
|---|---|---|
| ASR accuracy và thời gian | Batched VAD, đổi precision hoặc đọc PCM trực tiếp làm đổi khung/word times | So WER/CER có ground truth, vùng chồng biên, loại clip và ngôn ngữ. Giữ repair detailed path và giới hạn cửa sổ. Truth fixture và mốc so sánh dùng cùng audio track. |
| Chất lượng dịch | Rút prompt hoặc chạy đồng thời làm thay đổi ngữ cảnh, số/tên/xưng hô hoặc ánh xạ ID | Giữ prompt identity và context policy. Kiểm tra thủ công theo bộ vàng tên/số/phủ định và lẫn lời hướng dẫn. Log ngay lỗi thiếu/duplicate ID, giữ bản sửa tay. |
| Chất lượng TTS | CUDA/batch sampling khác, câu dài bị rút hoặc mất giọng | Nghe mù, đo WAV và cờ normalizer drop cho nhiều preset, đo cả candidate. Dừng fallback riêng nếu ONNX/CUDA không cùng policy, xác nhận voice/timing ngay lúc commit. |
| A/V sync | Shift lan qua hàng xóm, elastic làm lệch phần hình, subtitle và tiếng gốc | Plan toàn timeline tham chiếu, time map dùng chung, assert frame amount/coverage, VFR/PTS và mốc nghe/nhìn. Tách tolerance fixture khỏi ước tính theo FPS trung bình. |
| Mất dữ liệu | Crash giữa fsync, cập nhật manifest và xoay journal | Fault injection ở mỗi ranh giới. Snapshot + sequence, journal thuộc generation, không xóa record chưa materialize. Bản thu và output immutable vẫn có thể mở lại. |
| Cache invalidation | Đổi model digest, codec, voice hoặc preset, backend thực khác device yêu cầu | Kiểm tra bảng dependency cho mọi edit, combo options và tamper WAV. Mọi reuse dựa trên identity + measurement. Quy tắc migration theo phiên bản, không vô hiệu hóa tất cả cache khi thay format view. |
| GPU OOM và RAM | Whisper, Ollama, TTS và encoder trùng nhau, cap batch không hợp clip | Theo dõi peak và tải nền, serialized GPU phases, xác nhận release, rollback cap. AUTO fallback theo lỗi nhận diện và không nuốt cancellation. |
| Race và event cũ | Chuyển project giữa các event, replay lặp sau pause, sửa row đang dirty | Một writer, ID/revision/sequence, test thứ tự trễ/duplicate/gap, snapshot resync, giữ draft và phát progress sau durable commit. |
| Dự án cũ | Phiên bản cũ đọc project mới có journal chưa gộp hoặc artifact mất hiệu lực | Đọc được job cũ và manifest không journal, flush tương thích trước rollback. Kiểm tra di chuyển thư mục dự án, reopen, import thủ công, kịch bản đổi cấu hình nhiều trường. |
| Windows installer | FFmpeg variant, PyTorch codec DLL, driver và quyền không tương thích | Đo tách bundle và optional runtime, hash/download integrity, NSIS x64 với user thường, WebView2 và môi trường CPU-only. NVENC failure chạy libx264 trong nhánh được phép. |

## J. Final Verdict

- **KEEP** — Kiến trúc Vue/Tauri/Python, một writer, quản lý tiến trình Windows, source và chuẩn bị phụ đề đầu vào, ASR/Hy-MT hiện dùng, ONNX/TTS CPU mặc định, voice journal, kiểm tra WAV/timeline, stream copy và lịch sử output. Các cache hiện hữu đã loại inference lặp cho nhiều thao tác sửa.
- **MODIFY** — Ranh giới model session, sửa nhiều cue theo đợt, kiểm tra cảnh báo theo phạm vi, gọi lại synth khi thực sự có đầu vào đổi, và phát trạng thái theo delta sau khi lưu.
- **ADD** — Instrumentation, journal dịch, sequence/resync UI, provenance backend mới khi cần và test fault injection. Không cần dependency mới cho phần trọng điểm.
- **REMOVE** — Sau test tương đương, bỏ ghi SRT/snapshot theo mỗi reply, bỏ redraw toàn bộ từ event dịch, bỏ unload giữa các segment cùng đợt và quét lại bước đã có receipt đủ. Giữ các kiểm tra thực sự bảo vệ dữ liệu và thời gian.
- **BENCHMARK FIRST** — CUDA TTS, NVENC, ASR batch/precision, HTTP keep-alive, preload, soft track, cache mix/video, vùng căn gia tăng và song song suy luận. Số đo hiện tại chưa xác nhận lợi ích toàn trình của các biến thể này.
- **DO NOT IMPLEMENT** — SQLite WAL, manager tập trung đa model, worker AI thường trú, prompt batch Hy-MT mặc định hoặc chạy đồng thời nhiều GPU model nặng ở cấu hình 6 GB. Mở lại ADR khi workload hoặc trace cho thấy nhu cầu cụ thể.

**Thứ tự chốt** — Phase 0 baseline và cổng hồi quy → Phase 1 vòng đời model → Phase 2 bỏ công việc lặp → Phase 3 benchmark CUDA TTS/NVENC → Phase 4 journal/delta → Phase 5 tích hợp GPU đạt chuẩn → Phase 6 tối ưu theo trace. Tách các bước thành thay đổi có rollback riêng. Bảo vệ F13 phải đạt trước khi đổi orchestration cảnh báo.

## Phase 2A — Voice journal ở lượt kiểm WAV đã lưu

Giữ phương án B. Gate 2A.0 xác nhận D0 có 92 trong 128 append dư thừa. Phase 2A.1 dùng manifest hoàn chỉnh để chứng minh cue đã durable, giữ kiểm WAV và checkpoint. Thử với `AIVD_VOICE_JOURNAL_NOOP_SKIP=1`, quay lại append theo cue bằng `0` hoặc bỏ biến. [Báo cáo triển khai](PHASE_2A_IMPLEMENTATION_REPORT.md) · [Benchmark A/B/C](PHASE_2A_BENCHMARK_RESULTS.md)

Phase 2B bắt đầu bằng trace audio measurement, full planner trong project view, warning collection và validation lặp theo input identity. Chỉ đánh giá phương án bỏ lượt gọi sau khi có đối chiếu đầu ra và recovery. [Phạm vi Phase 2B](PHASE_2A_IMPLEMENTATION_REPORT.md#phạm-vi-đề-xuất-cho-phase-2b)

## Phase 2B — Preview planner và speech assessment

Giữ full planner và WAV validation. Dùng cache giới hạn theo request cho preview và assessment text trong full project view. Hai selector độc lập là `AIVD_ALIGNMENT_PLAN_REUSE` và `AIVD_PROJECT_SPEECH_VIEW_REUSE`. [Điều kiện rollout](PHASE_2B_IMPLEMENTATION_REPORT.md) · [ADR](ALIGNMENT_MEASUREMENT_REUSE_DESIGN.md)

Phase 2C tạm hoãn vì trace chưa xác nhận stage execution dư thừa đáng kể. Full project view, manifest và payload IPC còn lại đưa vào phạm vi thiết kế Phase 4. [Benchmark Phase 2B](PHASE_2B_BENCHMARK_RESULTS.md)

## Phase 3A — Benchmark NVENC

Đo ứng viên H.264 trên cùng graph của renderer, với libx264 fast/CRF22 làm A. Giữ stream copy cho audio-only và sidecar phù hợp. Tích hợp encoder và fallback thuộc quyết định riêng của Phase 5 sau cổng chất lượng, sync, tài nguyên và tương thích binary. [Audit](PHASE_3A_REPORT.md) · [Kết quả](PHASE_3A_BENCHMARK_RESULTS.md) · [Thiết kế](NVENC_ENCODING_STRATEGY.md)
