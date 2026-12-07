# Phase 0 — Baseline đo được

Ngày 06/12/2026, Windows, NVIDIA RTX 3050 6.144 MiB VRAM, driver 610.88. Base commit `20b95c84659e60bc65bb4890e35e3f47828e882a` với instrumentation Phase 0 trong working tree. Python 3.11.9, faster-whisper 1.2.1, CTranslate2 4.8.5, PyAV 18.1.0, VieNeu 3.8.3, ONNX Runtime 1.32.0, FFmpeg 9.0.2 essentials. Lượt dịch lịch sử dùng Ollama 0.40.16 với Hy-MT3 1.8B Q8_0, model digest `558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6`. Không đổi lựa chọn backend của ứng dụng.

## Trạng thái và cách tái lập

Các bảng D0, D1 và D5 ghi lượt Phase 0 gốc. Phase 0.1 đã bổ sung Whisper nhiều cửa sổ, VieNeu nhiều pass và Hy-MT live ở phần [Baseline bổ sung](#baseline-bổ-sung-phase-01).

Phase 1A chụp baseline Whisper mới trên snapshot Phase 0.1, với A/B tuần tự cùng runtime và input. Repair-only ba cửa sổ có median A **30,486 s** và **3 constructor**, B **16,100 s** và **1 constructor**. ASR chính ba chunk + hai repair, median A **33,798 s**, B **22,335 s**. Phần benchmark Phase 0.1 có tải GPU chồng lấn được giữ làm lịch sử riêng. [Kết quả và trace Phase 1A](PHASE_1A_BENCHMARK_RESULTS.md)

Phase 1B chụp baseline Q8_0 mới bằng Ollama cô lập từ snapshot Phase 1A. Đợt sửa 4 cue giảm từ **9,845 xuống 4,252 s** median, **4 xuống 1 load** và **11 xuống 6 metadata lookup**. Dịch chính 20 cue dài giữ một load, **30,001 → 31,297 s** median. Chia sẻ qua đợt warning là opt-in, với cổng chất lượng tên riêng và điều kiện runner `num_ctx` được báo độc lập. [Kết quả, lệnh và giới hạn Phase 1B](PHASE_1B_BENCHMARK_RESULTS.md)

| Case | Trạng thái | Dữ liệu đã đo |
|---|---|---|
| D0 | PASS cho re-export warm artifact | Bản sao project 128 cue, 351,133 s, 1080×1920, hard sub, 4 span co giãn, libx264. SHA-256 của nguồn đã chuẩn bị là `49e893bb68e5c0bba197353c9a499b80429536b6527ee2e993aef898e1ef78f9`. Bản sao giữ WAV/receipt đã đo và được xác minh lại trước xuất. |
| D1 | PASS cho pipeline synthetic có bản dịch nhập | Clip 300 s, 3 cue nhận dạng, Whisper `large-v3-turbo` CUDA INT8/FP16, VieNeu v3 Turbo ONNX/CPU, stream copy. SHA-256 nguồn `391fe09aa01bf435ddb4b6ca232d1209b6ef7a5f4d6d5cc45e44d1cd6522b00e`. Warm artifact re-export và save một đoạn đã được đo. |
| D5 | PASS | 5 mẫu projection trong process, 1 request CLI theo mỗi cỡ 128/1.300/2.696/5.000 cue. Các cue tổng hợp có cùng lời thử. |
| Hy-MT cold/warm live và nhiều cue repair live | PASS trong lượt cô lập được cấp quyền Phase 0.1 | Sandbox mặc định chặn loopback, lượt benchmark riêng được cấp quyền và tự khởi động daemon cô lập. Số liệu ở phần Phase 0.1. |
| D2, D3, D4 độc lập, D6 A/B và lặp E2E | NOT_RUN | Chưa đo các fixture dài/nhiều speaker, số span elastic lớn, đối chiếu NVENC, hoặc nhiều lượt trên cùng D0. D0 hiện có hard sub + 4 span và D1 có copy, chưa thay được corpus. |

Chạy từ root repo. D0 đọc project chỉ định, copy sang `.verification/p0-d0-*`, giữ source chỉ đọc và rebase khóa alignment theo đường dẫn trong bản sao sau khi đối chiếu receipt. D1 copy các weight/runtime đã cài sang scratch để chạy ASR/TTS thật. D5 tạo fixture manifest độc lập. Mỗi lần chạy tạo thư mục mới với `summary.json` và tệp `*.trace.json`. Kết quả raw thuộc workspace cục bộ, không nằm trong Git.

```powershell
$py = '.dev/venv/Scripts/python.exe'
$project = Get-ChildItem -LiteralPath '.dev/projects' -Filter project.json -Recurse -File |
  Where-Object { $_.DirectoryName -like '*-e2365ba5' } |
  Select-Object -First 1 -ExpandProperty DirectoryName
& $py -X utf8 -B scripts/benchmark-phase0.py d5
& $py -X utf8 -B scripts/benchmark-phase0.py d0 --project "$project"
& $py -X utf8 -B scripts/benchmark-phase0.py d1
```

## D0 — xuất lại bản sao dự án

| Metric | Kết quả |
|---|---:|
| Wall-clock command export | **218,299 s** |
| Stage mux, gồm xác minh và công bố | **212,474 s** |
| Tiến trình FFmpeg libx264, gồm filter và mux | **211,179 s** |
| Validation sau FFmpeg | **0,629 s** |
| Lượt đo audio, tổng thời gian inclusive | **0,187 s**, 118 miss và 472 hit |
| Lưu manifest | **5 lần**, tổng **3,958 s** gồm phần chuẩn hóa đường dẫn/lưu |
| Dựng project view / serialize stdout | **0,915 s** / **0,148 s** |
| JSONL pipe | **415 event/result**, **8.802.484 byte** thực đọc |
| Python peak working set / GPU toàn thiết bị | **134,73 MiB** / trước **826**, đỉnh lấy mẫu **942**, mẫu cuối **909 MiB** |
| Output | **205.651.810 byte**, SHA-256 `56fd90ffe4030307de247cc24f52e6ac73926818a1cc1b729e4a86368baa95d8` trùng bản đã xuất trước Phase 0 |

Manifest của project thật giữ nguyên SHA-256 theo kiểm tra harness. D0 không gọi inference ASR/Hy-MT/TTS trong re-export. Khoảng **97% wall-clock** ở tiến trình FFmpeg tích hợp. Giá trị **128,328 s** từ lượt trước là dữ liệu khác thời điểm, chưa phải cặp A/B về overhead Phase 0. Source preparation clip thật **~691,6 s** là bằng chứng lịch sử theo timestamp tệp, đo lại riêng trên D1 synthetic dưới đây. Không cộng số liệu lịch sử vào re-export để gọi là E2E. [D0 summary cục bộ](../../.verification/p0-d0-323mzijs/summary.json) · [D0 trace cục bộ](../../.verification/p0-d0-323mzijs/d0-reexport.trace.json)

## D1 — clip tổng hợp 5 phút

Một nguồn 320×180 đơn giản, audio tạo từ sample preview VieNeu trong scratch. Thời gian chuẩn bị fixture/model file và seed voice nằm ngoài đồng hồ E2E. E2E chạy một mạch **28,548 s** từ `create_project` đến output đầu tiên. In-scope sau `create_project` là **26,692 s**, bao gồm import bản dịch cố định. Đây là baseline có FFmpeg, ASR và TTS thật, không bao gồm inference Hy-MT.

| Metric | Kết quả |
|---|---:|
| Chuẩn bị nguồn | **1,526 s** trong `create_project`, tổng command **1,843 s** |
| Probe / extract / ASR body | **0,038 s / 0,153 s / 14,410 s** |
| ASR kiểm weights / nạp model | **1,314 s / 4,473 s**. Một lần load, CUDA INT8/FP16 |
| ASR decode/chuẩn bị SDK / iterator inference và dựng cue / WAV tạm | **1,598 s / 2,505 s / 0,013 s**. Các mục này không bao phủ toàn bộ thời gian provider |
| ASR tài nguyên | Python peak working set **2.160,81 MiB**. GPU toàn thiết bị mẫu đầu **1.048**, đỉnh **2.046**, mẫu cuối **920 MiB**. Mẫu cuối không chứng minh chính xác thời điểm tài nguyên được giải phóng |
| Import bản dịch | **0,471 s** wall. Validate text **0,052 s**, persist artifacts **0,004 s**, metadata HTTP bị giới hạn. Không có chat inference |
| TTS body | **7,575 s** cho 3 WAV, gồm init **3,488 s**, infer **3,853 s**, ghi WAV **0,009 s**. Ba đầu ra có **188.160 frame PCM 48 kHz**. RTF inference **0,98**, RTF cả pass **1,93** |
| TTS lạnh của fixture seed | Load CPU **5,681 s**, text preflight **0,287 s**, infer **3,165 s**, ghi WAV **0,005 s**, Python peak **1.264,47 MiB**. TTS chính nạp một lần, các cue tiếp theo dùng cùng instance |
| Alignment / mux | **0,116 s / 1,853 s**. Lane copy của FFmpeg **1,704 s** và validation **0,055 s** |
| Re-export warm artifact | **2,582 s** wall, FFmpeg copy **1,563 s**, không nạp model. Có bật đối chiếu packet |
| Lưu bản sửa tay một đoạn | **0,660 s** wall, validate **0,310 s**, lưu manifest **0,048 s** inclusive. Không phát sinh TTS hoặc dịch |

D1 chỉ có ba cue được nhận dạng và là đoạn nói tổng hợp, nên RTF riêng TTS có mẫu số là audio thực được sinh. Whisper dùng model CTranslate2 có biên nhận SHA-256 `e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da`. FFprobe ghi cùng **3.600 packet hình** ở nguồn và cả hai bản xuất, với SHA-256 của danh sách packet hash giống nhau. D1 không phải benchmark độ chính xác ASR hoặc chất lượng Hy-MT. [D1 summary cục bộ](../../.verification/p0-d1-3xcgimib/summary.json) · [D1 trace ASR](../../.verification/p0-d1-3xcgimib/d1-asr.trace.json) · [D1 trace TTS/align/mux](../../.verification/p0-d1-3xcgimib/d1-tts-align-mux.trace.json)

## D5 — snapshot, serialization và biên IPC

| Cue | Dựng view và encode, median 5 mẫu | Parse cùng snapshot, median | UTF-8 thực qua CLI `get_job` | Wall command |
|---:|---:|---:|---:|---:|
| 128 | 16,7 ms | 1,1 ms | 202.197 B | 352,1 ms |
| 1.300 | 138,7 ms | 12,1 ms | 2.037.996 B | 488,8 ms |
| 2.696 | 546,8 ms | 44,5 ms | 4.227.318 B | 620,4 ms |
| 5.000 | 914,7 ms | 74,1 ms | 7.844.598 B | 785,1 ms |

`get_job` phát một result. Với fixture 2.696 cue, trace CLI của request riêng ghi `Jobs.view` **282,1 ms**, JSON encode **35,0 ms** và pipe write **17,3 ms**. Mẫu in-process và process mới không cùng cache/scheduling, nên so trong từng cột. Mốc launch đến dòng đầu module Python của D5 khoảng **75–87 ms**. Đây là byte và chi phí CLI, còn Rust parse/forward, IPC Tauri và WebView paint chưa đo. Trace raw được thu trước khi chuẩn hóa bộ đếm CRLF, bảng dùng byte đo trực tiếp từ pipe. Test hiện tại đối chiếu cả byte CRLF. [D5 summary cục bộ](../../.verification/p0-d5-7c_ab94u/summary.json)

## Xếp hạng theo bằng chứng

1. **D0 re-export hard sub/elastic** — encode, các bộ lọc và mux của cùng tiến trình là phần lớn thời gian. Có căn cứ để benchmark encoder/copy, chưa có căn cứ tách thời gian riêng của filter và encoder.
2. **Hy-MT ở lượt xử lý mới có dịch** — trong log gần nhất có **85,597 s decode** trên **98,547 s HTTP**, load khoảng **4,040 s**. Lượt cold bất thường trước đó có cấu trúc khác. Session reuse đáng đo cho các lượt sửa nhiều cue, không phải lời hứa cho tốc độ decode lượt dịch chính. [Số liệu lịch sử](CODEBASE_AUDIT.md#chi-tiết-bằng-chứng-định-lượng)
3. **Model và TTS ở lượt lạnh** — D1 nạp Whisper **4,473 s**, còn VieNeu nạp CPU **3,488 s** và infer **3,853 s** cho ba cue. Lời gọi Whisper chính nạp đúng một instance trong fixture này. Chưa đo nhiều cửa sổ repair với model thật ở Phase 0.
4. **Snapshot/IPC tại N lớn** — D5 một result khoảng 4,23 MB với 2.696 cue. D0 xuất lại 128 cue phát khoảng 8,80 MB tổng qua CLI. Đây là bằng chứng cho write/update amplification, chưa có WebView trace để lượng hóa jank.

Toàn ứng dụng có thể còn bị chi phối bởi **chuẩn bị nguồn** đối với video phụ đề dính, như lượt lịch sử 691,6 s. Phần đó nằm ngoài thứ tự thay đổi được duyệt, nên Phase 0 không đưa ra phần trăm tăng tốc toàn ứng dụng.

## Giả thuyết và phép đo còn thiếu

| Kiểm tra | Trạng thái | Kết luận |
|---|---|---|
| Cold load là nguyên nhân duy nhất khiến Hy-MT chậm | FAIL | Log mới bác bỏ. Decode chiếm phần lớn wall HTTP ở lượt đó. |
| Mỗi đoạn VieNeu phải nạp model lại trong cùng pass | FAIL | D1 có ba WAV mới, một lần init CPU. Có thể có nhiều lần init khi đi qua các pass/nhánh khác nhau. |
| Re-export đã có cache phải chạy lại TTS/ASR | FAIL | D0/D1 reuse artifact hợp lệ, không sinh TTS/ASR mới ở re-export. |
| Perf trace làm đổi stdout contract hoặc output D0 | PASS | Test parity JSONL và SHA-256 output D0 kiểm tra đường có trace. Chưa chạy đối chiếu full quality corpus. |
| LLM residency theo cue, cold/warm và multi-repair inference thật | PASS ở Phase 0.1 | Đã đo thật trong phiên được cấp quyền. Pause/resume và cancel đa cue vẫn kiểm chứng ở mức regression. |
| Đo tách FFmpeg audio mix/filter/encode/mux, decode SDK thuần, VRAM đúng thời điểm release, RSS cây tiến trình và UI WebView | NOT_RUN | Cần trace/harness chuyên biệt. Phase 0 chỉ có span kết hợp, sampler theo giây, Python working set và bytes/parse từ CLI. |
| CUDA TTS/NVENC A/B, Q4_K_M inference | NOT_RUN | Dành cho Phase 3 hoặc benchmark model được phê duyệt. Runtime CUDA TTS và GGUF thấp hơn chưa được chuẩn bị cho phép so sánh. |

## Baseline bổ sung Phase 0.1

### Whisper nhiều cửa sổ

| Chỉ số | Kết quả |
|---|---:|
| Cửa sổ / load `WhisperModel` | **3 / 3** |
| Tổng repair, gồm crop, provider và commit | **103,139 s** |
| Tổng load model / đọc và kiểm tra weight | **69,053 s / 4,673 s** |
| Temporary WAV I/O / inference và dựng cue | **0,018 s / 10,074 s** |
| VRAM toàn thiết bị mẫu đầu / đỉnh / mẫu cuối | **2.631 / 5.661 / 4.520 MiB** |
| Nội dung và identity | `large-v3-turbo`, CUDA INT8/FP16, SHA-256 `e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da`. Ba cửa sổ `[0, 4]`, `[29,5, 34]` và `[59,5, 64]` giây, 15 word timestamps mỗi cửa sổ. Giữ ID `1`, `2`, `3`. |

Fixture cắt từ D1 synthetic và chạy đường source repair thật với cùng cấu hình decoder/VAD của provider. Summary giữ lời nhận dạng, các mốc từ, đầu vào, đầu ra và tình trạng từng cue. Sampler lấy mẫu khoảng mỗi giây trên toàn GPU. Có tải khác đồng thời trong lượt lấy mẫu, bao gồm benchmark Hy-MT vào một phần thời gian này. Peak và mẫu cuối trong bảng là mức của thiết bị, chưa suy ra riêng VRAM giữ lại của Whisper. Thời gian provider có các phần ngoài các span con trong bảng. [Summary](../../.verification/p0-whisper-repair-d5h59s15/summary.json) · [Trace](../../.verification/p0-whisper-repair-d5h59s15/whisper-three-windows.trace.json)

### Hy-MT live trên daemon cô lập

Ollama `0.40.16`, Hy-MT3 1.8B Q8_0, digest `558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6`, identity prompt `hy-mt-direct-1`, context 2.048 token theo payload thực. Dùng tám cue tiếng Anh tổng hợp về cùng chủ đề và bốn cue lấy từ fixture này để thử warning. Cold và warm dùng cùng payload. Main gọi `stage_translate`; warning gọi `_repair_warning_inputs` và giữ chính sách context của retranslation từng cue. Số lần load xác nhận từ log runner `model loaded` và đối chiếu API timing. [Summary](../../.verification/p0-hy-mt-live-j0mp3gzd/summary.json) · [Log daemon](../../.verification/p0-hy-mt-live-j0mp3gzd/ollama.log)

| Lượt | Wall / HTTP chat tổng | Chat / load / metadata | Load / prefill / decode cộng dồn | Median HTTP | Cue/s / decode tok/s |
|---|---:|---:|---:|---:|---:|
| Cold 1 cue | 62,679 / 62,679 s | 1 / 1 / 0 | 35,977 / 26,125 / 0,534 s | 1 mẫu | 0,016 / 29,99 |
| Warm 1 cue | 0,597 / 0,597 s | 1 / 0 / 0 | 0,068 / 0,030 / 0,469 s | 1 mẫu | 1,675 / 34,14 |
| Main 8 cue | 22,979 / 21,126 s | 8 / 1 / 2 | 4,145 / 13,833 / 2,971 s | 0,482 s | 0,348 / 41,06 |
| Warning 4 cue | 16,224 / 14,984 s | 4 / 4 / 12 | 12,612 / 0,540 / 1,717 s | 3,482 s | 0,247 / 41,34 |

- **Persistence và serialization.** Main lưu manifest 10 lần, **0,233 s**, lưu artifact dịch **0,084 s**, mã hóa 37 event mất **0,005 s** và tạo 175.014 byte. Warning lưu manifest 13 lần, **0,387 s**, lưu artifact dịch **0,033 s**, mã hóa 25 event mất **0,020 s** và tạo 267.837 byte. Đây là đường đo in-process, không gồm ghi pipe, Rust hoặc WebView. [Main trace](../../.verification/p0-hy-mt-live-j0mp3gzd/hy-mt-main.trace.json) · [Warning trace](../../.verification/p0-hy-mt-live-j0mp3gzd/hy-mt-warning-four-cues.trace.json)
- **Residency.** `/api/ps` báo `size_vram` **2.094.289.386 B** cho model khi đang chạy. Danh sách model rỗng trước cold, còn model sau cold/warm và rỗng lại sau main và đợt warning. Peak VRAM toàn thiết bị theo thứ tự cold/warm/main/warning là **5.661 / 4.438 / 4.471 / 4.459 MiB**. Mẫu đầu là 3.681 / 4.438 / 2.340 / 2.384 MiB và mẫu cuối 4.438 / 4.426 / 2.384 / 2.345 MiB. Cold và đầu main có tải GPU nền, nên số đo thời gian/đỉnh cần lặp khi máy rảnh để dùng cho A/B.
- **Giới hạn.** P95 `NOT_RUN` do thiếu ≥20 mẫu mỗi workload. Dịch toàn pipeline có Hy-MT và corpus ngoài fixture tổng hợp cũng `NOT_RUN`. Mẫu cold đầu có load/prefill cao. Trong bốn lượt sửa đã đo, load chiếm **12,612/14,984 s** HTTP chat. Số lịch sử của project thật được giữ riêng.

Sandbox mặc định xác nhận lỗi `WinError 10013` khi kết nối socket thử nghiệm tự sở hữu. Lượt trên chạy bằng quyền loopback hợp lệ và cổng tạm `127.0.0.1` có PID listener khớp tiến trình benchmark. Harness sao chép manifest và các blob được kiểm SHA-256 vào scratch, dùng cache riêng cho daemon và chỉ dừng tiến trình do harness tạo. Truy cập các tệp cài sẵn là chỉ đọc. Khi chạy lại, thực hiện từng lệnh một và đợi kết thúc trước khi chạy lệnh tiếp theo. Chạy `hy-mt-live` trong PowerShell ngoài sandbox hoặc môi trường đã cấp quyền loopback. Cần sẵn `.dev` với runtime/model đã cài và đủ chỗ trống cho các bản sao model.

```powershell
Set-Location -LiteralPath 'D:\youtube\ai-video-dubbing'
$phasePython = (Resolve-Path -LiteralPath '.dev\venv\Scripts\python.exe').Path
$phaseFixture = (Resolve-Path -LiteralPath '.verification\p0-d1-3xcgimib').Path
& $phasePython -X utf8 -B scripts\benchmark-phase0.py whisper-repair --fixture "$phaseFixture"
& $phasePython -X utf8 -B scripts\benchmark-phase0.py vieneu-passes --fixture "$phaseFixture"
& $phasePython -X utf8 -B scripts\benchmark-phase0.py hy-mt-live
```

Mỗi lệnh in thư mục scratch của lượt đo. Bộ tệp để đối chiếu gồm `summary.json`, `*.trace.json` và `ollama.log` cho case Hy-MT. Trace chỉ có counters/timers. Summary Hy-MT và Whisper có văn bản fixture tổng hợp.

### VieNeu ONNX CPU nhiều pass

| Lượt | Wall | Init / infer / WAV write | Cache / trial |
|---|---:|---|---|
| 3 cue lạnh | 33,775 s | 1 / 3 / 3, **18,488 / 13,635 / 0,018 s** | 3 WAV mới, 253.440 frame PCM 48 kHz |
| Trial được áp dụng | 16,241 s | 1 / 1 / 1, **11,338 / 3,842 / 0,005 s** | 1 trial reuse được ghi nhận, cue từ 84.480 xuống 53.760 frame |
| Pass sau trial | 0,138 s | 0 / 0 / 0 | 3 WAV chọn sẵn được dùng, gồm cùng đường dẫn và SHA-256 WAV trial |
| Shared cache | 0,183 s | 0 / 0 / 0 | 2 WAV chọn sẵn, 1 shared hit |
| Pass thay đúng 1 cue | 38,868 s | 1 / 1 / 1, **29,467 / 7,420 / 0,018 s** | 2 WAV chọn sẵn, 1 WAV mới |

Inference, retime, đo WAV và áp dụng trial đều chạy thật. Phản hồi rút gọn là fixture cố định đi qua luồng `propose_spoken_text` để phép đo này không phụ thuộc vào kết quả sinh của LLM. Trial mô phỏng một cue có `timing_overflow` với giới hạn frame định trước. Sau pass cuối dùng `voices_valid` để xác minh các WAV. Những lượt này chia sẻ máy với validation và các benchmark khác. Không dùng wall của bảng để dự đoán tốc độ tuyệt đối khi máy rảnh. [Summary và hash WAV](../../.verification/p0-vieneu-passes-kul21lac/summary.json)

### Chuẩn bị NVENC cho Phase 3

FFmpeg tại `.dev\tools\ffmpeg\bin\ffmpeg.exe` liệt kê `libx264` và `h264_nvenc`, hỗ trợ `p5`, `vbr`, `cq` và `yuv420p` cho lệnh thử. Trạng thái **PREPARED**. Chưa đo A/B hoặc khởi tạo encoder NVENC. Case cấp encoder dùng cùng clip D1, 30 giây, cùng scale, FPS, GOP và audio map. Trong Phase 3, chạy cả D0 hard-sub/elastic trên bản sao với nguyên filter graph, so chất lượng/size trước khi so tốc độ, rồi xác minh frame, PTS, sync A/V và tài nguyên.

```powershell
Set-Location -LiteralPath 'D:\youtube\ai-video-dubbing'
$phaseFfmpeg = (Resolve-Path -LiteralPath '.dev\tools\ffmpeg\bin\ffmpeg.exe').Path
$phaseFfprobe = (Resolve-Path -LiteralPath '.dev\tools\ffmpeg\bin\ffprobe.exe').Path
$phaseInput = (Resolve-Path -LiteralPath '.verification\p0-d1-3xcgimib\synthetic-5min.mp4').Path
$phaseOutput = Join-Path (Resolve-Path -LiteralPath '.verification').Path ('nvenc-ab-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $phaseOutput | Out-Null
$phaseArgs = @('-hide_banner', '-nostdin', '-benchmark', '-i', $phaseInput, '-t', '30', '-map', '0:v:0', '-map', '0:a:0', '-vf', 'scale=1920:1080:flags=bicubic,fps=30,format=yuv420p', '-g', '60', '-bf', '2', '-c:a', 'copy')
& $phaseFfmpeg @phaseArgs -c:v libx264 -preset medium -crf 18 (Join-Path $phaseOutput 'libx264.mp4')
& $phaseFfmpeg @phaseArgs -c:v h264_nvenc -preset p5 -rc vbr -cq 18 -b:v 0 (Join-Path $phaseOutput 'nvenc.mp4')
foreach ($phaseFile in (Get-ChildItem -LiteralPath $phaseOutput -Filter '*.mp4' -File)) {
    & $phaseFfprobe -v error -count_frames -show_format -show_streams -of json $phaseFile.FullName
}
```

CRF và CQ là các tham số khác nhau. Mức `18` là điểm bắt đầu khảo sát trước khi chọn cặp chất lượng/kích cỡ tương đương cho A/B.

## Baseline bổ sung Phase 1B.1

Điều kiện tái hiện lỗi tên riêng được rút xuống cùng request được phát lại sau lịch sử inference cụ thể trên Ollama 0.40.16. Cùng model manifest Q8_0 và input 10 cue, default dùng chung và selector `0` cho một load, 20 lần tra tag và vẫn trả “Bác sĩ Lý”. Đường rollback lạnh cần lease độc quyền và cho 10 load, 30 lần tra tag, 10 unload trong 24,585 s ở một lượt. Lỗi chất lượng trên fixture và thay đổi mức context là hai cổng độc lập. [Benchmark Phase 1B.1](PHASE_1B_1_BENCHMARK_RESULTS.md) · [Điều kiện tái hiện](HYMT_QUALITY_ROOT_CAUSE.md)

## Baseline bổ sung Phase 1C

Sau Phase 1B.1, controlled overflow trên VieNeu 3.8.3 ONNX CPU thực có 3 init và 4 infer qua hai vòng trial. Median A **13,366 s** và B **8,748 s** cho 5 lượt mỗi nhánh. Opt-in giữ đúng 4 infer và mọi WAV controlled khớp hash. Live Hy-MT xác nhận cả đường trial được chọn và khung chặt từ chối hai trial, với marker cleanup và sampled RAM/VRAM. D0 có 128 WAV hợp lệ, 0 init, 0 infer, wall 8,30 s. [Benchmark Phase 1C](PHASE_1C_BENCHMARK_RESULTS.md) · [Fixture D0](../../.verification/phase1c-vieneu/warm-d0/summary.json)

## Baseline bổ sung Phase 2A

Phép đo mới dùng cùng runtime Phase 1C, thêm trace con cho append và serialize event trên mỗi lượt scratch. Gate D0 có 128 append với 92 thuộc nhóm đã durable và không đổi, 1 cập nhật `speech_quality` và 35 bản ghi tiến độ sau delta. Median A qua năm lượt 11,073 s wall, 8,561 s trong synthesize, 5,360 s append inclusive. B đạt 6,694 s wall và ghi 36 record. Cả hai nhánh kiểm 128 selected WAV với 0 inference. A/B dùng cùng harness này để so trực tiếp. [Gate, số liệu và phương pháp](PHASE_2A_BENCHMARK_RESULTS.md)

## Baseline bổ sung Phase 2B

Với voice journal Phase 2A bật, gate xác nhận D0 có 15/16 preview planner lặp và synthetic 1.300 có 132/133 lặp. 128/256 lời gọi measurement D0 là lần quét PCM cần thiết, 128 còn lại là LRU hit có kiểm file identity. Profile use-case theo call site tách preview, warning collection, alignment/trial và encode event. [Baseline Phase 2B](PHASE_2B_BENCHMARK_RESULTS.md)

## Baseline bổ sung Phase 3A

Đã xác minh FFmpeg dev/bundled 9.0.2 chạy NVENC thật trên RTX 3050 và decode đầy đủ H.264. Baseline production là libx264 fast/CRF22 cho đường render. Đối chứng W0 giữ packet copy. Workload D0 xuất từ prepared video, 128 cue, bốn elastic spans, giữ nguyên filter, audio và caption. [Capability và benchmark](PHASE_3A_BENCHMARK_RESULTS.md)
