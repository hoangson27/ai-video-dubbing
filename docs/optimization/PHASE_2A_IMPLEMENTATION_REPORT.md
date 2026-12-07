# Phase 2A — Tối ưu voice journal ở lượt kiểm WAV

Áp dụng phương án B, tối ưu tại điểm gọi hiện có. Gate 2A.0 đã xác minh 92 trong 128 append D0 có thể bỏ sau khi đối chiếu toàn bộ voice state và checkpoint. A dành phần lớn thời gian journal cho mở tệp và snapshot compaction. Fsync riêng chỉ chiếm 0,136 giây median trong 5,360 giây append inclusive. [Phép đo và trace](PHASE_2A_BENCHMARK_RESULTS.md)

## Luồng cũ và luồng có tối ưu

| Vấn đề | Luồng cũ | Lý do cần tối ưu | Phương án đã áp dụng |
|---|---|---|---|
| WAV đã chọn còn hợp lệ | `StageRunner.stage_synthesize()` xác minh WAV, đo lại và gọi `Jobs.save_segment_progress()` theo cue. | Append tạo record, mở journal, kiểm tail, ghi, flush và fsync dù snapshot hoàn chỉnh có đủ dữ liệu. | Nếu snapshot chứng minh đầy đủ state và cue giữ nguyên mọi trường voice, giữ validation và progress, bỏ append. |
| WAV hợp lệ nhưng state mới | Preflight và đo audio có thể cập nhật assessment, measurement hoặc take. | Trạng thái mới phải đến được replay trước progress event. | Khi có delta, miss hoặc không đủ chứng cứ, ghi theo đường cũ. Sau delta đầu tiên, tiếp tục ghi tiến độ của lượt mới cho phần còn lại. |
| Snapshot compaction | Mỗi 50 append đã commit gọi `Jobs.save()`. | D0 phát sinh thêm hai lần lưu manifest do ghi voice journal theo từng cue. | Giữ ngưỡng 50. Khi D0 chỉ còn 36 append thì không tạo compaction nội bộ. |

[Synthesize](../../engine/dubbing/stages.py#L636) · [Append](../../engine/dubbing/jobs.py#L315) · [Atomic snapshot](../../engine/dubbing/jobs.py#L297)

`Engine.working()` → `Jobs.recover()` và lưu snapshot đầu request → `StageRunner.stage_synthesize()` → `preflight_speech()` → xác minh selected WAV hoặc shared cache → `measure_segment_audio()` → so chứng cứ snapshot ở nhánh selected WAV hợp lệ → append khi cần → project/progress events → boundary pause/cancel → snapshot cuối request. `Jobs.load()` và `open_project()` tiếp tục replay journal hiện hành. Chứng cứ được đọc trong đường mutation dưới single writer hiện có. [Request](../../engine/dubbing/pipeline.py#L201) · [Lock](../../engine/dubbing/jobs.py#L110) · [Preflight](../../engine/dubbing/text_workflow.py#L27) · [Đo WAV](../../engine/dubbing/timing_workflow.py#L110) · [Progress](../../engine/dubbing/stages.py#L703) · [Replay](../../engine/dubbing/jobs.py#L413)

Điểm gọi production gồm `run_one()` khi stage chạy thực sự và `resolve_warnings()` ở trước alignment hoặc sau khi áp dụng trial. Cả hai vào cùng `stage_synthesize()`. Đường đã có receipt hợp lệ ở cấp stage tiếp tục có thể trả về từ `run_one()` trước lượt synthesize. [Entry point stage](../../engine/dubbing/stages.py#L253) · [Điểm gọi theo warning](../../engine/dubbing/warning_resolution.py#L339)

## Thay đổi thực tế

| Tệp | Hàm và phạm vi |
|---|---|
| `engine/dubbing/jobs.py` | `_voice_fields()` dùng chung danh sách field với record v1. `voice_validation_snapshot()` xác thực job ID, revision, generation, thứ tự cue, checkpoint hoàn chỉnh và sự vắng mặt của journal. `voice_checkpoint_matches()` so JSON cả kiểu và hiện diện trường. `save_segment_progress()`, `write_json()` và `_replay_voice()` thêm trace số. [`_voice_fields:25`](../../engine/dubbing/jobs.py#L25) · [`voice_validation_snapshot:366`](../../engine/dubbing/jobs.py#L366) · [`voice_checkpoint_matches:400`](../../engine/dubbing/jobs.py#L400) · [`write_json:34`](../../engine/dubbing/jobs.py#L34) |
| `engine/dubbing/stages.py` | `StageRunner.stage_synthesize()` dùng chứng cứ cho cue đã xác minh, phục hồi append cũ từ delta/miss đầu tiên và giữ nguyên thứ tự commit trước progress. [`stage_synthesize:636`](../../engine/dubbing/stages.py#L636) · [Nhánh quyết định tại 703](../../engine/dubbing/stages.py#L703) |
| `engine/tests/test_voice_journal_noop.py` | `VoiceJournalNoopTests` qua cache/WAV thật, có fault injection và tiến trình restart. [Các ca kiểm thử](../../engine/tests/test_voice_journal_noop.py#L20) |
| `scripts/benchmark-phase2a.py` | `worker()` chạy `Engine.working()` và stage thật, sau đó reopen. `campaign()` dựng scratch và lần lượt chạy A/B/C. [`worker:110`](../../scripts/benchmark-phase2a.py#L110) · [`campaign:264`](../../scripts/benchmark-phase2a.py#L264) |

Phần so sánh gồm ID cue và mọi `VOICE_FIELDS`, kể cả path, key, receipt measurement, duration, selected voice, spoken text, warning, manual revision và lịch sử take. WAV validation giữ nguyên kiểm signature và measurement, nên trường khớp ở manifest vẫn cần WAV hợp lệ trước skip. F13, Whisper, Hy-MT, VieNeu, planner, timeline và FFmpeg tiếp tục chạy qua đường có trước Phase 2A. [Thiết kế và durable state](VOICE_JOURNAL_NOOP_DESIGN.md) · [Hồi quy](PHASE_2A_REGRESSION_REPORT.md)

## Rollback và rủi ro còn lại

`AIVD_VOICE_JOURNAL_NOOP_SKIP=1` bật opt-in. Đặt `0` hoặc bỏ biến cho tiến trình kế tiếp để quay lại append theo cue. Rollback đã chạy trên bản sao D0 sau B và dùng lại 128 WAV, receipt và checkpoint bằng cùng snapshot/journal v1. Tối ưu phụ thuộc chất lượng chứng cứ của snapshot và vị trí delta đầu tiên. Request bắt đầu dở hay có journal còn sót, hoặc thay đổi ngay ở đầu pass, vẫn mang chi phí đường ghi cũ. Chi phí đọc và chuẩn hóa snapshot tăng theo số cue. [Selector](../../engine/dubbing/stages.py#L647) · [Kết quả rollback](PHASE_2A_BENCHMARK_RESULTS.md)

Crash tests kiểm tiến trình Windows và lỗi I/O giả lập. Mức durable của snapshot vẫn theo `write_json()`, đóng candidate rồi atomic replace. Giữ fsync cho từng append cần thiết. [Atomic replace](../../engine/dubbing/jobs.py#L34) · [Flush và fsync](../../engine/dubbing/jobs.py#L353) · [Ma trận lỗi](PHASE_2A_REGRESSION_REPORT.md)

## Phạm vi đề xuất cho Phase 2B

Ưu tiên đo `Jobs.view()` theo input identity của timeline. B có 35,202 giây project views với 133 lượt full planner trên 1.300 cue, trong đó planner chiếm 9,407 giây. Đo tiếp 256 lời gọi `measure_audio()` trong D0, gồm kiểm receipt WAV và measurement kế tiếp, theo artifact identity, signature, mutability và ranh giới request. Controlled overflow hiện có bốn lượt `align.warning_collection` và 30 lượt planner. Nối trace với mỗi vòng trial để xác định đầu vào đã đổi hay chưa. Chỉ đề xuất cache hoặc bỏ lượt gọi sau khi chứng minh validation, planner và warning vẫn tương đương. [Measurement](../../engine/dubbing/speech_timing.py#L29) · [Project view](../../engine/dubbing/jobs.py#L558) · [Full planner](../../engine/dubbing/speech_timing.py#L237) · [Warning collection](../../engine/dubbing/warning_resolution.py#L34)
