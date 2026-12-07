# Phase 1B — Benchmark dịch Hy-MT

## Phương pháp

Đo trên Windows và NVIDIA RTX 3050 6.144 MiB, với Ollama **0.40.16** và `hy-mt3:1.8b-q8_0`. Cùng SHA-256 manifest `558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6`. A dùng snapshot sau Phase 1A, B bật chia sẻ phiên, C bật selector rollback trên code Phase 1B. S dùng policy daemon dùng chung trên cùng daemon thử nghiệm cô lập; W thử model đã resident trước pha. So A/B trên cùng digest input và generation configuration. Warm artifact, cold request và resume được thống kê riêng. [Thiết kế và ngưỡng đã chốt](HYMT_SESSION_DESIGN.md#ngưỡng-đo-đã-chốt-trước-b) · [Harness `worker:72`](../../scripts/benchmark-phase1b.py#L72)

Harness chạy tuần tự, đổi thứ tự A/B theo cặp và xác minh không còn model trước mỗi lượt cold. Model store và daemon nằm trong `.verification`. Latency là thời gian HTTP, gồm mạng loopback, load, prefill và decode. Wall là thời gian callback Engine, gồm checkpoint, serialization event và cleanup. Worker Python in-process tạo và mã hóa event, còn IPC native và WebView nằm ngoài phạm vi đồng hồ. Peak RAM chỉ gồm Python worker. Peak VRAM là mẫu toàn thiết bị. Số load thực lấy từ sự kiện `model loaded` của runner. [Dữ liệu phân rã](../../.verification/phase1b-hy-mt/compare/comparison.json)

## Thời gian và model lifecycle

| Metric | Baseline | Optimized | Improvement | Status |
|---|---:|---:|---:|---|
| Main 8 cue, median 5 lượt | 6,888 s | 6,655 s | −3,4% trong biến động đo | PASS |
| Main 20 cue dài, median 3 lượt | 30,001 s | 31,297 s | +4,3%, trong ngưỡng 10% từ A | PASS |
| Main 8 / 20, load model | 1 / 1 | 1 / 1 | Giữ số load và số chat | PASS |
| Main 8 / 20, `/api/tags` | 2 / 2 | 10 / 22 | Có kiểm digest tại ranh giới từng response | PASS trong ngưỡng wall |
| Repair 4 cue, median 5 lượt | 9,845 s | 4,252 s | **−56,8%** | PASS |
| Repair 4 cue, load / tags / unload | 4 / 11 / 4 | 1 / 6 / 1 | −3 load, −5 tags, −3 unload | PASS |
| Repair 10 cue, median 5 cặp gồm lượt lặp chất lượng | 24,807 s | 7,174 s | −71,1% | PASS cho thời gian |
| Repair 10 cue, load / tags / unload | 10 / 29 / 10 | 1 / 12 / 1 | −9 load, −17 tags, −9 unload | PASS |
| Repair 20 cue cùng context 2.048, một cặp | 50,010 s | 11,988 s | **−76,0%** | PASS trong cặp đo |
| Repair 20 cue cùng context 2.048, load / tags / unload | 20 / 59 / 20 | 1 / 22 / 1 | −19 load, −37 tags, −19 unload | PASS |
| Repair 20 cue dài, median 3 lượt, đổi 2.048/4.096 context | 71,932 s | 77,741 s | **+8,1%** | FAIL ngưỡng cải thiện |
| Repair 20 cue dài, load / tags / unload | 20 / 59 / 20 | 17 / 22 / 1 | Giảm lookup. Ollama tạo lại runner khi context đổi | PASS cho số thao tác |
| Resume sau cue đầu, số chat / load của ba cue còn lại | 3 / 3 | 3 / 1 | Giữ 3 commit và chia sẻ model của pha resume | PASS |
| Daemon kiểu dùng chung S, cold 4 cue | A riêng 4 load / 4 unload | 1 load / 0 unload | B cho TTL tiếp tục, model còn resident sau scope | PASS về ownership |
| Model đã resident W, 4 cue | Cold A 4 load / 4 unload | 0 load / 0 unload | Giữ residency của model có trước pha | PASS về ownership |

## Latency, throughput và chi phí request

| Workload | Chat mẫu mỗi nhánh | p50 A / B | p95 A / B | Cue/s A / B | Decode tok/s A / B |
|---|---:|---:|---:|---:|---:|
| Main 8 cue | 40 | 0,463 / 0,447 s | 2,855 / 2,784 s | 1,16 / 1,20 | 47,86 / 51,61 |
| Main 20 cue dài | 60 | 1,448 / 1,370 s | 2,782 / 1,907 s | 0,67 / 0,64 | 64,96 / 62,83 |
| Repair 4 cue | 20 | 2,228 / 0,346 s | 2,615 / 2,344 s | 0,41 / 0,94 | 70,50 / 71,24 |
| Repair 10 cue, gồm lượt lặp | 50 | 2,264 / 0,371 s | 2,530 / 2,299 s | Xem summary cặp chính | Xem summary cặp chính |
| Repair 20 cue dài, context thay đổi | 60 | 3,253 / 3,976 s | 3,717 / 4,634 s | 0,28 / 0,26 | 66,49 / 64,65 |
| Repair 20 cue cùng context 2.048 | 20 | 2,287 / 0,378 s | 2,595 / 0,548 s | 0,40 / 1,67 | 69,09 / 68,19 |

P95 mô tả tập chat trong các fixture lặp, có cả cold chat đầu đợt và chat warm sau đó. Lượt W 4 cue đã warm trước đồng hồ, wall **2,642 s**, có 0 load. Lượt S 4 cue cold, wall **4,184 s**, có 1 load. Peak VRAM S trước/trong/sau **993 / 3.101 / 3.075 MiB**, còn 1 model trên `/api/ps` sau scope và 0 unload từ worker. [Warm W](../../.verification/phase1b-hy-mt/compare/repair-short-1-W/summary.json) · [Shared policy S](../../.verification/phase1b-hy-mt/compare/repair-short-1-S/summary.json)

| Metric median riêng repair 4 cue | A | B |
|---|---:|---:|
| Commit đầu / commit cuối | 2,689 / 9,745 s | 2,776 / 4,104 s |
| HTTP chat tổng | 8,839 s | 3,275 s |
| `load_duration` / prefill / decode | 7,294 / 0,313 / 1,191 s | 1,834 / 0,171 / 1,179 s |
| Metadata wall | 0,108 s | 0,066 s |
| Validation bản dịch | 0,002 s | 0,002 s |
| Persist artifact / receipt / manifest | 0,018 / 0,012 / 0,137 s | 0,019 / 0,013 / 0,130 s |
| Event serialization | 0,005 s | 0,005 s |
| Peak working set Python | 140,1 MiB | 142,2 MiB |
| Peak VRAM toàn GPU | 3.144 MiB | 3.185 MiB |

Các span có thể lồng nhau. Wall lấy từ ranh giới đo trực tiếp của harness. Giảm thời gian sửa đến từ số lần nạp và chi phí giữa các chat. Decode tok/s được báo riêng theo nguồn số liệu API. [So sánh toàn bộ metric](../../.verification/phase1b-hy-mt/compare/comparison.json)

## Chất lượng và rollback

- Main 8 cue, main 20 cue và repair 4 cue khớp payload/hash theo thứ tự từng cue ở mọi cặp chính. Đối chiếu cue ID, tên, số, thuật ngữ, phủ định, xưng hô và nội dung. Input giữ tiếng Anh và tiếng Trung. Đợt sửa có một cue manual và generation warning, được giữ nguyên để review. [Đối chiếu chất lượng](../../.verification/phase1b-hy-mt/compare/comparison.json)
- **FAIL tại cổng tên riêng.** Trên 5 cặp repair 10 cue, cue 9 có cùng payload ở A/B trong **5/5** lượt. A giữ “Bác sĩ Lin” ở **5/5** lượt, B trả “Bác sĩ Lý” ở **5/5** lượt. Cue 10 đưa kết quả cue 9 vào đúng vị trí context; chỉ hash cue 10 đổi trong workload này. S cũng trả “Bác sĩ Lý” khi model còn warm. Bằng chứng xác định khác biệt ở output khi reuse, còn cơ chế trong runner cần kiểm tra thêm. Cả hai nhánh long có sẵn lỗi tên tại cue 9/17 và lặp văn bản lân cận tại cue 17. [Đối chiếu năm cặp](../../.verification/phase1b-hy-mt/quality/parity-summary.json) · [A/20 dài](../../.verification/phase1b-hy-mt/compare/repair-long-1-A/summary.json) · [B/20 dài](../../.verification/phase1b-hy-mt/compare/repair-long-1-B/summary.json)
- C rollback trên daemon độc quyền giữ 10 chat/10 commit/10 load và 10 unload, wall **24,664 s**. Pause và resume với selector `0` tiếp tục bằng 3 chat cho 3 cue còn lại. Candidate do model đổi digest, lỗi HTTP hay runtime được kiểm riêng bằng fixture đi qua callback thật của Engine/provider. [Rollback C](../../.verification/phase1b-hy-mt/compare/repair-medium-1-C/summary.json) · [Resume A](../../.verification/phase1b-hy-mt/compare/resume-1-A/summary.json) · [Resume B](../../.verification/phase1b-hy-mt/compare/resume-1-B/summary.json) · [Hồi quy](PHASE_1B_REGRESSION_REPORT.md)

## Handoff và mức sử dụng tài nguyên

- Lượt handoff B chạy Whisper CUDA thật trên media tổng hợp và giữ ranh giới StageRunner Phase 1A. Marker release Whisper đứng trước chat Hy-MT đầu tiên khoảng **90 ms**. Sau 3 chat, scope gửi một unload tại daemon độc quyền, marker close đứng trước điểm bàn giao kế tiếp khoảng **71 ms**, và `/api/ps` chụp **0 model** sau lượt. VRAM toàn GPU trước/đỉnh/sau **950 / 3.235 / 1.146 MiB**. Peak Python **2.166 MiB** trong lượt có Whisper. [Trace handoff](../../.verification/phase1b-hy-mt/compare/handoff-1-B/handoff.trace.json) · [Summary](../../.verification/phase1b-hy-mt/compare/handoff-1-B/summary.json)
- Từng lượt A/B chính dưới 6.144 MiB của card. Peak VRAM có tải desktop, với nhóm main-short có các lượt giai đoạn đầu lấy mẫu trên nền khoảng 2,6 GiB. Số đo trước/trong/sau phân biệt với mốc gọi unload. Lỗi OOM và CUDA không dùng được được kiểm bằng fixture; benchmark live dùng chính sách GPU ép buộc. [Dữ liệu tài nguyên](../../.verification/phase1b-hy-mt/compare/comparison.json)
- Lượt S bổ sung có một model resident sau scope, 0 unload từ worker và `/api/ps` chuyển về rỗng sau khoảng **8,94 s** tính từ sau mẫu hậu request, phù hợp TTL 10 giây khi daemon không có client khác. [Summary S](../../.verification/phase1b-hy-mt/quality/repair-medium-1-S/summary.json)

## Tái lập

Chạy trong PowerShell từ repo với quyền loopback phù hợp. Scratch cần `.dev` có Q8_0, Ollama portable, FFmpeg và runtime Python. Ca handoff cũng dùng assets Whisper/D1 trong scratch Phase 1A. Chuẩn bị riêng snapshot engine Phase 1A ở `.verification\phase1b-baseline-engine`. Mỗi campaign dùng thư mục mới, chứa `summary.json`, trace từng lượt và daemon log. [Harness `main:263`](../../scripts/benchmark-phase1b.py#L263)

```powershell
$phasePy = '.\.dev\venv\Scripts\python.exe'
$phaseLabel = 'rerun-' + [guid]::NewGuid().ToString('N')
& $phasePy -X utf8 -B scripts\benchmark-phase1b.py --run gate --label $phaseLabel
& $phasePy -X utf8 -B scripts\benchmark-phase1b.py --run compare --label $phaseLabel
& $phasePy -X utf8 -B scripts\benchmark-phase1b.py --run quality --label $phaseLabel
```
