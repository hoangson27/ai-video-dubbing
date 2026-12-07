# Phase 2A — Benchmark voice journal

## Gate 2A.0

Chụp 40 file Python của working tree sau Phase 1C và bản sửa FFmpeg. A dùng bản sao đó với instrumentation số giống runtime B, giữ hành vi ghi cũ. Máy Windows, Python 3.11.9. Harness tạo bản sao riêng, khởi chạy `Engine.working()` và `stage_synthesize()`, chạy preflight WAV thật, giữ phát event và tuần tự serialize payload trong tiến trình đo. Synthetic miss dùng provider WAV giả để tách chi phí storage. Bản sao D0 lấy từ fixture Phase 0 đã lưu trong `.verification`, không lấy dữ liệu ghi mới từ project thật. [Snapshot](../../.verification/phase2a-baseline-engine/snapshot.json) · [Harness](../../scripts/benchmark-phase2a.py)

**PASS trước khi sửa policy ghi.** D0 kiểm 128 selected WAV, 0 inference, 128 append, trong đó 92 cue đầu có toàn bộ trường voice không đổi và tiến độ đã được bao phủ bởi snapshot ban đầu. Cue thứ 93 thay đổi `speech_quality`, cần append. 35 lượt sau thuộc tiến độ của lượt hiện tại, giữ theo contract. Synthetic warm 128 có 128/128 no-op đủ bằng chứng. Gate có một cache miss, receipt thiếu, shared WAV chọn mới, WAV bị sửa, take manual và pause/resume. [D0 gate](../../.verification/phase2a-voice-journal/gate/d0-128-1-A/summary.json) · [Synthetic gate](../../.verification/phase2a-voice-journal/gate/warm-128-1-A/summary.json)

### Ngưỡng đã chốt trước B

- Giảm tối thiểu 80% append thuộc nhóm đã xác minh no-op và giảm median D0 hơn `max(10% median A, 2×MAD A)`.
- Workload thay đổi thật giữ đủ commit và validation. Mức tăng wall chấp nhận `max(150 ms, 10% A, 2×MAD A)`. Với ca một mẫu, chỉ xem tín hiệu regression lớn và đối chiếu số lần validate/inference/commit.
- Peak RAM Python chấp nhận tăng tối đa `max(64 MiB, 10% peak A)`. Giữ cùng loại artifact, cache, thứ tự cue, progress events và một writer. Không suy ra tốc độ pipeline mới từ warm pass.

## D0 A/B/C

A là bản sao Phase 1C có instrumentation, B bật `AIVD_VOICE_JOURNAL_NOOP_SKIP=1`, C chạy code của B với selector `0`. A/B mỗi nhánh có năm lượt xen kẽ, một scratch mới mỗi lượt. C D0 chạy lại ngay trên bản sao đã chạy B và mở lại trong cùng worker, nhằm xác minh rollback trên project đã đi qua tối ưu. Giờ request ở đây bắt đầu trong worker trước `Engine.working()` và kết thúc sau lưu project, đóng session và sample RAM. Số 8,30 s của Phase 1C dùng harness khác. [Raw A/B/C](../../.verification/phase2a-voice-journal/compare) · [Harness](../../scripts/benchmark-phase2a.py#L202)

| Metric D0 | A | B | Improvement | Status |
|---|---:|---:|---:|---|
| Request median, giây | 11,073 | 6,694 | −39,55% | PASS |
| Request min–max, MAD, n | 10,643–11,285 · 0,159 · 5 | 6,636–6,882 · 0,058 · 5 | 4,379 s > ngưỡng 1,107 s | PASS |
| Synthesize pass, giây | 8,561 | 4,199 | −50,96% | PASS |
| Append đã commit | 128 | 36 | −92 | PASS |
| Append thuộc nhóm I được bỏ | 0/92 | 92/92 | 100% | PASS |
| Append cần thiết sau phân loại | 36 | 36 | Giữ đủ | PASS |
| Append inclusive, giây | 5,360 | 0,756 | −85,90% | PASS |
| Logical bytes attempted / written | 192.795 / 192.795 | 55.872 / 55.872 | −71,02% | PASS |
| Flush · count / giây | 128 / 0,0064 | 36 / 0,0017 | −92 lượt | PASS |
| Fsync · count / giây | 128 / 0,136 | 36 / 0,037 | −92 lượt | PASS |
| Journal encode / open / tail+write, giây | 0,008 / 1,078 / 0,013 | 0,002 / 0,292 / 0,004 | Giảm cả ba | PASS |
| Manifest save · count / giây | 4 / 4,458 | 2 / 1,852 | −2 lượt | PASS |
| Compaction · count / giây | 2 / 2,547 | 0 / 0 | −2 lượt | PASS |
| Snapshot proof / per-cue compare, giây | 0 / 0 | 0,581 / 0,009 | +0,590 s | PASS |
| Selected WAV validation / `audio.measurement` | 128 / 256 | 128 / 256 | Giữ đủ | PASS |
| `audio.measurement` · misses / hits / giây | 128 / 128 / 1,184 | 128 / 128 / 1,189 | +0,005 s | PASS |
| TTS model init / inference | 0 / 0 | 0 / 0 | Giữ nguyên | PASS |
| Peak working set Python, MiB | 137,3 | 138,1 | +0,8 MiB | PASS |
| Project view median · count / giây | 18 / 1,756 | 16 / 1,565 | −0,191 s | PASS |
| Full planner · count / giây | 18 / 0,228 | 16 / 0,189 | −0,039 s | PASS |
| Encode JSON event, giây | 0,346 | 0,294 | −0,052 s | PASS |
| Project event bytes / progress bytes | 22.693.414 / 17.068 | 20.171.922 / 17.068 | Giảm project event theo nhịp thời gian | PASS |
| Reopen, giây | 1,214 | 1,200 | −0,014 s | PASS |

B giữ nguyên 128 progress events và 15.336.960 audio frames. Tất cả WAV đã chọn, WAV key và receipt đo khớp qua cả 5 cặp. Cue 93 có khóa `speech_quality` khác giữa các thư mục scratch. Hai khóa tái tạo đúng từ cùng override với proposal receipt resolve tại thư mục tương ứng. Các field voice còn lại khớp. D0 gọi `measure_audio()` trực tiếp để kiểm selected WAV, rồi gọi lại khi cập nhật measurement, nên thời gian scan đã nằm trong `audio.measurement`. Span `tts.cache_validation` đo shared cache. Median preflight A/B 0,256/0,273 s. [So sánh WAV](../../.verification/phase2a-d0-parity.log) · [`assess_text:106`](../../engine/dubbing/speech_quality.py#L106) · [`stage_synthesize:655`](../../engine/dubbing/stages.py#L655)

Span append gồm compaction, và compaction gồm manifest save. Số nanosecond của các span lồng chỉ dùng truy nguyên. Trong lần gate có instrumentation, total append 5,294 s và compaction 2,537 s. Median A/B không ghi nhận Windows sharing retry. Logical bytes chỉ đo lớp Python. [Schema trace](PERFORMANCE_TRACE_SCHEMA.md#metric-voice-journal-phase-2a)

Rollback C D0 ghi đủ 128 record, 128 fsync, và bỏ 0 append sau khi bật lại đường cũ trên project vừa tối ưu. C kiểm lại toàn bộ 128 WAV với 0 model init/inference. [C trong lượt B đầu](../../.verification/phase2a-voice-journal/compare/d0-128-1-B/summary.json)

## Phân loại append

| Nhóm | Bằng chứng từ fixture và hồi quy | Chính sách |
|---|---|---|
| A · WAV mới | Một miss hoặc WAV bị sửa gọi provider fixture một lần và tạo WAV thật. | Ghi. |
| B · Cache hit chưa có durable state ở cue | Shared cache đã có receipt, cue chưa có selected WAV. | Copy artifact vào project và ghi selected take. |
| C · Assessment/receipt thay đổi | D0 cue 93 cập nhật `speech_quality` dù 128 WAV còn nguyên. | Ghi. |
| D · Measurement hoặc duration đổi | Fixture xóa receipt đo, bước đo khôi phục receipt. | Ghi. |
| E · Selected take đổi | Hồi quy thay path với WAV cùng bytes và xác nhận reopen thấy take mới trước progress. | Ghi. |
| F · Manual hoặc revision | Manual take đã xác nhận giữ lịch sử. Revision lệch hoặc voice fields lệch buộc fallback. | Ghi khi state đổi hoặc binding sai. |
| G · Recovery materialization | Reopen với journal hợp lệ, sau đó snapshot gộp checkpoint. | Giữ recovery và save hiện hành. |
| H · Checkpoint | 35 cue D0 sau cue 93. Resume từ `completed=1` dùng append cũ. | Giữ record tiến độ. |
| I · Đã durable và đồng nhất | 92 cue D0, 128 cue synthetic warm và các confirmed manual bất biến. | Đủ điều kiện skip. |
| J · Thiếu chứng cứ | Journal có sẵn, snapshot thiếu hoặc record không khớp generation. | Giữ append hoặc lỗi hiện hành. |

Một cue có thể đồng thời thuộc nhiều nhóm thay đổi. D0 chỉ có I, C và H trong gate. Lượt phân loại chi tiết trên runtime A lưu thứ tự append, nhóm và tên field đổi, xác nhận ordinal 93 chỉ đổi `speech_quality`. Lượt này chạy cùng hồi quy nên dùng cho số lượng và phân loại. [Baseline theo workload](../../.verification/phase2a-voice-journal/gate) · [Phân loại từng append](../../.verification/phase2a-voice-journal/detailed-classification/d0-128-1-A/summary.json) · [Các cutpoint và hồi quy](PHASE_2A_REGRESSION_REPORT.md)

## Fixture ngắn và recovery

Thời gian tính bằng giây. A/B mỗi nhánh `n=5`. C `n=1` dùng runtime B với `0` trên một scratch sẵn dữ liệu ban đầu. Mỗi ô A/B ghi median, khoảng min–max, MAD. Output contract gồm mỗi WAV SHA-256, cache key, voice fields và receipt dạng portable. Các cặp synthetic qualified đều khớp hợp đồng này và tiến độ cuối. Số liệu ở đây dùng model directory tường minh để cùng cache key giữa các nhánh. [Raw qualified](../../.verification/phase2a-voice-journal/qualified-synthetics)

| Workload | A | B | C | Append A/B/C | Inference fixture A/B/C |
|---|---|---|---:|---:|---:|
| Warm 128 | 4,683 [4,619–4,772], 0,035 | 1,282 [1,280–1,287], 0,002 | — | 128/0/— | 0/0/— |
| Một cache miss | 0,336 [0,327–0,349], 0,008 | 0,280 [0,274–0,292], 0,003 | 0,332 | 12/6/12 | 1/1/1 |
| Thiếu receipt measurement | 0,312 [0,303–0,318], 0,006 | 0,254 [0,248–0,262], 0,005 | 0,312 | 12/6/12 | 0/0/0 |
| Chọn take từ shared WAV | 0,322 [0,315–0,336], 0,007 | 0,272 [0,265–0,304], 0,007 | 0,311 | 12/6/12 | 0/0/0 |
| WAV bị sửa | 0,335 [0,331–0,342], 0,002 | 0,282 [0,274–0,290], 0,002 | 0,329 | 12/6/12 | 1/1/1 |
| Confirmed manual | 0,315 [0,312–0,319], 0,003 | 0,176 [0,173–0,178], 0,002 | 0,331 | 12/0/12 | 0/0/0 |
| Pause sau cue 1 | 0,120 [0,119–0,123], 0,001 | 0,151 [0,149–0,158], 0,002 | 0,121 | 1/0/1 | 0/0/0 |
| Resume từ cue đã pause | 0,298 [0,296–0,303], 0,001 | 0,312 [0,305–0,324], 0,001 | 0,299 | 12/12/12 | 0/0/0 |

Các ca có delta ở giữa giữ một commit thay đổi và năm commit checkpoint. Resume bắt đầu từ `completed=1`, dùng append cũ ở cả ba nhánh. Pause tăng 31 ms, resume tăng 14 ms, đều trong dung sai 150 ms. Warm 128 kiểm 128 WAV và 256 lượt đo trong cả hai nhánh. Reopen kiểm cache warm 128 mất median 0,606/0,276 s. [Trace chi tiết một miss](../../.verification/phase2a-voice-journal/qualified-synthetics/one-miss-12-1-B/summary.json) · [Pause và resume](../../.verification/phase2a-voice-journal/qualified-synthetics/resume-12-1-B/summary.json)

Replay với một journal record chưa gộp tốn 0,035/0,030/0,033 s wall trên A/B/C (`n=1`), trong đó có đọc cả manifest. Mọi nhánh đọc được warning mới, giữ nguyên tệp khi reopen và gộp được bằng snapshot kế tiếp. Materialization mất 0,032/0,030/0,033 s. [Replay B](../../.verification/phase2a-voice-journal/qualified-synthetics/replay-12-1-B/summary.json)

Controlled overflow VieNeu ONNX CPU chạy lại với opt-in Phase 1C và 2A. Phase 1C và 2A đều có một init, bốn infer và hai trial. Trial 138.240 frame bị loại, trial 49.920 frame được chọn và tái sử dụng đúng SHA-256 sau reopen. Reopen Phase 2A bỏ hai append, 0 init và 0 infer. Lượt kiểm tính tương đương này dùng phản hồi rút gọn cố định của harness, chạy cùng suite hồi quy nên không đưa wall-clock vào bảng A/B. [Trace trial](../../.verification/phase2a-vieneu-trial/trial/summary.json) · [SHA-256 trial](../../.verification/phase2a-trial-selection.log)

## Synthetic 1.300 cue

Ba cặp qualified lấy mẫu 2, 3, 4. Cặp pilot số 1 bị loại vì A dùng model directory mặc định dưới scratch, khiến cache key khác B. Cặp 2–4 đều dùng cùng model path tường minh, cùng starting checkpoint và output contract. [Mẫu 2–3](../../.verification/phase2a-voice-journal/scale-1300) · [Mẫu 4](../../.verification/phase2a-voice-journal/scale-1300-extra)

| Metric | A | B |
|---|---:|---:|
| Request median, giây | 256,318 | 62,351 |
| Min–max, MAD, n | 217,980–264,365 · 8,047 · 3 | 62,230–62,576 · 0,122 · 3 |
| Synthesize pass, giây | 242,700 | 48,599 |
| Append/flush/fsync | 1.300 / 1.300 / 1.300 | 0 / 0 / 0 |
| Append thuộc nhóm I được bỏ | 0 | 1.300 |
| Logical journal bytes written | 1.743.683 | 0 |
| Append inclusive, giây | 192,277 | 0 |
| Fsync · flush, giây | 1,332 · 0,062 | 0 · 0 |
| Manifest save · count / giây | 28 / 174,323 | 2 / 12,668 |
| Compaction · count / giây | 26 / 161,440 | 0 / 0 |
| Selected validation / measurement | 1.300 / 2.600 | 1.300 / 2.600 |
| Measurement, giây | 2,070 | 1,798 |
| Model init / inference | 0 / 0 | 0 / 0 |
| Peak Python working set, MiB | 79,3 | 83,3 |
| Project view · count / giây | 158 / 41,516 | 133 / 35,202 |
| Full planner · count / giây | 158 / 11,191 | 133 / 9,407 |
| CLI encode, giây | 6,489 | 5,256 |
| Reopen, giây | 6,044 | 5,995 |

**PASS.** Median request giảm 75,67%, giữ 1.300 progress events và output contract giống nhau trên 3/3 cặp. B còn 35,202 s trong project view, gồm 133 lượt full planner với tổng 9,407 s. Kiểm input identity của các lượt này là ưu tiên cho phép đo Phase 2B. Fixture 2.696 và 5.000 cue **NOT_RUN** do thời gian chạy A tăng theo số lần compaction toàn manifest và full project views. [Đầu vào và giới hạn](#chạy-lại-phép-đo)

## Chạy lại phép đo

Dùng `.dev` có FFmpeg và Python, snapshot `phase2a-instrumented-engine` và fixture D0 ở vị trí đã ghi trong harness. Đặt label mới. Mỗi worker tạo project riêng dưới `.verification/phase2a-voice-journal`. Chạy từng campaign nối tiếp để giảm nhiễu giữa các nhánh.

```powershell
$phasePython = (Resolve-Path -LiteralPath '.dev/venv/Scripts/python.exe').Path
& $phasePython -X utf8 -B scripts/benchmark-phase2a.py --suite gate --label gate-rerun
& $phasePython -X utf8 -B scripts/benchmark-phase2a.py --suite compare --label d0-rerun
& $phasePython -X utf8 -B scripts/benchmark-phase2a.py --suite synthetics --label short-rerun
& $phasePython -X utf8 -B scripts/benchmark-phase2a.py --suite scale --cues 1300 --reps 3 --label scale-rerun
```

Synthetic warm dùng cùng WAV PCM mono 16-bit 48 kHz cho nhiều cue, chạy qua validation, measurement, project view và persistence như production. Điều này giúp đo chi phí theo số cue. D0 dùng tập WAV thực với kích thước và thời lượng khác nhau. Số thực tế của project lớn còn phụ thuộc vị trí delta, tỷ lệ cache hit và tần suất UI event. [Fixture và policy chạy](../../scripts/benchmark-phase2a.py)
