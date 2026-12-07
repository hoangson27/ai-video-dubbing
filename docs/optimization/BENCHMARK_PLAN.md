# Kế hoạch benchmark và nghiệm thu

## H. Benchmark Plan

Phase 0 bổ sung [lệnh và kết quả đã chạy](BASELINE_RESULTS.md) cùng [schema trace](PERFORMANCE_TRACE_SCHEMA.md). Khi có khác biệt giữa đề xuất trong tài liệu này và thứ tự đã duyệt, theo [thứ tự các phase](IMPLEMENTATION_PLAN.md#thứ-tự-đã-cập-nhật-sau-final-review).

Đo hai cửa sổ. **E2E** từ chọn video đến bản xuất đầu tiên, ghi riêng thời gian chuẩn bị nguồn. **In-scope** từ sau khi nguồn sẵn sàng đến bản xuất đầu tiên. Luồng xóa phụ đề đầu vào dùng cùng cấu hình giữa các biến thể. Với dự án dừng để rà soát, báo thời gian tới lần dừng và lý do, rồi đo lượt tiếp tục riêng. Mốc đến bản xuất chỉ tính cho lượt có file đã xác minh.

### Dataset và điều kiện

| ID | Dữ liệu cần chuẩn bị | Phép đo |
|---|---|---|
| D0 | Clip 351,133 s dọc 1080×1920 từ project `e2365ba5`, có nguồn đã chuẩn bị và 128 cue. Bản hiện có là bằng chứng lịch sử, dùng bản sao fixture cho A/B. | ASR/CUDA, dịch lạnh/ấm, TTS thiếu WAV/có WAV, cảnh báo, 4 span elastic và bản xuất hard sub. Tách cấu hình giữ lựa chọn hiện tại khỏi bản fixture chuẩn hóa. |
| D1 | Clip khoảng 5 phút, Anh hoặc Trung, một giọng, ít cảnh báo, có ground truth cue/timestamp. | E2E ổn định, timing dễ, compare packet copy, baseline startup. |
| D2 | 30 phút, nhiều giọng, khoảng lặng, đoạn im và nói chồng, SRT đã đối chiếu. | Voice modes, repair liên kề, VAD và mốc biên, bộ nhớ theo thời gian, vàng các vùng speaker/overlap. |
| D3 | 60 phút và biến thể nhiều câu ngắn, ít nhất 3.000 cue thực hoặc fixture tương đương. | Mất thời gian giữa cue, O(N²), journal, IPC, cancel và resume, heap/working set/WAV validation. |
| D4 | Clip nhiều đoạn vượt khung và dấu mốc liên tiếp, câu có tên, số, phủ định, thuật ngữ và take tay. Dựng thêm mẫu 0/4/100/500 elastic span nếu có đủ thời gian hợp lệ. | Số retry, WAV thử, full-vs-incremental align, độ đúng nghĩa, fps/drift, độ dài filter graph, lịch sử manual take. |
| D5 | Project tổng hợp 128/1.300/2.696/5.000/10.000 cue, chuỗi tiếng Việt và warning đại diện, key hợp lệ. | Microbenchmark snapshot/journal/IPC/DOM. Dùng cùng fixture cho mọi phương án lưu. Không diễn giải thành tốc độ inference. |
| D6 | MP4 H.264 CFR, MOV quay dọc/rotation và có start offset, MKV/VFR, video nhiều audio track, một fixture codec cần MKV và fixture SDR có tags màu. Bổ sung HDR nếu có đầu vào được hỗ trợ. | Copy/soft/hard/elastic, container fallback, VFR/PTS, seek, phụ đề, màu, limiter, NVENC/libx264, playback sau đóng gói. |

- Ghi SHA-256 input và prepared source, commit, thời điểm, model/digest/revision, driver, phiên bản Python/SDK/FFmpeg/Ollama, mode từng stage, thread count, cache class và tùy chọn nguồn/giọng/phụ đề/elastic. Dùng cùng clip và bản gốc cue, bật/tắt lựa chọn có chủ ý giữa các cặp. Hạn chế tải GPU/CPU nền khi đo, ghi mức baseline thay vì giả định tài nguyên rảnh.
- **Cold model** nghĩa là model chưa resident, xác nhận bằng trạng thái daemon hoặc phiên worker mới. Ghi riêng OS file cache đã ấm hay chưa. Cold không yêu cầu dọn cache hệ thống. **Warm model** là model đã resident cùng digest và cấu hình, các cue test vẫn chưa có kết quả cache. **Warm artifact** là đã có checkpoint/WAV hợp lệ. **Re-export** bắt đầu từ receipt align đã xác minh. **Resume** dừng tại ranh giới xác định và kiểm tra số cue đã làm lại.
- Chạy A/B xen kẽ trên fixture độc lập. D0/D1 ít nhất 5 lần hợp lệ mỗi biến thể nếu tài nguyên cho phép, chạy dài D2/D3 ít nhất 3 lần, UI/project state chạy ít nhất 10 lần. Báo median, min/max và p95 khi đủ mẫu, tách lần khởi động/ngoại lệ thay vì loại bỏ im lặng. Với D0, lưu chuỗi cold, warm và pause/resume riêng vì số liệu cũ có cold-start bất thường.
- Lấy một baseline cho build hiện tại trước khi bật bất kỳ tối ưu mới. Với test làm thay đổi giữ residency hoặc restart daemon, dùng harness cô lập đã được phê duyệt. Không unload daemon đang phục vụ người dùng hoặc gửi transcript lên dịch vụ ngoài. Chỉ làm việc trên bản sao fixture và xuất kết quả benchmark ra thư mục scratch.

### Thiết bị đo và cấu trúc bản ghi

| Metric | Ranh giới lấy số liệu |
|---|---|
| Wall-clock E2E, cold/warm và từng stage | Tauri từ click đến event đầu và kết quả cuối. Python dùng monotonic `perf_counter_ns` trước/sau từng phase. Đo riêng tạo project, scan phụ đề nguồn và prepare source, model load, preflight, inference, persist, IPC, mux và validate. Delay người dùng giữa pause/resume đi vào cột riêng. |
| Whisper | Số `WhisperModel()` khởi tạo thành công/thất bại, load ms, số cửa sổ, giây audio decode, bytes WAV tạm, decode/VAD/infer/reconcile ms, compute type và lý do CPU fallback. So thời điểm đóng với VRAM sau close. |
| Ollama | `load_duration`, `prompt_eval_duration`, `eval_duration`, `total_duration` đều ns, `prompt_eval_count`, `eval_count` theo request, wall HTTP và thời gian attach response/save tách riêng. Lưu cache token count nếu phiên bản trả. Decode tok/s = `eval_count × 10^9 / eval_duration` khi mẫu số dương. Báo aggregate theo tổng token chia tổng thời gian, kèm p95 request. Sample `GET /api/ps` ở biên và khi đo ngắn hạn, ghi digest/`size_vram`/context và log runner offload. `size_vram > 0` chỉ chứng minh có phần tải lên GPU. |
| TTS | Số lần khởi tạo CPU/CUDA, thời gian text preflight, nạp preset/backend, infer hoặc batch, WAV write, retime/copy, fingerprint và commit. RTF inference = inference wall/giây WAV thực đo; báo thêm RTF toàn stage, batch size thực và số cue dùng chung WAV. Ghi phân bố độc lập cho cold và warm. |
| RAM/VRAM, CPU/GPU | Sample 0,5–1 s theo PID và phase. Tổng working set/RSS hoặc private bytes cho app, Python, runner, FFmpeg, peak theo từng và tổng. Dùng số GPU toàn thiết bị cộng log/offload ở Windows WDDM vì per-process có thể bị hạn chế. Thu CPU theo delta CPU time và core; GPU util, bộ nhớ, thermal nếu cần. Dùng WPR/ETW khi có sẵn để tách file I/O và CPU scheduling. |
| Disk, IPC và UI | Bytes/record và số lần ghi/rename/fsync mỗi step, time I/O theo loại manifest/journal/WAV/file response/SRT, số retry lock. Đếm bytes JSONL UTF-8 và events theo loại ở Python/Rust, đo parse/forward của Rust và merge/paint thời gian dài ở WebView. Số row DOM là metric riêng. |
| Cache, retry và correctness | Hit/miss/lý do theo ASR chunk, translation cue, voice WAV/group, measurement, aligned receipt, mix và video nếu có. Count số lần retry, request thật, cue/nhóm sinh lại, artifact reuse. Băm file và PCM khi phù hợp, so map ID, timeline, số frame, PTS, đánh dấu blocker và bản xuất thật. |
| Export và đóng gói | FFmpeg progress, output fps, CPU/GPU, thời gian audio filter/video filter/encode hoặc copy bằng các lượt cô lập, mux và `ffprobe` validate. Đo GB runtime đã cài, số lượt tải, thời gian first run/offline và NSIS size riêng. So người dùng thường, máy Windows mới, không CUDA, CUDA không đủ VRAM và GPU hỗ trợ NVENC. |

Đề nghị mỗi hàng benchmark chứa `run_id, case_id, job_id, phase, operation, process_id, attempt, status, cache_class, backend_requested, backend_effective, model_digest, seq, duration_ns, bytes, counts`. Event benchmark tách khỏi JSONL sản xuất hoặc dùng loại event tương thích được UI/Rust hiểu. Dữ liệu báo cáo chỉ lưu thống kê, digest và ID. Prompt, transcript và reference audio không cần đưa vào trace hiệu năng.

Nguồn công cụ đo. [Ollama Chat metrics](https://docs.ollama.com/api/chat) · [Model residency API](https://docs.ollama.com/api/ps) · [FFmpeg progress và benchmark](https://ffmpeg.org/ffmpeg.html) · [ONNX Runtime threading](https://onnxruntime.ai/docs/performance/tune-performance/threading.html)

### Lệnh tái lập

Các lệnh PowerShell chạy từ root repo. Đợt audit dùng truy vấn metadata, đọc log/manifest và chạy microbenchmark cùng smoke synthetic. Bộ benchmark live đầy đủ thực hiện sau khi cô lập dữ liệu chạy và có đủ runtime đã phê duyệt.

```powershell
$Repo = (Get-Location).Path
$Py = Join-Path $Repo '.dev/venv/Scripts/python.exe'
$Node = Join-Path $Repo '.dev/tools/node/node.exe'
$Ffmpeg = Join-Path $Repo '.dev/tools/ffmpeg/bin/ffmpeg.exe'
$Ffprobe = Join-Path $Repo '.dev/tools/ffmpeg/bin/ffprobe.exe'
git rev-parse HEAD
& $Py -B -m pip show faster-whisper ctranslate2 av vieneu onnxruntime
& $Ffmpeg -version | Select-Object -First 1
& $Ffmpeg -hide_banner -encoders 2>&1 | Select-String 'h264_nvenc|libx264'
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu --format=csv

# Chỉ xác minh runtime encoder bằng nguồn synthetic và null sink.
& $Ffmpeg -hide_banner -v error -nostdin -f lavfi -i 'color=c=black:s=320x180:r=30' -frames:v 8 -c:v h264_nvenc -f null -

# Quan sát daemon dev đang chạy, không đổi trạng thái model.
Invoke-RestMethod 'http://127.0.0.1:11435/api/version' -TimeoutSec 3
Invoke-RestMethod 'http://127.0.0.1:11435/api/ps' -TimeoutSec 3
```

Chạy regression không cần tải model. Dùng tiến trình shell riêng và thư mục tạm tương thích đường dẫn Windows. Bộ UI có fixture và các bài live Python tự skip khi thiếu biến opt-in. Các bài Rust/PowerShell/installer làm từ môi trường phát triển đã setup, theo hướng dẫn kiểm thử repo. [docs/testing.md:368](../testing.md#L368)

```powershell
& $Node --test (Get-ChildItem -LiteralPath (Join-Path $Repo 'tests') -Filter '*.test.mjs' -File | ForEach-Object FullName)
$env:Path = (Split-Path -Parent $Ffmpeg) + ';' + $env:Path
$env:TEMP = (Resolve-Path -LiteralPath (Join-Path $Repo '.verification')).Path
$env:TMP = $env:TEMP
Push-Location -LiteralPath (Join-Path $Repo 'engine')
try {
  & $Py -X utf8 -B -m unittest discover -s tests -v
} finally { Pop-Location }
```

Thu thập manifest/log cho D0 hoặc bản sao tương ứng. `$ProjectDir` trỏ vào fixture project sau lượt chạy. Log mỗi request không có timestamp đủ để đo mọi phase, nên dùng structured metrics khi đánh giá các bản triển khai.

```powershell
$ProjectDir = (Resolve-Path -LiteralPath $ProjectDir).Path
$manifest = Get-Content -LiteralPath (Join-Path $ProjectDir 'project.json') -Raw | ConvertFrom-Json
$manifest.timing
$manifest.stages | ConvertTo-Json -Depth 6
Select-String -LiteralPath (Join-Path $ProjectDir 'logs/job.log') -Pattern 'load_duration=|ONNX/CPU|PyTorch/CUDA|faster-whisper'

# $InputVideo và $OutputVideo là đường dẫn tuyệt đối của một cặp fixture.
foreach ($video in @($InputVideo, $OutputVideo)) {
  & $Ffprobe -v error -show_streams -show_format -of json $video
  & $Ffprobe -v error -select_streams v:0 -show_packets -show_data_hash sha256 -show_entries packet=pts_time,dts_time,duration_time,data_hash -of csv $video
}
```

Đo throughput encoder với cùng filter graph, clip và điều kiện chất lượng. Dùng `ffmpeg -h encoder=h264_nvenc` để ghi các tùy chọn bản cài. So sánh hai cấu hình sau khi đã ghép đúng timeline, target bitrate và chất lượng nghe/xem. Lệnh synthetic ở trên chỉ chứng minh khả năng khởi tạo encoder. Dùng pipeline app thật cho kết luận cuối vì copy metadata, `atempo`, ASS, VFR, audio limiter và lựa chọn container đều có ảnh hưởng.

#### Harness live theo request thực

1. Dùng UI gốc và một project scratch đã chuẩn bị cho mỗi lần đo cold/warm-artifact, hoặc tạo harness tái hiện JSONL contract `python -X utf8 -B -u -m dubbing` tại `engine/`. Lưu nguyên request, event, stderr và elapsed riêng trong thư mục benchmark. Tauri cấp data path, lý do thiết bị và marker như thật. Nếu dùng dev mode, harness cần sở hữu daemon loopback đúng profile như native và dữ liệu/mô hình có sẵn trong root scratch được phép. Tránh ghi `ollama_owned=true` khi chưa xác minh daemon.
2. Đo `create_project` độc lập với `run` hoặc `run_stage`. Dùng cùng source, `options` và presentation baseline, giữ `prepare_subtitles` ở cùng giá trị cho cả hai. Chạy `stop_after` để cô lập. Benchmark source repair bằng fixture có cue được đánh dấu và tồn tại source WAV chuẩn. Benchmark export bằng snapshot đã căn hợp lệ. Đường `export` có thể tự chạy synth/align nếu receipt cũ, ghi rõ điều kiện.
3. Live tests opt-in ở `test_live.py` chấp nhận `DUBBING_TEST_EN` hoặc `DUBBING_TEST_ZH`, `DUBBING_TEST_DATA`, `DUBBING_TEST_MODE`, `DUBBING_TEST_WHISPER`, `DUBBING_TEST_OLLAMA`, `DUBBING_TEST_FFMPEG`, `DUBBING_TEST_FFPROBE` và `DUBBING_TEST_VOICE`. Chúng cần folder scratch có assets hợp lệ và daemon phù hợp, kỳ vọng packet copy cho path baseline. Chạy `python -X utf8 -B -m unittest discover -s tests -p test_live.py -v` từ `engine/` sau khi chuẩn bị fixture. Với hard sub/elastic, dùng harness chính thay vì assertion packet hash bằng nhau của smoke này. [test_live.py:14](../../engine/tests/test_live.py#L14)
4. Để tái lập projection audit D5, load project hoàn tất bằng `Jobs.load()`, deepcopy manifest trong RAM. Tạo N row ID duy nhất, mốc `4*i` đến `4*i+2`, giữ text/translation/asr metadata từ mẫu, bỏ `alignment_receipt`, `warning_resolution`, nhóm và đường dẫn audio. Đặt duration `4*N`. Warm một lần `Jobs.view()`, đo 3 lần hoặc hơn `json.dumps(jobs.view(example), ensure_ascii=False, allow_nan=False).encode()` với `perf_counter_ns`. Đối chiếu benchmark cũ và nhánh delta ở cùng counts. Đo real IPC/UI riêng. [jobs.py:486](../../engine/dubbing/jobs.py#L486)

### Ma trận A/B và cổng chấp nhận

Ngưỡng định lượng bên dưới là **tiêu chí đề xuất cho rollout**, không phải dự báo tăng tốc. Nếu biến động nền lớn hơn mức cải thiện, tăng số lần đo hoặc sửa cách lấy mẫu trước khi quyết định. Chất lượng và toàn vẹn dữ liệu là cổng bắt buộc.

| Hạng mục | Biến thể và cách đo | Acceptance criteria | Rollback criteria |
|---|---|---|---|
| M0 baseline | Pinned hiện tại. Cold, warm model, warm artifact, resume, re-export. Báo summarize theo case thay vì cộng duration ghi đè. | Có trace stage/substage, kê thời gian prepare nguồn riêng, cùng input và chất lượng, đủ repeats. Mọi kết quả có trạng thái completed hoặc blocked/cancelled rõ. | Kết quả lẫn cache/cấu hình hoặc mất số liệu phase thì dừng so sánh và sửa harness. |
| M1 ASR session | Baseline với reuse cùng decoder. Sau đó mới benchmark `float16`/`int8_float16`, batch 1/2/4/8 ở ASR chính nếu VRAM cho phép. Với repair dùng word timestamps và fixture vùng biên. | Reuse giữ transcript, ID/span và quyết định repair trên fixture deterministic, số load tối đa 1 cho ASR+repair mỗi request cùng identity trên GPU tốt. Batch/precision khác chỉ đạt khi WER/CER và boundary p95 không kém baseline vượt biên đã định trước, nghe lại vùng nói chồng và tên/số, không tăng lỗi chặn. | Mất ID, mốc lệch quá ngưỡng, OOM lặp hoặc median E2E không cải thiện rõ. Quay decoder/precision cũ hoặc hạn chế reuse cho repair. |
| M2 dịch và sửa | Phiên theo request cũ và phiên theo đợt. Sau đó mới đo connect, context, preload, concurrency 1/2 và nhóm prompt riêng nếu đủ điều kiện. Ghi TTFT/latency đầu cue nếu harness có streaming chẩn đoán riêng. | Một kết quả bền cho mỗi ID cần xử lý, không mất manual, giữ đúng prompt/context với bản reuse, giảm load-count khi sửa nhiều cue. A/B thay prompt phải qua review mù về nghĩa và Việt hóa, không tăng generation failure hay p95 latency dưới cùng tải. | Repeat/unload gây chậm hơn, prompt thay làm sai ánh xạ hoặc đổi nghĩa, VRAM vượt dự trữ đã chọn. Dùng chính sách sequential/TTL hiện tại. |
| M3 lưu và UI | JSON nguyên trạng, JSON giảm ghi, JSON+journal/delta. D0, D3 và D5. Kill trước/sau append, fsync, reply, snapshot rename/rotate, mở lại nhiều lần, journal dở, state cũ và file Windows bị lock. | Cue đã được báo commit phải phục hồi đúng một lần. Không mất draft, manual, version export hay generation warning. Payload giữa các snapshot không tăng tuyến tính theo kích thước toàn project mỗi reply. Đo giảm ít nhất **50% bytes cập nhật tích lũy** trên D5 2.696 cue gồm snapshot đầu/cuối, không làm tăng đáng kể p95 lưu trên D0. | Thất lạc record, replay khác kết quả, delta sai revision, lỗi mở project cũ, hoặc UI không giảm chi phí. Flush snapshot tương thích trước khi tắt. |
| M4 TTS | ONNX CPU `infer()` và `infer_batch` như phép đối chiếu tuần tự, PyTorch CUDA cap 1/2/4/8 khi được phê duyệt và tài nguyên đủ. Cùng voice, đoạn dài/nhỏ, ghi batch thực, vòng thử OOM, thử nhiều profile nghe mù. | Tất cả cue có waveform hữu hạn và PCM receipt hợp lệ; tên/số/phủ định đúng, không tăng blocker timing bất lợi, nghe tự nhiên tương đương. Chỉ đưa CUDA/NVENC vào mặc định khi median E2E cải thiện vượt biến động và peak vẫn có headroom lặp lại. Với OOM, retry chỉ cue chưa ghi và giữ lịch sử WAV. | Driver/package thiếu, quality gate không đạt, CUDA OOM tái diễn hoặc RAM/VRAM high-water tăng liên tục. Dùng ONNX và cap nhỏ hơn. |
| M5 căn và cache | Full planner, reuse measurement và skip lượt synth sạch; nếu cần so cửa sổ cluster. D4 gồm manual, mất slot, nhóm và elastic. Thử sửa một cue rồi re-export. | Giữ đủ audio, không chồng mốc, phủ mỗi cue đúng một lần, không vượt retry bound, tránh infer cue có receipt còn đúng. Đồng nhất với full plan ở policy tương đương. Fixture dùng mốc đã chú thích, sai số sync trong 1 frame nguồn hoặc mức pipeline hiện tại với VFR/AAC, ghi dung sai trước A/B. | Drift, thêm blockers, đổi mốc nguồn hoặc WAV khác preset, mất manual take. Quay full planner và validate WAV lại. |
| M6 xuất | Copy không đổi hình, hard sub libx264 đối chiếu NVENC, elastic với đúng time map, sidecar hiện tại và soft track opt-in. Thử lại chỉ đổi volume/style. | Copy đúng codec/frame/packet payload theo fixture; render giữ độ phân giải, frame count/PTS dự kiến, màu được xác minh, âm thanh đồng bộ và audio/subtitle đúng ngôn ngữ. Encoder thay thế đạt bitrate/quality đã đặt trước và vượt lợi ích median thực. Phát được bằng WebView và player mục tiêu trên Windows sạch. | Fail avi/mp4/mkv theo fixture kỳ vọng, sai codec/PTS/màu/nhịp, driver hoặc player từ chối. Fallback libx264, giữ các output cũ. |
| M7 đóng gói | Kiểm tra NSIS trên máy sạch và offline chạy lại baseline với runtime đã provision. CPU-only, NVIDIA tương thích, thiếu model GPU và điều kiện tải thêm. | Bản cài chuẩn vẫn có đường ONNX hoạt động, thông báo rõ thiếu asset cho tính năng chọn riêng. Theo dõi dung lượng installer và GB runtime tải riêng, xác minh hủy/setup lại. Phần thêm phải có owner, hash, license và chính sách cập nhật. | Thêm dependency bắt buộc làm CPU path lỗi, driver/permission/bundle không tương thích hoặc nhân bản runtime không kiểm soát. Giữ tính năng opt-in hoặc bỏ phát hành. |

Điều kiện mở khóa đổi kiến trúc là có số liệu cho thấy các bước có trọng điểm đã đạt trần. Dùng WPR, profile Python và WebView trace để phân bổ chi phí còn lại trước khi xem lại SQLite, persistent worker hoặc scheduler đa model.
