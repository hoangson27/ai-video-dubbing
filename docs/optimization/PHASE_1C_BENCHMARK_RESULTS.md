# Phase 1C — Benchmark vòng đời VieNeu

## Gate 1C.0

Snapshot sau Phase 1B.1 được chụp khi HEAD là `20b95c84659e60bc65bb4890e35e3f47828e882a`. Manifest lưu SHA-256 của 40 file runtime trong working tree. Máy thử dùng Windows, i5-14400F, RTX 3050 6.144 MiB, Python 3.11.9, VieNeu 3.8.3 và ONNX Runtime 1.32.0. Model v3 Turbo và codec cache cục bộ. Benchmark tạo project tổng hợp, không đọc nguồn từ project thật. [Snapshot](../../.verification/phase1c-baseline-engine/snapshot.json) · [Runtime và digest](../../.verification/phase1c-vieneu/gate-controlled/identity.json)

**PASS trước khi sửa runtime.** Controlled overflow cố định hai câu trả lời Hy-MT và chạy ONNX CPU, planner, validation và hai vòng trial thật. Ba lần init chiếm **7,10 s** trong **12,90 s wall**. Lần thử 142.080 frame bị loại, lần thử 46.080 frame được dùng, alignment đạt. Project mở lại không init, không infer. Live integration trên daemon cô lập theo hai policy cũng hoàn tất alignment, mỗi lượt có một trial được nhận và hai lần init. Gate live chưa phát sinh trial bị từ chối. [Controlled](../../.verification/phase1c-vieneu/gate-controlled/overflow-1-A/summary.json) · [Shared live](../../.verification/phase1c-vieneu/gate-live/live-shared-A/summary.json) · [Exclusive live](../../.verification/phase1c-vieneu/gate-live/live-exclusive-A/summary.json)

### Ngưỡng chốt trước B

- Controlled multi-pass cần giảm median wall hơn `max(1 s, 10% median A, 2×MAD A)`, giảm init, giữ nguyên số infer/trial và hash PCM khi cố định seed chỉ trong harness.
- Cold một pass và một cache miss chấp nhận tăng median tối đa `max(0,5 s, 10% median A, 2×MAD A)`. Warm artifact yêu cầu 0 init và 0 inference. Không cộng các span lồng nhau.
- Peak Python chấp nhận tăng tối đa `max(384 MiB, 15% peak median A)` trên workload đo. Quan sát RAM khả dụng và OOM, với 1,5 GiB là mức headroom tham chiếu của máy thử 16 GB. Với live Hy-MT, mỗi policy dùng phép đối chứng riêng. Tăng thời gian shortening quá `max(1 s, 15% thời gian A)` cần thêm phép đo trước rollout. Kết quả live ít mẫu chỉ kiểm điều kiện bàn giao và tín hiệu regression lớn.

## Controlled A/B ONNX CPU

A dùng runtime snapshot Phase 1B.1, B bật selector, C dùng runtime mới với `0`. Chạy tuần tự, xen kẽ A/B. Model path, runtime, input digest, output giả lập của Hy-MT, voice, tốc độ và state WAV được ghép cặp. Seed NumPy chỉ được đặt trong harness tại từng inference để cố định lựa chọn token của SDK; kernel ONNX và tham số production giữ nguyên. Bảng ghi median, min/max và MAD của wall, với số lần init/infer trên mỗi lượt. [Harness](../../scripts/benchmark-phase1c.py) · [Trace tổng hợp](../../.verification/phase1c-vieneu/summary.json)

| Workload | A median [min–max], MAD | B median [min–max], MAD | Init A → B | Inference A → B | Gate |
|---|---:|---:|---:|---:|---|
| Overflow hai vòng, n=5 mỗi nhánh | 13,366 [12,685–14,237], 0,216 s | 8,748 [8,081–10,276], 0,183 s | 3 → 1 | 4 → 4 | **PASS**, giảm 34,6% |
| Cold hai cue, n=5 | 4,144 [3,991–4,361], 0,073 s | 4,188 [4,004–4,837], 0,122 s | 1 → 1 | 2 → 2 | **PASS**, tăng 1,1% |
| Warm hai cue, n=5 | 0,107 [0,099–0,120], 0,006 s | 0,105 [0,091–0,128], 0,011 s | 0 → 0 | 0 → 0 | **PASS** |
| Một cache miss, n=5 | 3,105 [2,866–3,320], 0,190 s | 3,117 [2,886–3,342], 0,105 s | 1 → 1 | 1 → 1 | **PASS**, tăng 0,4% |
| Reopen sau trial, n=5 | 0,141 [0,126–0,162], 0,007 s | 0,141 [0,130–0,222], 0,006 s | 0 → 0 | 0 → 0 | **PASS** |
| Pause và resume, n=1 | 3,587 / 3,051 s | 3,624 / 3,073 s | 1 mỗi request | 1 mỗi request | **PASS** cho checkpoint |

Rollback C đạt 12,975 s, 3 init và 4 inference trong một lượt overflow. Reopen C chạy 0 init/0 infer. Mỗi lượt resume A/B/C giữ hash WAV đã commit trước pause và chỉ gọi inference cho cue còn thiếu. Reuse chọn đúng file đã đo ở cuối trial; trong mọi lượt controlled, có hai WAV thử, một bị loại, một được dùng, hai WAV hiện có được xác minh lại ở pass sau. [Rollback C](../../.verification/phase1c-vieneu/compare/overflow-1-C/summary.json) · [Resume B](../../.verification/phase1c-vieneu/compare/resume-1-B/summary.json)

| Metric overflow controlled | A median | B median |
|---|---:|---:|
| Init SDK/ORT | 7,352 s | 2,650 s |
| Actual inference | 4,663 s | 4,605 s |
| TTS stage tổng của các pass | 5,142 s | 5,311 s |
| Alignment pass tổng | 0,056 s | 0,051 s |
| Text preprocess | khoảng 0,1 ms | khoảng 0,1 ms |
| WAV write trong provider | 10,4 ms | 9,7 ms |
| Cache validation | 0,7 ms | 0,8 ms |
| WAV measurement | 38,9 ms | 38,2 ms |
| Audio mới gồm cả trial | 395.520 frame | 395.520 frame |
| RTF inference / RTF TTS stage | 0,566 / 0,794 | 0,559 / 0,820 |
| Peak working set Python | 3.512,7 MiB | 1.333,9 MiB |
| Min RAM khả dụng trong nhóm lượt | 1.489 MiB | 3.681 MiB |
| Max sampled VRAM toàn GPU | 2.004 MiB | 2.004 MiB |

`tts.initialize` gồm allocation ONNX, codec và preset; `tts.synthesize_pass` chỉ bao các pass synth chính, còn `tts.inference` gồm cả trial. RTF inference chia inference time cho giây audio đã sinh thật, gồm trial. RTF stage chia synth pass wall cho giây audio qua các pass đó. `audio.measurement` gồm cả lần cache hit. Các span lồng nhau không được cộng lại. Peak working set là peak từ đầu tiến trình. RAM khả dụng gồm tải hệ thống, GPU lấy mẫu toàn card. [Trace A](../../.verification/phase1c-vieneu/compare/overflow-1-A/overflow.trace.json) · [Trace B](../../.verification/phase1c-vieneu/compare/overflow-1-B/overflow.trace.json)

Phép đo SDK độc lập, một cue preset. Đọc preset kèm embedding/reference code tích hợp mất **3,81 ms** trong **1,886 s** init. Lookup preset repo khoảng **0,21 ms**, không có ref audio riêng. CPU time 4,453 s trong 2,599 s wall, tương đương trung bình khoảng 1,71 lõi. Working set hiện hành khoảng **47,7 MiB** trước nạp, **1.158,3 MiB** sau infer và **108,2 MiB** sau `close()` và sau 0,7 s. Một phần bộ nhớ vẫn resident sau cleanup. [SDK profile](../../.verification/phase1c-vieneu/sdk-profile/summary.json)

Codec cache dùng revision `ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae`. Backbone ONNX cục bộ được định danh bằng SHA-256 của từng file, gồm `vieneu_backbone_shared.data` có digest `c7c072193db33d0542457e2612c7272c44c4279d1cafaf0aa4c379964911db2f`. Fixture không cần suy revision remote của backbone từ bản cài. Peak daemon và runner RAM riêng chưa được lấy mẫu, bảng dùng peak Python và RAM hệ thống. [Weight fingerprints](../../.verification/phase1c-vieneu/compare/identity.json)

## Live Hy-MT và handoff

Mỗi policy có một cặp live A/B. Harness chạy Ollama trong model store cô lập và cấp guard exclusive hoặc mô phỏng shared. Đường shortening gọi đúng Ollama 0.40.16 với Hy‑MT Q8_0 thật. Bản direct gửi TTL **45s** và không dùng lease dịch chính. Ở cả hai policy, `/api/ps` thấy Hy‑MT resident trước TTS trial. Mọi thao tác reset giữa hai fixture chỉ nhắm daemon cô lập đã xác minh PID. [Shared A](../../.verification/phase1c-vieneu/live-compare/live-shared-A/summary.json) · [Exclusive B](../../.verification/phase1c-vieneu/live-compare/live-exclusive-B/summary.json) · [Audit TTL](VIENEU_SESSION_DESIGN.md#bàn-giao-từ-hy-mt-và-rollback)

| Policy live | Wall A → B | Init A → B | Inference A → B | Shortening HTTP A → B | Peak Python A → B |
|---|---:|---:|---:|---:|---:|
| Exclusive, nhận một trial | 12,333 → 9,749 s | 2 → 1 | 3 → 3 | 2,67 → 2,50 s | 2.390 → 1.333 MiB |
| Shared, nhận một trial | 13,309 → 9,165 s | 2 → 1 | 3 → 3 | 2,56 → 2,51 s | 2.399 → 1.330 MiB |
| Shared, khung chặt, hai trial bị loại | 25,725 → 15,762 s | 3 → 1 | 4 → 4 | 5,37 → 3,81 s | 3.461 → 1.336 MiB |

Ở khung chặt, A và B dùng đủ hai attempt và cùng dừng ở `timing_review_required`, giữ WAV gốc. RNG tự nhiên tạo độ dài khác nhau giữa A/B, khiến budget request thứ hai khác (4 và 5 từ), và Hy‑MT trả cách diễn đạt khác. Cả hai candidate đó bị loại. Kết quả live xác minh bàn giao và xử lý rejection, với phép đo controlled làm chuẩn chất lượng và hiệu năng. Thời điểm Hy‑MT resident ở B, RAM khả dụng của hệ thống khoảng 3,4–5,6 GiB. Peak VRAM toàn card B cao nhất **4.086 MiB**. Không quan sát OOM hoặc shortening chậm bất lợi trong các cặp này. [Khung chặt A](../../.verification/phase1c-vieneu/live-compare/live-tight-shared-A/summary.json) · [Khung chặt B](../../.verification/phase1c-vieneu/live-compare/live-tight-shared-B/summary.json)

## Chất lượng audio và D0

**25 cặp pass A/B controlled** khớp SHA-256 từng WAV đầu ra và WAV thử tương ứng. Canary giọng riêng dùng cue có tên, số tiền, số lượng và phủ định, đổi từ Hải Đăng 1,0× sang Mai Anh 1,1× trong cùng request. B dùng 1 init thay cho 2, và cả bốn WAV có byte giống A. File được đo mono 16-bit, 48 kHz, số frame khớp A/B và không clipping ở canary. Kết quả live dùng sampling tự nhiên nên có số frame khác, có validation và alignment riêng. Chưa có panel nghe độc lập về phát âm hoặc độ tự nhiên trên dữ liệu đại diện. [Voice switch A](../../.verification/phase1c-vieneu/quality/quality-A/summary.json) · [Voice switch B](../../.verification/phase1c-vieneu/quality/quality-B/summary.json)

Bản sao D0 kiểm lại **128/128 WAV** theo key cũ của AUTO, 0 init và 0 inference. Tốn 8,30 s wall, trong đó `tts.synthesize_pass` 6,74 s và `store.voice_journal_append` 4,72 s nằm bên trong pass. 128 cue D0 dùng để xác minh warm artifact và tìm chi phí orchestration, chưa tái sinh cả 128 cue bằng model. Bản fixture tiền nhiệm giữ nguyên manifest. [D0 summary](../../.verification/phase1c-vieneu/warm-d0/summary.json) · [D0 trace](../../.verification/phase1c-vieneu/warm-d0/warm-d0.trace.json)

## Tái lập

Trong PowerShell tại repo, dùng một label mới cho mỗi lượt. Test live cần quyền loopback cho daemon riêng cùng model store đã xác minh. `gate` và `compare` dùng snapshot baseline đã lưu. `warm-d0` chỉ đọc fixture D0 trong `.verification` và sao chép các selected WAV.

```powershell
$phasePy = '.\.dev\venv\Scripts\python.exe'
& $phasePy -X utf8 -B scripts\benchmark-phase1c.py --suite gate --label gate-rerun
& $phasePy -X utf8 -B scripts\benchmark-phase1c.py --suite compare --label compare-rerun
& $phasePy -X utf8 -B scripts\benchmark-phase1c.py --suite live-compare --label live-rerun
& $phasePy -X utf8 -B scripts\benchmark-phase1c.py --suite quality --label quality-rerun
& $phasePy -X utf8 -B scripts\benchmark-phase1c.py --suite warm-d0 --label d0-rerun
```
