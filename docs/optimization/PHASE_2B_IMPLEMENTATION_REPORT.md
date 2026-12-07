# Phase 2B — Giảm tính toán lặp trong project view

Giữ kiến trúc B. Phase 2B.0 tách thời gian dựng project view khỏi full planner, đo WAV, warning collection và encode JSON. Lặp preview được xác minh trước khi đổi runtime. Phase 2B.1 reuse hai thành phần thuần trong phạm vi một request. Phase 2B.2 đối chiếu với full reference, kiểm fixture thay đổi thật và chạy hồi quy. [Profiling và benchmark](PHASE_2B_BENCHMARK_RESULTS.md) · [ADR và dependency matrix](ALIGNMENT_MEASUREMENT_REUSE_DESIGN.md)

| Vấn đề | Luồng hiện tại trước sửa | Lý do cần tối ưu | Phương án |
|---|---|---|---|
| Full preview planner lặp | `Jobs.view()` dựng timing view mỗi event, kể cả khi chỉ tiến độ đổi. | 132/133 đầu vào planner trùng trên 1.300 cue. | Một entry cho raw preview plan theo dependency. Chiếu timing receipts và trạng thái sau lookup. |
| Assessment mỗi cue lặp | Mỗi event chiếu lại speech assessment trên toàn project. | 171.600 assessment trùng trên 1.300 cue. | Memo per-cue cho assessment view đủ chứng cứ, trả bản sao độc lập. |
| Đo WAV gọi hai lần | Validation và lưu measurement đều gọi `measure_audio()`. | D0 có 128 scan thật và 128 hit có stat/resolve. | KEEP cơ chế hiện có. |
| Warning và candidate | Đọc hiện trạng warning, thử candidate theo budget, đo WAV, gọi planner. | Planner lặp trên controlled overflow nhỏ về wall. | KEEP evaluation và ranh giới kiểm candidate. |

[View](../../engine/dubbing/jobs.py#L558) · [D0 WAV](../../engine/dubbing/stages.py#L655) · [Warning collection](../../engine/dubbing/warning_resolution.py#L34)

## Call graph

1. CLI lock → `Engine.working()` mở scope → preflight/stage → `Jobs.view()` từ snapshot/event và progress cadence hiện có. View deepcopy và chiếu trạng thái động như trước. [CLI](../../engine/dubbing/__main__.py#L70) · [Scope](../../engine/dubbing/pipeline.py#L201) · [Synthesize events](../../engine/dubbing/stages.py#L712)
2. `project_timing_view()` cập nhật stale override, bỏ evidence nếu thiếu selected path → `assess_project_timing()` → `_preview_plan()` → `build_plan()` khi miss/rollback → chiếu saved timing receipt và nhóm hiện tại. [Timing view](../../engine/dubbing/timing_workflow.py#L46) · [Preview và receipt](../../engine/dubbing/speech_timing.py#L350)
3. `assess_rows(project_view=True)` → `speech_rows()` khi scope và cue đủ điều kiện → `assess_text()` khi miss/bypass → gắn assessment vào view và tính review count. [Assessment](../../engine/dubbing/text_workflow.py#L9) · [Speech memo](../../engine/dubbing/projection_reuse.py#L45) · [View projection](../../engine/dubbing/jobs.py#L584)
4. Warning/trial, final alignment, và export giữ đường đo thực. `alignment_current(verify_files=True)` xác minh selected unit và dubbed WAV. [Trial evaluation](../../engine/dubbing/warning_resolution.py#L257) · [Alignment](../../engine/dubbing/timing_workflow.py#L244) · [Verification](../../engine/dubbing/timing_workflow.py#L117)

Các caller đọc project như open, migrate và list vẫn chiếu từ snapshot hoặc journal replay. Listing có nhánh summary và scope đúng project là điều kiện cache, nên không chia sẻ kết quả theo danh sách. Path resolution, normalize presentation, log, review count, text-profile windows và event encode tiếp tục diễn ra theo request hiện tại. [Dispatch](../../engine/dubbing/pipeline.py#L364) · [Summary](../../engine/dubbing/jobs.py#L451) · [List](../../engine/dubbing/jobs.py#L606) · [Encode](../../engine/dubbing/__main__.py#L20)

## Tệp thay đổi

| Tệp | Thay đổi |
|---|---|
| `projection_reuse.py` | Scope một job, memo giới hạn và kiểm điều kiện speech assessment. [Scope](../../engine/dubbing/projection_reuse.py#L20) |
| `speech_timing.py` | Chia sẻ `_timing_options()`, cache raw preview ở `_preview_plan()`, chạy reference khi miss, rồi đối chiếu timing receipt hiện tại. [Preview](../../engine/dubbing/speech_timing.py#L350) |
| `pipeline.py`, `jobs.py`, `text_workflow.py` | Gắn scope theo `working()`, chỉ bật speech memo ở full project view. [Request](../../engine/dubbing/pipeline.py#L201) · [View](../../engine/dubbing/jobs.py#L584) · [Assessment](../../engine/dubbing/text_workflow.py#L9) |
| `perf_trace.py` | Gauge peak trong request bên cạnh counter/span hiện tại. [Maximum](../../engine/dubbing/perf_trace.py#L85) |
| `benchmark-phase2b.py`, `test_projection_reuse.py` | Đo A/B/C và kiểm parity, invalidation, ownership, scope, state động. [Benchmark](../../scripts/benchmark-phase2b.py) · [Tests](../../engine/tests/test_projection_reuse.py) |

## Rollback và rủi ro

Bật bằng `AIVD_ALIGNMENT_PLAN_REUSE=1` và `AIVD_PROJECT_SPEECH_VIEW_REUSE=1`. Đặt từng selector về `0` hoặc bỏ biến để dùng reference. Một project thay đổi timing liên tục có thể phát sinh chi phí key/copy với tỷ lệ hit thấp. Một phần chi phí project view vẫn thuộc deepcopy, serializing toàn event và chiếu dynamic state. [Selector](../../engine/dubbing/projection_reuse.py#L29) · [Bench](PHASE_2B_BENCHMARK_RESULTS.md)

| Gate | Kết luận |
|---|---|
| Baseline | **PASS** · Xác định call site, identity và output lặp từ runtime A. |
| Planner correctness | **PASS** · Full report, elastic output và selected WAV khớp reference. |
| Measurement correctness | **PASS** · D0 giữ 128 scan và 128 LRU hit. Các ca cache thay đổi vẫn đi qua validation thực. |
| Invalidation | **PASS** · Timing, order, voice/speed, receipt và take đổi được tính lại. Dynamic view tiếp tục dùng state hiện tại. |
| Performance | **PASS** trên fixture đại diện 1.300 cue. D0 và synthetic 128 ở dưới ngưỡng 10%. |
| Rollout readiness | **CONDITIONAL GO** cho hai opt-in khi workload có nhiều event cùng input. **KEEP** WAV measurement và warning workflow. |

[Hồi quy](PHASE_2B_REGRESSION_REPORT.md) · [Quyết định rollout](FINAL_DECISION.md#phase-2b--quyết-định-rollout)

## Phạm vi Phase 2C

Sau tối ưu, fixture 1.300 cue còn 16,447 s trong project view, 10,309 s manifest save và 4,600 s encode event. Cùng 133 project events chuyển khoảng 376 MB logic. Ưu tiên đo chi tiết phần copy, projection và serialization còn lại, theo trường dữ liệu thực sự đổi. Hai manifest save thuộc ranh giới request hiện có. Số liệu này chưa xác minh stage dư thừa hoặc một commit có thể bỏ. Nếu phép đo ở workload thực lớn cũng chỉ ra chi phí nằm ở view và event serialization, hoãn Phase 2C về pipeline execution và chỉ chuyển Phase 3 khi được duyệt. [Kết quả 1.300 cue](PHASE_2B_BENCHMARK_RESULTS.md)
