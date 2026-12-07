# Phase 2B — Profiling và benchmark

## Gate 2B.0 trước khi đổi runtime

Snapshot 40 file Python ở HEAD `20b95c84659e60bc65bb4890e35e3f47828e882a` gồm working tree Phase 2A, FFmpeg và các phần đã được nghiệm thu. Harness profile gọi stage và project view thật trên scratch. Biến Phase 2A được bật ở các nhánh chính. Fingerprint của input và output cùng nhóm lặp được lưu trong scratch benchmark. Trace production tiếp tục chỉ có số. [Snapshot](../../.verification/phase2b-baseline-engine/snapshot.json) · [Harness](../../scripts/benchmark-phase2b.py)

| Workload | Planner calls | Input lặp đã xác minh | Thời gian planner của nhóm lặp | Thời gian tạo identity |
|---|---:|---:|---:|---:|
| D0 | 16 | 15 (93,75%) | 0,152 s | 0,019 s |
| Synthetic 128 | 16 | 15 (93,75%) | 0,048 s | 0,012 s |
| Synthetic 1.300 | 133 | 132 (99,25%) | 9,085 s | 1,512 s |

Trên synthetic 1.300, 39,600 s trong `Jobs.view()` gồm 16,222 s timing projection, 17,209 s assessment text và khoảng 4,498 s deepcopy của các lần chiếu/lưu. Planner nằm trong timing projection. JSON encode event 5,104 s nằm ngoài view. Trần lý thuyết của bỏ planner lặp là phần planner lặp 9,085 s trước chi phí key/copy. Không cộng các span lồng. [D0](../../.verification/phase2b/profile/d0-128-1-A/summary.json) · [Synthetic 128](../../.verification/phase2b/profile/warm-128-1-A/summary.json) · [Synthetic 1.300](../../.verification/phase2b/profile/warm-1300-1-A/summary.json)

D0 gọi measurement 256 lượt. Nhánh selected WAV có 128 lần scan thật. Lời gọi kế tiếp để lưu measurement có 128 hit chỉ còn stat/resolve và dựng dict, tổng khoảng 0,060 s trên lượt profile này. Synthetic 1.300 dùng chung một WAV và có một scan, 2.599 hit. Giữ hợp đồng validation và cache measurement hiện có. [Measurement profile D0](../../.verification/phase2b/profile/d0-128-1-A/summary.json) · [Cache hiện tại](../../engine/dubbing/speech_timing.py#L29)

Profile chi tiết ghi 1.905 assessment lặp trên D0, tổng 0,253 s cho nhóm lặp và 0,059 s tạo identity mẫu. Trên fixture 1.300 cue, 171.600 assessment lặp chiếm 17,207 s và probe identity chiếm 3,756 s. Các cue có override, manual audio hoặc kết quả cảnh báo phụ thuộc detector nằm ngoài nhóm reuse. [D0 assessment](../../.verification/phase2b/dependency-profile/d0-128-1-A/summary.json) · [Synthetic assessment](../../.verification/phase2b/dependency-profile/warm-1300-1-A/summary.json)

Một lượt phân rã bổ sung trên A D0 đo 1,890 s qua 16 view. Deepcopy chiếm 0,511 s, tra index/marker thư mục 0,063 s, resolve path 0,006 s, chuẩn hóa presentation 0,001 s và kiểm source/log tồn tại 0,005 s. Timing projection inclusive chiếm 0,507 s, cue speech checks 0,775 s, review count 0,009 s và profile windows 0,002 s. Phần còn lại gồm dựng field JSON-compatible và metadata từ dữ liệu đã copy. Encode event bên ngoài view chiếm 0,295 s. Lượt phân rã có profiling sâu và chia sẻ máy với hồi quy, nên dùng để phân bổ chi phí. [Trace phân rã view](../../.verification/phase2b/view-components/d0-128-A/summary.json)

Controlled overflow và reopen có 35 lượt planner, sáu input identity. Phân loại toàn trace có 24 nhóm B, gồm 15 từ view và 9 từ warning collection. Sáu lời gọi kiểm alignment hoặc candidate thuộc nhóm C. Năm lượt còn lại là input mới nhóm A. Tất cả raw result của identity lặp khớp SHA-256. 24 lượt lặp chỉ chiếm khoảng 3 ms trên fixture hai cue. Giữ warning collection chạy theo state hiện hành, giữ nguyên candidate planner và đường alignment thật. [Planner call site và phân loại](../../.verification/phase2b/dependency-profile/overflow-2-1-A/profile.json)

## Ngưỡng đã chốt trước nhánh B

- Loại ít nhất 80% planner execution đã xác minh trùng trên fixture đại diện.
- Median request trên workload đại diện giảm hơn `max(10% median A, 2×MAD A)`. Báo riêng kết quả D0, synthetic 128 và 1.300, cùng giá trị key và copy.
- So no-regression cho workload thay đổi theo dung sai `max(150 ms, 10% median A, 2×MAD A)`. Peak working set chấp nhận tăng tối đa `max(64 MiB, 10% A)`.
- Đối chiếu output, selected WAV, warning, progress, checkpoint, inference và validation. A/B đo tuần tự trên scratch mới, dùng cùng policy Phase 1 và Phase 2A. Thời gian các lượt có hook fingerprint sâu dùng cho phân loại và chi phí ứng viên.

## A/B/C trên warm artifact

A dùng runtime snapshot Phase 2A. B bật hai selector Phase 2B. C đặt cả hai selector về `0`. A/B chạy xen kẽ theo cặp và tạo scratch mới. Bảng dùng window `Engine.working()` gồm emit và serialize event, với đúng policy Phase 2A bật ở cả hai nhánh. Số Phase 2A cũ ở tài liệu trước dùng harness và lượt chạy khác. [D0 và 128 cue](../../.verification/phase2b/ab-compare) · [1.300 cue](../../.verification/phase2b/ab-scale)

| Workload | A median [min–max], MAD, n | B median [min–max], MAD, n | Cải thiện | Trạng thái |
|---|---|---|---:|---|
| D0 128 | 4,542 [4,323–5,114], 0,082, 5 | 4,369 [4,264–5,284], 0,052, 5 | 3,82% | FAIL ngưỡng 10% |
| Synthetic 128 | 0,895 [0,895–0,980], <0,001, 5 | 0,833 [0,827–0,915], 0,006, 5 | 6,96% | FAIL ngưỡng 10% |
| Synthetic 1.300 | 55,934 [55,569–56,428], 0,365, 3 | 39,435 [37,845–39,746], 0,311, 3 | 29,50% | PASS |

| Metric | D0 A → B | Synthetic 1.300 A → B |
|---|---:|---:|
| Jobs.view count / wall | 16 / 1,155 → 16 / 0,935 s | 133 / 33,471 → 133 / 16,447 s |
| Actual planner count / wall | 16 / 0,135 → 1 / 0,005 s | 133 / 8,916 → 1 / 0,069 s |
| Preview hit / miss | 0 / 0 → 15 / 1 | 0 / 0 → 132 / 1 |
| Planner key / result copy | 0 / 0 → 0,013 / 0,067 s | 0 / 0 → 1,254 / 2,513 s |
| Speech projection wall | 0,513 → 0,359 s | 17,185 → 5,417 s |
| Speech hit / miss / bypass | 0 / 0 / 0 → 1.905 / 127 / 16 | 0 / 0 / 0 → 171.600 / 1.300 / 0 |
| Speech key / result copy, đã nằm trong projection | 0 / 0 → 0,018 / 0,021 s | 0 / 0 → 1,299 / 2,483 s |
| Measurement calls / miss / hit | 256 / 128 / 128 → 256 / 128 / 128 | 2.600 / 1 / 2.599 → 2.600 / 1 / 2.599 |
| Manifest save / append | 2 / 36 → 2 / 36 | 2 / 0 → 2 / 0 |
| Project / progress event | 16 / 128 → 16 / 128 | 133 / 1.300 → 133 / 1.300 |
| Logical project event bytes | ~20,12 MB → ~20,12 MB | ~375,95 MB → ~375,95 MB |
| Encode event | 0,231 → 0,218 s | 4,808 → 4,600 s |
| Peak working set | 140,3 → 141,5 MiB | 88,3 → 93,8 MiB |
| Peak cache | 1 planner / 492.039 ký tự, 127 assessment ở B | 1 planner / 1.950.520 ký tự, 1.300 assessment ở B |
| Init / inference | 0 / 0 → 0 / 0 | 0 / 0 → 0 / 0 |

Loại đủ 15/15 và 132/132 lượt thực thi planner đã xác minh lặp. Timeline, WAV SHA-256, selected key, receipt, assessment, progress digest và synthesize checkpoint khớp qua các cặp. D0 có một assessment override chứa proposal receipt theo đường dẫn scratch, nên digest portable bỏ key phụ thuộc relocation của assessment đó. Tính tương đương cùng project path được kiểm trong hồi quy. Lượt B đầu thực hiện rollback C trên chính project đã tối ưu, trở lại 16 lần planner và cùng output contract. C dùng measurement LRU đã nóng từ request liền trước nên số scan của lượt này có ý nghĩa rollback function, không dùng làm baseline wall. [Rollback](../../.verification/phase2b/ab-compare/d0-128-1-B/summary.json) · [Hồi quy](PHASE_2B_REGRESSION_REPORT.md)

### Tách hai selector

Một lượt 1.300 cue mỗi selector giữ cùng output contract, 2.600 measurement calls và 1.300 progress events. Planner-only có 132 hit, 1 execution, 51,405 s wall và 28,360 s project view. Speech-only có 171.600 hit, 1.300 miss, 35,183 s wall và 18,830 s project view. Cỡ mẫu từng selector là 1, so với median A của đợt đo chính. Trong lượt speech-only, manifest save giảm từ khoảng 10,2 s median A xuống 7,6 s, nên wall của hai lượt tách chỉ dùng chẩn đoán chi phí từng thành phần. [Planner-only](../../.verification/phase2b/ab-independent/warm-1300-1-P/summary.json) · [Speech-only](../../.verification/phase2b/ab-independent/warm-1300-1-S/summary.json)

## Workload thay đổi và recovery

Giây. A/B mỗi nhánh 5 mẫu xen kẽ, ô ghi median [min–max], MAD. C một mẫu dùng runtime Phase 2B cùng hai selector `0`. [Raw workload](../../.verification/phase2b/ab-short)

| Workload | A | B | C |
|---|---|---|---:|
| Một cache miss | 0,229 [0,210–0,256], 0,008 | 0,227 [0,207–0,264], 0,011 | 0,206 |
| Ba cache miss | 0,287 [0,259–0,352], 0,025 | 0,278 [0,250–0,323], 0,026 | 0,283 |
| Edit timing | 0,181 [0,176–0,213], 0,005 | 0,201 [0,181–0,226], 0,020 | 0,205 |
| Pause | 0,115 [0,106–0,151], 0,009 | 0,123 [0,119–0,136], 0,003 | 0,122 |
| Resume | 0,267 [0,223–0,275], 0,008 | 0,252 [0,225–0,279], 0,006 | 0,277 |
| Elastic render | 0,180 [0,164–0,182], 0,002 | 0,178 [0,162–0,187], 0,006 | 0,177 |

Một và ba cache miss gọi provider fixture tương ứng một và ba lần qua các nhánh. Ca elastic render có span giãn thật, kiểm `alignment_current(verify_files=True)` và cùng timeline/report/dubbed PCM evidence như reference. Tiến độ pause/resume và output contracts đều khớp. Mức tăng median lớn nhất ở các dòng này khoảng 20 ms, trong dung sai tuyệt đối 150 ms đã chốt trước. [Elastic B](../../.verification/phase2b/ab-short/elastic-3-1-B/summary.json)

Compatibility với Phase 2A tắt cho cùng output và 128 append ở A/B/C, wall khoảng 4,67/4,01/3,23 s, một mẫu mỗi nhánh. C fresh D0 trả cùng output contract, 36 append và 256 lời gọi measurement như A/B chính. [Phase 2A tắt ở B](../../.verification/phase2b/ab-short/warm-128-journal-off-B/summary.json) · [C fresh D0](../../.verification/phase2b/ab-short/d0-128-fresh-C/summary.json)

## Controlled overflow ONNX CPU

| Metric | A | B | C |
|---|---:|---:|---:|
| Overflow median [min–max], MAD, n, giây | 10,726 [10,182–11,052], 0,326, 5 | 10,434 [10,050–10,806], 0,283, 5 | 10,346, n=1 |
| Reopen median [min–max], MAD, n, giây | 0,195 [0,164–0,222], 0,022, 5 | 0,197 [0,144–0,202], 0,005, 5 | 0,193, n=1 |
| Planner thực thi overflow / reopen | 30 / 5 | 15 / 2 | 30 / 5 |
| Warning collections overflow / reopen | 4 / 1 | 4 / 1 | 4 / 1 |
| Warning collection overflow, giây | 0,487 | 0,448 | 0,494 |
| Init / inference overflow | 1 / 4 | 1 / 4 | 1 / 4 |

Hai trial trên mỗi lượt có cùng SHA-256 và quyền chọn. Trial bị loại luôn được dọn. Trial được áp dụng giữ đúng receipt, WAV đã đo và đầu ra sau reopen, với 0 init và 0 infer khi mở lại. Warning items, budget đã dùng, timing receipts và trạng thái cuối khớp cả 11 lượt. Đây là độ trễ controlled trial trên fixture nhỏ với model thật và phản hồi rút gọn cố định. [Raw runs](../../.verification/phase2b/ab-overflow) · [So parity](../../.verification/phase2b-overflow-parity.log)

## Chạy lại và giới hạn

Chạy các suite nối tiếp với label mới. Snapshot baseline, fixture D0, Python/FFmpeg và ONNX CPU local cần có cùng cấu hình khi so phiên bản. Các kỳ vọng về E2E video hoặc IPC phía ứng dụng cần phép đo riêng. Fixture 2.696 và 5.000 cue **NOT_RUN**. Đợt này dùng 1.300 cue cho cổng quy mô và dành các cặp còn lại cho workload đổi thật.

```powershell
$phasePython = (Resolve-Path -LiteralPath '.dev/venv/Scripts/python.exe').Path
foreach ($phaseSuite in 'gate', 'compare', 'scale', 'independent', 'short', 'overflow') {
    & $phasePython -X utf8 -B scripts/benchmark-phase2b.py --suite $phaseSuite --label "verify-$phaseSuite"
}
```

So nguyên payload D0 khi chạy reference và memo trên cùng đường dẫn xác nhận 3/3 views giống tuyệt đối, gồm cả assessment key chứa receipt path. [D0 reference parity](../../.verification/phase2b-d0-view-parity.log)
