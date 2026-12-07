# ADR Phase 2B — Reuse phép chiếu project

**Trạng thái** — Triển khai với hai selector opt-in. Giữ kiến trúc B.

## Quyết định

Giữ full planner làm reference. Trong `Engine.working()`, thử một entry cho preview planner và tối đa 4.096 assessment theo cue từ `Jobs.view()`. Chứng cứ thuộc một job và một request. Đường warning/trial, final alignment, export và WAV measurement tiếp tục đọc input hiện hành. Field UI vẫn được dựng ở mỗi lần phát event. [Scope](../../engine/dubbing/pipeline.py#L201) · [Cache](../../engine/dubbing/projection_reuse.py#L12) · [View](../../engine/dubbing/jobs.py#L558)

| Phương án | Chi phí và phạm vi |
|---|---|
| Gọi reference theo mỗi event | Đơn giản, nhưng lập lại cùng preview 132 lần ở fixture 1.300 cue. |
| Memo theo request cho phép tính thuần | Chỉ giữ kết quả khi toàn bộ dependency đủ. Có chi phí tạo key và bản sao. |
| Cache nguyên project view | Cần invalidate progress, stages, warning, revision, take, log và output history. Phạm vi rộng hơn phép đo. |
| Cache measurement mới | Lợi ích nhỏ vì nhiều lời gọi đã hit LRU hiện có. Bỏ một lần stat có thể làm mất lần kiểm file. |

[Bằng chứng profiling](PHASE_2B_BENCHMARK_RESULTS.md)

## Dependency matrix

| Phép tính | Trường đọc và invalidation | Trường tiếp tục đọc ở bước khác |
|---|---|---|
| Preview planner | `TIMING_VERSION`, duration, danh sách cue theo thứ tự, ID, group IDs, source start/end, text/translation/spoken/override, audio key, manual revision/cờ, voice, speed, profile, phát âm, target language, fit, auto warning scheduling, và toàn bộ measurement hoặc error theo cue. | Saved timing receipt được đối chiếu sau lookup. `audio_path` phải có để đưa measurement vào preview. Artifact validation ở TTS, align và export tiếp tục đọc file. |
| Assessment text thường trong full project view | Text, translation, timing, stale/review, ASR metadata và bốn advisory text, source/target language, profile/phát âm, normalizer version và receipt dùng lại. | Manual/pending take, approved override, kết quả language uncertain và normalizer chạy thực đều dùng reference. View vẫn cập nhật manual take status và review count. |
| Warning/Trial | Candidate WAV, measured frames và fingerprint, planner outcome, retry budget, manual protection và trạng thái warning hiện tại. | Giữ warning collection đầy đủ, candidate planner và validation trước quyết định. Phần timing preview lồng trong warning vẫn có thể đọc memo khi key trùng. |
| Final alignment/elastic | WAV revalidation, receipt, schedule, grouped cues, elastic flags, filter/export và A/V sync. | `build_plan()` reference và bước render thật. Elastic flag không nằm trong raw preview key vì planner preview không đọc nó. |

Player/render dùng timing mapping ở tầng elastic. Thay đổi file có cùng path phải đi qua validation thực ở các đường stage. Preview chỉ chiếu receipt đã lưu, theo hợp đồng của `assess_project_timing()`. [Timing dependencies](../../engine/dubbing/speech_timing.py#L75) · [Planner](../../engine/dubbing/speech_timing.py#L241) · [Projection và receipt](../../engine/dubbing/speech_timing.py#L377) · [Assess text](../../engine/dubbing/speech_quality.py#L106) · [Warning](../../engine/dubbing/warning_resolution.py#L34) · [Elastic mapping](../../engine/dubbing/elastic_timing.py#L52)

## Binding, ownership và rollback

- `projection_reuse.begin()/end()` dùng context token. Mỗi request hoặc nested scope có lifecycle riêng, cùng project ID vẫn bắt đầu lại ở request tiếp theo. Cache tự hết hiệu lực khi scope kết thúc, kể cả exception/pause/cancel.
- Preview dùng một input value key có kiểu dữ liệu, giữ thứ tự cue trước sort để bảo toàn tie. Key dùng chung projection `_speech_identity` và `_timing_options` với reference. Tối đa 5.000 cue cho một entry. Giá trị cache là snapshot JSON trong RAM đã đối chiếu round-trip. Caller nhận report riêng. Kết quả không thể round-trip qua JSON và exception dùng đường reference.
- Assessment dùng mỗi cue một entry. Key chứa kiểu, dữ liệu và receipt liên quan. Kết quả được copy sang cache và copy khi đọc lại. Bypass dữ liệu phụ thuộc manual audio và trạng thái language uncertain.
- Đặt `AIVD_ALIGNMENT_PLAN_REUSE=0` hoặc bỏ biến để gọi lại planner reference cho preview. Đặt `AIVD_PROJECT_SPEECH_VIEW_REUSE=0` hoặc bỏ biến để chiếu assessment theo cue như trước. Cache trong RAM nên rollback dùng chung snapshot, WAV, journal và receipt.

[Lifecycle và assessment](../../engine/dubbing/projection_reuse.py) · [Memo planner](../../engine/dubbing/speech_timing.py#L351) · [Rollout](PHASE_2B_IMPLEMENTATION_REPORT.md)

## Giới hạn

Mỗi cache giới hạn theo số entry/cue. Cỡ dữ liệu mỗi project phụ thuộc độ dài cue và receipt. Lượt warm nhiều cue có input ổn định đạt tỷ lệ reuse cao. Lượt edit thay đổi từng cue có thể luôn miss planner và chịu chi phí tạo key cộng round-trip. Hai selector cho phép định lượng và rollback từng đường.
