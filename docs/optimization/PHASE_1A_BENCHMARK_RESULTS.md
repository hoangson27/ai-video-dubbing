# Phase 1A — Benchmark Whisper trước và sau

Đo trên Windows với RTX 3050 6.144 MiB, driver 610.88, RAM vật lý 15,84 GiB, Python 3.11.9, faster-whisper 1.2.1, CTranslate2 4.8.5 và PyAV 18.1.0. GPU chạy `large-v3-turbo` CUDA `int8_float16`, model SHA-256 `e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da`. A là snapshot code sau Phase 0.1 lấy trước khi sửa. B là Phase 1A trên cùng venv, weights và setting. [Harness `worker:33`](../../scripts/benchmark-phase1a.py#L33) · [Dữ liệu tổng hợp](../../.verification/phase1a-whisper/comparison.json)

## Kết quả A/B CUDA chính

Các số thời gian là median. Repair-only có 5 mẫu mỗi nhánh, combined có 3 mẫu mỗi nhánh. Mỗi lượt lạnh bắt đầu trong Python mới và tạo project mới, nên cache artifact lạnh, còn cache tệp hệ điều hành tùy trạng thái host. Harness chạy từng tiến trình GPU một. Nền GPU trước request là 37–68% utilization và khoảng 2.700–2.737 MiB. Một phần thời gian A chạy cùng các test tập trung trên CPU. Đo callback xử lý toàn request Whisper từ khi caller vào Engine đến khi lưu/bàn giao, gồm I/O và cleanup, ngoài FFmpeg setup, Python launch, xóa phụ đề và inference dịch/TTS. [Harness `measure`, trong `worker`](../../scripts/benchmark-phase1a.py#L92)

| Metric | Baseline | Optimized | Improvement | Status |
|---|---:|---:|---:|---|
| Repair-only 3 cửa sổ, request wall | 30,486 s | 16,100 s | **−47,2%**, khoảng **1,89×** | PASS |
| Repair-only, thời gian `asr.source_repair` | 30,284 s | 15,887 s | −47,5% | PASS |
| Repair-only, constructor / load thành công / load lỗi | 3 / 3 / 0 | 1 / 1 / 0 | −2 constructor | PASS |
| Repair-only, tổng thời gian constructor | 17,915 s | 5,288 s | −70,5% | PASS |
| Repair-only, lượt inference / thời gian iterator | 3 / 5,618 s | 3 / 5,365 s | Cùng số lượt inference | PASS |
| Repair-only, prepare/decode / I/O WAV tạm | 0,505 / 0,0053 s | 0,446 / 0,0055 s | I/O giữ ở mức ms | PASS |
| ASR 3 chunk + 2 repair, request wall | 33,798 s | 22,335 s | **−33,9%**, khoảng **1,51×** | PASS |
| Combined, span ASR chính / source repair | 19,250 / 15,322 s | 17,167 / 4,162 s | −10,8% / −72,8% | PASS |
| Combined, constructor / load thành công / load lỗi | 3 / 3 / 0 | 1 / 1 / 0 | −2 constructor | PASS |
| Combined, tổng thời gian constructor | 16,445 s | 5,384 s | −67,3% | PASS |
| Combined, lượt inference / thời gian iterator | 5 / 9,674 s | 5 / 9,208 s | Cùng số lượt inference | PASS |
| Combined, prepare/decode / I/O WAV tạm | 1,733 / 0,0232 s | 1,602 / 0,0215 s | Cùng cấu hình | PASS |
| Reuse / explicit close mỗi lượt cold repair hoặc combined | Model mới mỗi lần, trace cũ thiếu close count | 2 / 1 | Close trước bước dịch ở 3/3 lượt combined | PASS |
| ASR độc lập 3 chunk, constructor / inference | 1 / 3 | 1 / 3 | Giữ hành vi | PASS |
| Stage cache khi reopen và repair receipt cache | 0 tải / 0 inference | 0 tải / 0 inference | Giữ hành vi | PASS |
| Pause → resume → reopen, số lượt inference | 1 → 2 → 0 | 1 → 2 → 0 | Resume chỉ nhận dạng hai chunk còn lại | PASS |
| Rollback, constructor / inference 3 window | 3 / 3 | 3 / 3 với selector `0` | Đầu ra và receipt nhận dạng khớp | PASS |
| p95 theo workload | 5 hoặc 3 mẫu | 5 hoặc 3 mẫu | Cần cỡ mẫu lớn hơn | NOT_RUN |

Khoảng wall min–max cho repair-only là 27,239–37,518 s trên A và 15,585–17,055 s trên B. Combined là 30,504–38,432 s trên A và 20,845–23,386 s trên B. `asr.source_repair` và `stage.transcribe` đã bao gồm các span con như load và iterator. Số wall lấy trực tiếp từ ranh giới request của harness. [Dữ liệu tổng hợp](../../.verification/phase1a-whisper/comparison.json)

## Tài nguyên trước, trong và sau request

| Workload | Baseline | Optimized | Ghi nhận |
|---|---|---|---|
| Repair-only, peak working set Python median | 2.675 MiB | 2.165 MiB | Giảm khoảng 510 MiB |
| Combined, peak working set Python median | 2.673 MiB | 2.164 MiB | Giảm khoảng 509 MiB |
| Repair-only, VRAM trước / đỉnh trong / sau, median | 2.722 / 3.986 / 2.808 MiB | 2.726 / 4.028 / 2.812 MiB | Đỉnh đo tăng 42 MiB, dưới đỉnh 4.040 MiB baseline combined |
| Combined, VRAM trước / đỉnh trong / sau, median | 2.737 / 4.028 / 2.832 MiB | 2.729 / 4.036 / 2.820 MiB | Đỉnh đo tăng 8 MiB, sau request thấp hơn 12 MiB |

Mẫu lấy mỗi khoảng 0,6 s. `nvidia-smi` ghi toàn thiết bị; đỉnh giữa các mẫu có thể khác. Baseline GPU chính có đỉnh 4.040 MiB, thấp hơn giới hạn vật lý 2.104 MiB. Đỉnh tối ưu hai nhóm đo lặp là 4.036 MiB; ca resume một lần chạm 4.044 MiB. Peak RAM lớn nhất của các nhóm đo lặp giảm từ 2.675 xuống 2.166 MiB. Số model CUDA lỗi và OOM là 0 trên các lượt thật đã so sánh. Marker của `unload_model()` đứng trước handoff; số đo sau là quan sát VRAM, còn có allocator/context và ứng dụng nền. [Sampler `sample_gpu:18`](../../scripts/benchmark-phase1a.py#L18) · [Peak Python `sample_process_peak:109`](../../engine/dubbing/perf_trace.py#L109)

## Đối chiếu chất lượng và phạm vi fixture

- Media D1 giữ SHA-256 `391fe09aa01bf435ddb4b6ca232d1209b6ef7a5f4d6d5cc45e44d1cd6522b00e`. Các cặp so cùng digest WAV trích và model. Repair-only nhận dạng 3 cửa sổ, 3 ID và 45 mốc từ. Combined chạy 3 chunk nhận dạng chủ đạo, đánh dấu hai cue ngắn để chạy các cửa sổ sửa thật, rồi dừng trước inference dịch. Có 3 ID và 30 mốc từ trong receipt ở cả A và B. So sánh cả text, start/end, cue ID, warning, từ, timestamp và confidence trong các fixture này. [Kết quả parity](../../.verification/phase1a-whisper/comparison.json)
- Reopen giữ stage cache trong project. Replay repair với cùng đầu vào báo **3 receipt hit** và 0 miss ở B. Cold repair báo 3 miss. Cold combined có 1 transcript miss và 2 receipt miss. Trace pause kết thúc sau chunk đầu và resume bắt đầu từ checkpoint đã lưu. [Cache repair](../../.verification/phase1a-whisper/runs/optimized-repair-1/repair-receipt-cache.trace.json) · [Trace resume](../../.verification/phase1a-whisper/runs/optimized-resume-1/resume.trace.json)

## Clip nhiều cue và CPU/AUTO

| Metric | Baseline | Optimized | Improvement | Status |
|---|---:|---:|---:|---|
| D0, ASR + 4 repair cửa sổ, một lượt mỗi nhánh | 93,522 s | 67,503 s | −27,8% trong cặp đo | PASS |
| D0, constructor / inference | 5 / 7 | 1 / 7 | −4 constructor | PASS |
| D0, load / ASR chính / repair | 23,896 / 63,052 / 30,148 s | 5,001 / 56,171 / 10,990 s | −18,895 s thời gian load | PASS |
| D0, peak RAM / VRAM trước, đỉnh, sau | 2.701 MiB / 2.340, 3.645, 2.464 MiB | 2.165 MiB / 2.346, 3.648, 2.432 MiB | −536 MiB peak RAM và +3 MiB peak VRAM lấy mẫu | PASS |
| AUTO → CPU INT8, constructor / inference | 3 / 3 | 1 / 3 | Một quyết định fallback trong phiên B, hai lượt reuse | PASS |
| AUTO → CPU INT8, wall / load, một lượt mỗi nhánh | 44,065 / 14,747 s | 32,624 / 4,105 s | −11,441 s wall | PASS |
| CPU INT8 ép buộc, wall và constructor / inference | AUTO CPU có A/B ở trên | 31,749 s và 1 / 3 | Đo chức năng với CPU thực | PASS |

D0 dùng clip đã chuẩn bị trong bản sao Phase 0, 351,133 s và lịch sử có vùng cue overlap. Hai lượt cho cùng WAV digest, **128 cue**, **4 repair receipt** và **72 word timestamps**. B có 4 lượt reuse và 1 release trước bước dịch. Một số test hồi quy CPU chạy trong giai đoạn bổ sung, nên cặp D0 dùng xác nhận khả năng chạy trên clip nhiều cue và đối chiếu đầu ra. [A/D0](../../.verification/phase1a-whisper/runs/baseline-dense-combined-1/summary.json) · [B/D0](../../.verification/phase1a-whisper/runs/optimized-dense-combined-1/summary.json)

AUTO fallback dùng tín hiệu thiếu runtime kiểm soát và model CPU thật. Các lượt A/B cho cùng 3 ID và 45 mốc từ. CPU ép buộc báo 0 fallback và 3 receipt hit ở lượt replay, với 0 constructor và 0 inference. Test hồi quy kiểm riêng OOM, lỗi init, lỗi trong iterator và fallback sau một chunk đã commit. [A/AUTO](../../.verification/phase1a-whisper/runs/baseline-cpu-fallback-1/summary.json) · [B/AUTO](../../.verification/phase1a-whisper/runs/optimized-cpu-fallback-1/summary.json) · [CPU ép buộc](../../.verification/phase1a-whisper/runs/optimized-cpu-repair-1/summary.json) · [Hồi quy](PHASE_1A_REGRESSION_REPORT.md)

## Tái lập

Chạy tuần tự từ repo. Dùng label mới khi chạy lại trong cùng scratch. Thư mục benchmark chứa bản sao weights/runtime và mỗi lượt sở hữu project của nó. `--engine` cho phép dùng source tree snapshot Phase 0.1 hoặc bản tương đương nếu mở máy khác. `--rollback` kiểm selector với source tree Phase 1A. [Benchmark driver `main`](../../scripts/benchmark-phase1a.py#L158)

```powershell
$phasePy = '.\.dev\venv\Scripts\python.exe'
$phaseBaseline = '.verification\phase1a-baseline-engine'
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --engine $phaseBaseline --label baseline --cases repair --repetitions 5
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized --cases repair --repetitions 5
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --engine $phaseBaseline --label baseline --cases combined --repetitions 3
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized --cases combined --repetitions 3
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized --cases asr resume
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label rollback --cases repair --rollback
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --engine $phaseBaseline --label baseline-cpu --cases fallback
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized-cpu --cases fallback
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized-cpu --cases repair --device cpu
$phaseD0 = '.verification\p0-d0-323mzijs\fixture\01-source\subtitle-clean-57da0ed072eb.mp4'
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --engine $phaseBaseline --label baseline-dense --cases combined --media $phaseD0 --language auto
& $phasePy -X utf8 -B scripts\benchmark-phase1a.py --label optimized-dense --cases combined --media $phaseD0 --language auto
```

Mỗi lượt có `summary.json` và từng `*.trace.json`. Benchmark D0 giữ lời nhận dạng trong scratch cục bộ. [Log baseline](../../.verification/phase1a-baseline-gpu.log) · [Log optimized và rollback](../../.verification/phase1a-opt-gpu.log) · [Log bổ sung](../../.verification/phase1a-supplemental.log)
