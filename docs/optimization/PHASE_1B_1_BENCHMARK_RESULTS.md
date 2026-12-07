# Phase 1B.1 — Kết quả benchmark Hy-MT

## Cấu hình và ngưỡng

Windows, Intel Core i5-14400F, tổng RAM Windows nhận được 15,84 GiB theo `GlobalMemoryStatusEx`, RTX 3050 6.144 MiB với driver 610.88. Python 3.11.9, Node 22.22.3, ONNX Runtime 1.32.0, VieNeu 3.8.3, faster-whisper 1.2.1 và CTranslate2 4.8.5. Daemon Ollama portable báo 0.40.16. GGUF Hy-MT3 1.8B Q8_0 dùng manifest `558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6`. Trình chạy llama-server ghi build `6c01da627`, tương ứng file SHA-256 `740af7a7897cc7848cc9d8ee58e91889c10341f364c437f9b62bf4e254b4e7ac`. [Identity tự ghi](../../.verification/phase1b1-hy-mt/reproduce/identity.json) · [Runner log](../../.verification/phase1b1-hy-mt/reproduce/direct-A-1.log)

Giữ ngưỡng Phase 1B trước khi xem C. Main cho phép mức tăng median tối đa `max(1 s, 10% median A, 2×MAD A)`. Repair cần cải thiện median vượt `max(10% median A, 2×MAD A)`, có đủ commit và đạt chất lượng. Cùng bản sao model, input, backend GPU và máy được dùng qua các lượt chạy tuần tự và đảo thứ tự giữa block. Đo peak working set của **Python worker**, VRAM toàn card qua `nvidia-smi`, KV GPU do runner ghi và tổng VRAM model theo `/api/ps`. Peak RAM của toàn cây Ollama chưa được lấy mẫu. [Ngưỡng Phase 1B](HYMT_SESSION_DESIGN.md#ngưỡng-đo-đã-chốt-trước-b) · [Cách tổng hợp](../../scripts/summarize-phase1b1.py#L72)

| Ký hiệu | Luồng đo |
|---|---|
| A | Snapshot code sau Phase 1A, rollback cũ làm nguội runner mỗi cue trong bài warning. |
| B | Phase 1B, opt-in với lease độc quyền đã kiểm tra. |
| C4 / C8 / CE | Candidate trong harness qua luồng app. Cố định 4.096 / 8.192 hoặc adaptive chỉ tăng. |
| D | App hiện tại, selector chưa đặt, chạy policy TTL dùng chung. |
| Z/J/P/W/X/T | `0` dùng chung / `1` dùng chung / dùng chung pre-resident / độc quyền nhưng pre-resident / `0` độc quyền bắt đầu nguội / TTL hết tự nhiên giữa hai cue. |

Daemon thí nghiệm luôn là daemon riêng trên loopback và model store được xác minh hash. Với nhóm D/Z/J/P/T, app worker không được cấp lease độc quyền. Harness giữ quyền khởi tạo, reset giữa các treatment và đóng daemon của chính mình. Các ca app và direct lưu bằng chứng synthetic trong scratch. [Thiết lập](../../scripts/benchmark-phase1b1.py#L179) · [Quyền owner](../../scripts/benchmark-phase1b1.py#L30)

## Production default, opt-in và rollback

Mỗi hàng policy dùng một lượt 10 cue, riêng T có hai cue. Metadata là số `/api/tags` trong đoạn đo. Unload là lệnh xuất phát từ app worker. Model trước/sau lấy từ `/api/ps`. T bao gồm khoảng chờ TTL cố ý nên thời gian của nó chỉ dùng cho kiểm chứng lifecycle.

| Policy | Wall | Load | Tags | Unload | Resident trước → sau | Cue 9 |
|---|---:|---:|---:|---:|---|---|
| D, unset | 7,315 s | 1 | 20 | 0 | 0 → 1 | Lý |
| Z, `0` | 7,258 s | 1 | 20 | 0 | 0 → 1 | Lý |
| J, `1` dùng chung | 7,038 s | 1 | 11 | 0 | 0 → 1 | Lý |
| P, `0` và dùng chung pre-resident | 5,669 s | 0 | 20 | 0 | 1 → 1 | Lý |
| W, `1` và độc quyền pre-resident | 5,499 s | 0 | 11 | 0 | 1 → 1 | Lý |
| X, `0` và độc quyền cold-per-cue | 24,585 s | 10 | 30 | 10 | 0 → 0 | Lin |
| T, unset và chờ TTL giữa cue | 15,302 s | 2 | 4 | 0 | 0 → 1 | N/A |

Ở T, harness thấy `/api/ps` về rỗng trước khi gửi chat thứ hai. Model cuối vẫn resident theo TTL mới. Ở P/W, worker được quan sát giữ model đã resident từ trước. Đến cuối scope D/Z/J/P không có forced unload. `0` phục hồi granularity của scope, còn active runner và cache trên daemon dùng chung có thể tồn tại giữa hai cue. [D](../../.verification/phase1b1-hy-mt/policy/policy-D/summary.json) · [Z](../../.verification/phase1b1-hy-mt/policy/policy-Z/summary.json) · [X](../../.verification/phase1b1-hy-mt/policy/policy-X/summary.json) · [T](../../.verification/phase1b1-hy-mt/policy/policy-T/summary.json)

Case P ghi `expires_at` trước/sau từ `22:26:27.563` thành `22:25:58.943` dù worker không gửi unload. Request `10s` thay TTL của cùng runner trước đó được preload với `45s`. Scheduler Ollama cập nhật `sessionDuration` trên runner đang dùng chung theo request tới. TTL hiện hành có thể rút ngắn thời gian giữ idle của lượt client trước. [Case P](../../.verification/phase1b1-hy-mt/policy/policy-P/summary.json) · [Ollama `useLoadedRunner`](https://github.com/ollama/ollama/blob/v0.40.16/server/sched.go#L486-L505)

## Repair 20 cue luân phiên context

Mỗi nhánh có **3 lượt**, 60 chat để tính p50/p95. Thời gian theo giây. Load tính cả cold start, reload tính những lần load sau lần đầu. Mỗi lượt giữ 20 commit và một cue manual nguyên vẹn.

| Nhánh | Median | Min–max | MAD | So với A | Load / reload | Tags / version / ps | Gate |
|---|---:|---:|---:|---:|---|---|---|
| A · dynamic cold | 70,589 | 69,166–71,806 | 1,217 | Mốc | 20 / 19 | 59 / 0 / 20 | Baseline có lỗi tên/đoạn thừa |
| B · dynamic opt-in | 74,404 | 74,015–77,381 | 0,389 | +5,4% | 17 / 16 | 22 / 1 / 22 | FAIL tốc độ |
| C4 · fixed 4.096 | 33,733 | 33,708–35,844 | 0,026 | −52,2% | 1 / 0 | 22 / 1 / 22 | FAIL chất lượng |
| C8 · fixed 8.192 | 33,932 | 33,788–35,799 | 0,144 | −51,9% | 1 / 0 | 22 / 1 / 22 | FAIL chất lượng |
| CE · adaptive chỉ tăng | 40,062 | 38,744–42,377 | 1,317 | −43,2% | 2 / 1 | 22 / 1 / 22 | FAIL chất lượng |
| D · dynamic default shared | 79,076 | 77,791–88,920 | 1,285 | +12,0% | 17 / 16 | 40 / 20 / 20 | FAIL tốc độ |

| Nhánh | Commit đầu / cuối (s) | Chat p50 / p95 (s) | Tổng load / prefill / decode (s) | Cue/s / tok/s | Peak VRAM card / RSS Python (MiB) |
|---|---|---|---|---|---|
| A | 3,600 / 70,476 | 3,222 / 3,729 | 37,291 / 2,332 / 27,948 | 0,28 / 64,23 | 3.596 / 104,9 |
| B | 3,592 / 74,310 | 3,894 / 4,297 | 43,303 / 2,094 / 26,193 | 0,27 / 68,64 | 3.721 / 103,6 |
| C4 | 3,754 / 33,537 | 1,361 / 3,292 | 1,911 / 1,262 / 27,474 | 0,59 / 65,34 | 3.566 / 105,1 |
| C8 | 4,079 / 33,764 | 1,365 / 3,594 | 2,206 / 1,272 / 27,465 | 0,59 / 65,35 | 3.895 / 104,9 |
| CE | 3,956 / 39,902 | 1,396 / 4,262 | 4,775 / 1,398 / 30,778 | 0,50 / 65,86 | 3.516 / 103,9 |
| D | 3,709 / 78,978 | 4,027 / 5,825 | 45,909 / 2,237 / 28,105 | 0,25 / 63,97 | 5.125 / 104,0 |

B giữ 3 prefix cache hit trên 20 request, C4/C8 giữ 19 và CE giữ 18. Log cấp phát CUDA KV **128 / 256 / 512 MiB** cho context 2.048 / 4.096 / 8.192. Các request có `num_predict=512` trong mixed-20. Không thấy prompt truncate trong log, output dừng do length, OOM, retry hoặc fallback ở các lượt này. VRAM toàn GPU gồm tải nền. Case D có một lượt đạt 5.125 MiB và chậm hơn hai lượt còn lại. So sánh giữ cả dữ liệu đó và báo khoảng biến thiên. [Số liệu mixed-20](../../.verification/phase1b1-hy-mt/summary.json) · [Runner, context và chất lượng](HYMT_CONTEXT_STRATEGY.md)

Trong **3/3** lượt mỗi phương án C4/C8/CE, cue 9 thêm nội dung về máy bơm và Van A. A/B/D cùng lượt không thêm hai câu đó vào cue 9. A đã có lỗi tên tại cue 9 và 17 và nội dung thừa tại cue 17. Tối ưu context làm giảm reload song không đạt gate. [Mẫu cue 9 của C4](../../.verification/phase1b1-hy-mt/policy/mixed-3-C4/summary.json) · [Mẫu A](../../.verification/phase1b1-hy-mt/policy/mixed-3-A/summary.json)

## Main translation và warm artifact

Ba lượt mỗi nhánh với 20 cue, 60 chat để tính p50/p95. Context thực tế 2.048. A/B/D đều một load, 20 chat, 20 commit và mọi bản dịch lưu giống nhau giữa các nhánh trong từng block. B cao hơn A **2,5%**, D **2,6%**, trong ngưỡng khoảng 3,087 s. Reopen artifact ở cả **9/9** lượt gọi một `/api/tags`, 0 chat và 0 load. Candidate C trượt chất lượng ở repair và không chạy qua main. [Tổng hợp](../../.verification/phase1b1-hy-mt/summary.json) · [Mẫu reopen D](../../.verification/phase1b1-hy-mt/policy/main-3-D/summary.json)

| Nhánh | Wall median (s) | Min–max (s) | MAD (s) | Tags / version / ps | Commit đầu / cuối (s) | p50 / p95 chat (s) | Load / prefill / decode (s) | Cue/s / tok/s |
|---|---:|---:|---:|---|---|---|---|---|
| A | 30,874 | 30,762–31,048 | 0,112 | 2 / 0 / 1 | 3,813 / 30,784 | 1,352 / 1,724 | 1,903 / 0,478 / 26,554 | 0,65 / 62,97 |
| B | 31,651 | 31,122–31,789 | 0,138 | 22 / 1 / 22 | 3,824 / 31,552 | 1,349 / 1,792 | 1,915 / 0,481 / 26,973 | 0,63 / 61,99 |
| D | 31,675 | 31,603–32,016 | 0,072 | 21 / 1 / 20 | 3,835 / 31,603 | 1,380 / 1,741 | 1,895 / 0,479 / 26,933 | 0,63 / 62,08 |

Peak VRAM A/B/D lần lượt **3.611 / 3.587 / 3.633 MiB**, peak Python **87,3 / 87,9 / 89,8 MiB**. Canary app cố định 2.048 trên bốn cue ngắn có **4,371 s**, 1 load, 6 tags và 4 commit trong một lượt. Lợi ích với các cue tương thích tương đương kết quả Phase 1B trên workload nhỏ, chưa thể dùng làm điều kiện bật mặc định. [Case compatible-C2](../../.verification/phase1b1-hy-mt/policy/compatible-C2/summary.json) · [A/B 4 cue Phase 1B](PHASE_1B_BENCHMARK_RESULTS.md)

## Corpus 100 cue Anh và Trung

Mỗi nhánh có 100 chat trực tiếp và cặp đối chiếu cùng payload. Cold có 100 request khởi đầu nguội. Warm có 10 request khởi đầu nguội và 90 request có prefix cache hit. Các số này là thời gian HTTP. [Tổng hợp corpus](../../.verification/phase1b1-hy-mt/summary.json) · [Đánh giá nội dung](HYMT_QUALITY_ROOT_CAUSE.md#corpus-đối-chiếu-100-cue)

| Nhánh | p50 / p95 (s) | Min–max (s) | MAD (s) | Cờ lexical | Lỗi HTTP/rỗng/length |
|---|---|---|---:|---:|---:|
| Cold | 2,306 / 3,065 | 1,974–4,128 | 0,154 | 20/100 | 0 |
| Warm | 0,302 / 2,370 | 0,126–7,997 | 0,053 | 19/100 | 0 |

Peak VRAM toàn GPU là **3.496 MiB**. 11 cặp khác văn bản và không có cờ lexical mới, nhưng review phát hiện lỗi có sẵn ở cả hai nhánh và một câu warm mơ hồ về sắc thái phủ định. Riêng đợt sửa 10 cue vẫn tái hiện lỗi Lin/Lý. Chênh lệch latency corpus chưa đáp ứng quality gate. [Review corpus và giới hạn](HYMT_QUALITY_ROOT_CAUSE.md#corpus-đối-chiếu-100-cue)

## Ownership và bàn giao VieNeu ONNX CPU

Mỗi policy có một lượt với cùng cue tiếng Anh. `stage_translate()` hoàn tất scope trước `stage_synthesize()`. Hai lượt đều ghi đúng backend CPU và tạo một WAV đạt `voices_valid()`, ở 48 kHz. Số frame lần lượt là 84.480 và 76.800. Đây là phép kiểm bàn giao, chưa đo bản đọc tương đương hay baseline tăng tốc VieNeu. [Private B](../../.verification/phase1b1-hy-mt/handoff/tts-B/summary.json) · [Shared D](../../.verification/phase1b1-hy-mt/handoff/tts-D/summary.json)

| Policy | Model tại điểm vào VieNeu / sau lượt | Peak VRAM (MiB) | Peak RSS Python (MiB) | WAV |
|---|---|---:|---:|---|
| B · lease độc quyền, ban đầu nguội | 0 / 0 | 4.226 | 1.184,5 | Hợp lệ |
| D · TTL dùng chung | 1 / 1, `/api/ps` báo 2.094.289.386 byte VRAM tại điểm bàn giao | 4.237 | 1.180,0 | Hợp lệ |

Marker close đứng trước điểm vào TTS khoảng **99 ms** ở B và **1,35 ms** ở D. CPU synthesis chạy được khi Hy-MT còn resident. Trong Phase 1B, Whisper CUDA đã được xác nhận giải phóng trước chat Hy-MT. Test hồi quy hiện tại vẫn kiểm ranh giới đó. CUDA TTS cần đo VRAM đã thu hồi và headroom trước load riêng. [Trace B](../../.verification/phase1b1-hy-mt/handoff/tts-B/tts-handoff.trace.json) · [Trace D](../../.verification/phase1b1-hy-mt/handoff/tts-D/tts-handoff.trace.json) · [Whisper CUDA Phase 1B](PHASE_1B_BENCHMARK_RESULTS.md#handoff-và-mức-sử-dụng-tài-nguyên)

## Tái lập

Từ root repo với Python môi trường ứng dụng và quyền loopback. Các label là thư mục scratch mới. Dùng `--label policy` cho policy gốc hoặc truyền `--reference` theo đường dẫn của lượt mixed-20 đã capture. Chạy tuần tự. Root tổng hợp mặc định tìm các thư mục `reproduce`, `policy`, `corpus`, `runner`, `handoff` theo tên chiến dịch đã dùng.

```powershell
$phasePy = '.\.dev\venv\Scripts\python.exe'
& $phasePy -X utf8 -B scripts\benchmark-phase1b1.py --suite quality --label reproduce
& $phasePy -X utf8 -B scripts\benchmark-phase1b1.py --suite policy --label policy
& $phasePy -X utf8 -B scripts\benchmark-phase1b1.py --suite corpus --label corpus
& $phasePy -X utf8 -B scripts\benchmark-phase1b1.py --suite runner --label runner --reference .verification\phase1b1-hy-mt\policy\mixed-1-A\summary.json
& $phasePy -X utf8 -B scripts\benchmark-phase1b1.py --suite handoff --label handoff
& $phasePy -X utf8 -B scripts\summarize-phase1b1.py .verification\phase1b1-hy-mt
```
