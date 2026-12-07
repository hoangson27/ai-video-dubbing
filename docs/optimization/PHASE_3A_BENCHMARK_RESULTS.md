# Phase 3A — Benchmark FFmpeg H.264 và NVENC

## Cổng chốt trước khi chạy candidate

- Giữ baseline production `libx264 -preset fast -crf 22`. So FFmpeg bundled cùng source, graph, subtitle, timeline, audio, container và timing mode. Stream copy là đối chứng riêng.
- Tốc độ pass nếu median app export hoặc đường render đại diện giảm hơn `max(15% median A, 2×MAD A)`. Tách rõ request có orchestration và phép đo chỉ gọi renderer. Smoke và encode-only không thay thế cổng này.
- So chất lượng với YUV420P lossless sau cùng video graph. Đặt biên giảm tối đa 2,0 điểm VMAF trung bình, 0,005 SSIM và 1,5 dB PSNR so baseline. Với frame subtitle, vùng chi tiết và chuyển động, kiểm hình ở kích cỡ native cùng mức giảm VMAF trung bình theo cửa sổ tối đa 3 điểm. Cùng frame count, khớp map timestamp và audio, không chấp nhận lỗi nhìn thấy ở chữ/mốc. Cỡ tương đương xét khoảng ±15% dung lượng, trần đề xuất rollout là +20% khi đã đạt chất lượng.
- Candidate yêu cầu headroom VRAM, không lỗi GPU, không vượt kích cỡ hay contract export. Cửa sổ correctness dùng tolerance production và so frame / decoded audio ở các mốc đầu, giữa, cuối.
- Thử p3/p5/p7 đại diện throughput, cân bằng và chất lượng, cùng VBR-CQ. Dùng CQ sweep ngắn để tìm chất lượng/cỡ gần nhau. Giá trị CQ và CRF được hiệu chuẩn bằng kết quả thực đo. [NVIDIA FFmpeg guidance](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) · [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html)

## Calibration trên clip chân dung

Clip D0 10 giây, FFmpeg/libass với Arial và cùng AAC. So 33 frame quanh ba mốc caption với reference FFV1 lấy từ chính đầu ra graph sau burn. Mỗi cấu hình một lượt dùng để chọn candidate. `p3` dùng VBR/CQ/HQ, High profile và bitrate target 0. `p5` thêm spatial/temporal AQ và 20 lookahead. `p7` thêm multipass quarter-resolution. [Sweep](../../.verification/phase3a/quality-sweep.json) · [Refine](../../.verification/phase3a/quality-refine.json)

| Encoder | Config | Wall, giây | VMAF | PSNR dB | SSIM | Size so A | Gate sơ bộ |
|---|---|---:|---:|---:|---:|---:|---|
| libx264 | fast CRF22 | 2,967 | 97,884 | 46,655 | 0,991476 | 100% | Baseline |
| NVENC | p3 CQ20 | 1,347 | 99,288 | 50,338 | 0,994676 | 269,5% | FAIL size |
| NVENC | p5 CQ24 | 2,171 | 98,860 | 48,333 | 0,993197 | 177,7% | FAIL size |
| NVENC | p5 CQ26 | 2,132 | 98,294 | 47,142 | 0,991689 | 143,3% | FAIL size |
| NVENC | **p3 CQ28** | **1,289** | 97,509 | 45,925 | 0,988600 | **105,1%** | Candidate chính |
| NVENC | p5 CQ28 | 2,159 | 97,463 | 45,880 | 0,989775 | 113,5% | PASS sơ bộ |
| NVENC | p7 CQ28 | 2,076 | 97,207 | 45,922 | 0,989910 | 114,8% | PASS sơ bộ |
| NVENC | p3 CQ30 | 1,221 | 96,530 | 44,860 | 0,986292 | 86,2% | FAIL PSNR/SSIM |
| NVENC | p5 CQ30 | 2,163 | 96,191 | 44,605 | 0,987533 | 91,9% | FAIL PSNR |

Pilot telemetry của sweep đầu bị xung đột kiểu con trỏ Windows với sampler Python, nên bị loại. Harness tách handle của Windows API và chạy lại sweep. Kết luận dùng các lượt `sweep`/`refine`, không dùng pilot. [Sampler](../../scripts/benchmark-phase3a.py#L81)

## Short production renderer

A giữ libx264 fast/CRF22. B dùng H.264 NVENC p3/HQ/VBR/CQ28. Hai nhánh cùng media, graph, font, audio, timeline và container. Wall đo từ lời gọi renderer qua probe và publish media, chưa gồm orchestration cả project. Thời gian mỗi dòng đo theo giây, dạng median [min–max]/MAD. Mỗi nhánh năm lượt xen kẽ, riêng MKV một lượt. Quality so 33 frame cùng thứ tự ở ba cửa sổ với FFV1 sau filter.

| Workload | A wall | B wall | Giảm median | VMAF A → B | Size A → B | Trạng thái |
|---|---:|---:|---:|---:|---:|---|
| W0 audio-only | 0,563 [0,540–0,571]/0,008 | Stream copy | — | Video packet hash khớp 5/5 | 6,131 MB | PASS |
| W1 hard subtitles, 1080×1920 | 3,202 [2,977–3,303]/0,032 | 1,267 [1,234–1,359]/0,033 | 60,4% | 97,884 → 97,509 | 5,214 → 5,480 MB | PASS |
| W2 elastic, 720p | 1,221 [1,176–1,280]/0,031 | 0,802 [0,756–0,825]/0,022 | 34,3% | 98,213 → 98,546 | 4,422 → 4,400 MB | PASS |
| W4 1080p ngang | 2,146 [2,105–2,452]/0,021 | 1,110 [1,060–1,177]/0,050 | 48,3% | 97,145 → 97,664 | 8,744 → 9,144 MB | PASS |
| W4 VFR + xoay 90° | 1,528 [1,487–1,539]/0,004 | 1,036 [1,007–1,058]/0,022 | 32,2% | 98,069 → 97,899 | 6,362 → 5,684 MB | FAIL ngưỡng PSNR của CQ28 |
| W5 vùng tối, nhiễu và chuyển động | 1,769 [1,745–1,977]/0,024 | 1,023 [0,881–1,119]/0,096 | 42,2% | 97,025 → 97,421 | 5,983 → 4,119 MB | PASS |
| W1 MKV | 4,222 | 1,355 | Một mẫu | 97,884 → 97,509 | 5,208 → 5,474 MB | PASS kỹ thuật |

PSNR/SSIM của W2 là 44,891/0,997462 → 44,692/0,996496. W4 ngang là 45,170/0,997470 → 45,027/0,996754. W4 VFR + xoay là 46,392/0,997996 → 44,559/0,996376, giảm 1,832 dB trong khi các mốc PTS vẫn giống nhau. W5 là 43,049/0,977131 → 42,665/0,975724. Mẫu màu, geometry và bitrate từng stream nằm trong raw quality JSON. Trường bitrate riêng của MKV không do FFprobe có sẵn trên fixture này. [QA W1](../../.verification/phase3a/quality-W1.json) · [W2](../../.verification/phase3a/quality-W2.json) · [W4 ngang](../../.verification/phase3a/quality-W4-landscape.json) · [W4 xoay](../../.verification/phase3a/quality-W4-rotation.json) · [W5](../../.verification/phase3a/quality-W5.json) · [MKV](../../.verification/phase3a/quality-W1-MKV.json)

Refine riêng VFR + xoay với CQ26. Năm cặp mới trên cùng input cho A median 1,602 s [1,549–1,708], MAD 0,052 s và B 1,067 s [1,018–1,124], MAD 0,007 s. Giảm **33,4%**, size 6,362 → 6,877 MB, tăng 8,08%. VMAF 98,069 → 98,653, PSNR 46,392 → 46,606 dB, SSIM 0,997996 → 0,997561, cùng PTS. **PASS** trên fixture này sau khi đổi CQ. [QA CQ26](../../.verification/phase3a/quality-W4-tune.json) · [Lượt B](../../.verification/phase3a/W4-tune-1-p3-26.json)

W0 FFmpeg median 0,356 s, validate median 0,048 s. Mỗi lượt đều kiểm packet payload SHA-256 sau khoảng thời gian render. [Đối chứng W0](../../.verification/phase3a/W0-1-copy.json)

## D0 đầy đủ · Hard subtitles và elastic timeline

Ba cặp xen kẽ, cùng source SHA-256, ASS, graph, WAV, container MP4 và ranh giới `Engine.working()/stage_mux()` trên checkpoint aligned. Pilot A 273,560 giây được giữ riêng vì scratch tạm thuộc sandbox khác. Độ dao động máy cao ngay trong campaign chính. Cả ba cặp B đều nhanh hơn cặp A tương ứng khoảng 47,8–72,6%. [D0 A1](../../.verification/phase3a/d0-main-1-A.json) · [B1](../../.verification/phase3a/d0-main-1-p3-28.json) · [A2](../../.verification/phase3a/d0-main-2-A.json) · [B2](../../.verification/phase3a/d0-main-2-p3-28.json) · [A3](../../.verification/phase3a/d0-main-3-A.json) · [B3](../../.verification/phase3a/d0-main-3-p3-28.json)

| Metric D0 | A libx264 | B NVENC p3 CQ28 |
|---|---:|---:|
| App export wall median [min–max], MAD | 130,978 [125,211–387,660], 5,767 s | 68,334 [54,305–106,256], 14,029 s |
| Child FFmpeg median [min–max], MAD | 124,947 [118,474–377,875], 6,473 s | 61,596 [48,287–93,780], 13,310 s |
| FFmpeg reported FPS / speed median | 84,43 / 2,84× | 171,52 / 5,76× |
| Frame count và output duration | 10.534 / 355,969479 s | 10.534 / 355,969479 s |
| VMAF / PSNR / SSIM, 33 frame | 97,935 / 45,828 dB / 0,991369 | 97,669 / 45,345 dB / 0,988442 |
| Output size | 205,652 MB | 209,776 MB |
| Video / audio bitrate | 4,420 / 0,192 Mb/s | 4,513 / 0,192 Mb/s |
| FFmpeg CPU time median | 1.210,328 CPU-s | 142,094 CPU-s |
| FFmpeg CPU bình quân (% 16 logical CPU, median) | 60,5% | 14,4% |
| Peak working set FFmpeg / Python median | 1.046,9 / 144,2 MiB | 468,2 / 143,7 MiB |
| Peak RAM hệ thống được lấy mẫu | 15,38 GiB | 14,79 GiB |
| VRAM free nhỏ nhất trước / trong FFmpeg | 3.545 / 3.545 MiB | 3.954 / 3.365 MiB |
| VRAM used / GPU util / encoder util peak | 2.458 MiB / 70% / 0% | 2.638 MiB / 83% / 100% |
| Dựng map/caption và Python graph, median | 0,504 ms | 0,382 ms |
| Probe validation median | 0,125 s | 0,124 s |
| Lỗi / retry / temp còn lại | 0 / 0 / 0 | 0 / 0 / 0 |

Performance **PASS** trên workload đại diện. Giảm median **47,83%**, nhanh hơn 62,644 s so với ngưỡng 19,647 s. Dung lượng tăng 2,01%. Quality **PASS** với ΔVMAF −0,266, ΔPSNR −0,484 dB, ΔSSIM −0,002927. Chênh VMAF theo cửa sổ lớn nhất là 0,44. Decode, geometry, matched ASS, audio hash, mapping và PTS kiểm đủ trên cặp đầu. [D0 quality và bitrate](../../.verification/phase3a/quality-d0.json) · [Hồi quy A/V](PHASE_3A_REGRESSION_REPORT.md)

Con số VRAM và sử dụng GPU là mẫu toàn thiết bị WDDM, gồm tải nền. NVENC giữ ít nhất 3.365 MiB VRAM free tại các mốc đã lấy mẫu trên D0. Tất cả lượt xuất từ WAV/receipt đã có, không gọi ASR, dịch hoặc TTS. Ca có Hy-MT resident trên daemon cô lập và fixture 4K **NOT_RUN**. Máy không có daemon loopback dùng cho phép đo này và RAM hệ thống có lúc chỉ còn khoảng 0,46 GiB trong benchmark; tránh đưa thêm model hoặc workload 4K vào cùng dải tài nguyên.

## Cô lập encoder và graph

| Phép đo | Median [min–max], MAD | Throughput |
|---|---:|---:|
| Raw YUV420P 720p, 150 frame, libx264 fast/CRF22, n=5 | 0,471 [0,457–0,483], 0,010 s | 318 frame/s |
| Raw YUV420P 720p, NVENC p3 CQ28, n=5 | 0,370 [0,364–0,382], 0,005 s | 405 frame/s |
| D0 software decode + production filter graph + AAC → null, n=1 | 73,568 s | 143 frame/s |

Raw-frame experiment đọc cùng file YUV và giữ startup, đọc file và upload vào NVENC trong wall. Graph-null giữ 10.534 frame, libass, elastic và AAC, bỏ nén video thật cùng MP4 mux. Lượt graph-null riêng nằm trong khoảng biến động của B D0 và dài hơn median B, nên không lấy hiệu số để gán thời gian cho từng filter. Mức giảm CPU-time FFmpeg khoảng 88,3% cùng chênh lệch wall A/B chứng minh encoder CPU là phần chi phí lớn trong baseline. Decode, libass, elastic graph, audio và mux tiếp tục góp phần vào B. Hardware decode/GPU filters **NOT_RUN**. [Phép đo cô lập](../../.verification/phase3a/isolated.json)

## Tái lập

Dùng Windows, FFmpeg/FFprobe của `.dev/tools/ffmpeg/bin`, Python dev và archive D0. Chọn scratch ghi được trên ổ còn đủ dung lượng cho các bản sao prepared source 275 MB và output khoảng 210 MB mỗi lượt D0. Dùng label mới. Chạy từng lệnh nối tiếp và thực hiện QA bên ngoài cửa sổ timing.

```powershell
$phasePython = (Resolve-Path -LiteralPath '.dev/venv/Scripts/python.exe').Path
$phaseScratch = Join-Path $env:TEMP ('aivd-phase3a-' + [guid]::NewGuid().ToString('N'))
& $phasePython -X utf8 -B scripts/benchmark-phase3a.py --scratch-dir $phaseScratch --suite short --workload W1 --label run-w1 --configs A p3-28 --reps 5
& $phasePython -X utf8 -B scripts/benchmark-phase3a.py --scratch-dir $phaseScratch --suite d0 --label run-d0 --configs A p3-28 --reps 3
& $phasePython -X utf8 -B scripts/benchmark-phase3a.py --scratch-dir $phaseScratch --suite evaluate --label qa-d0 --baseline-label run-d0-1-A --candidate-labels run-d0-1-p3-28
& $phasePython -X utf8 -B scripts/benchmark-phase3a.py --scratch-dir $phaseScratch --suite isolate --label isolate-d0 --baseline-label run-d0-1-A --configs A p3-28
& $phasePython -X utf8 -B scripts/benchmark-phase3a.py --scratch-dir $phaseScratch --suite failures --label faults-w6
```

Runtime JSON ghi dưới `.verification/phase3a`. Bài chạy chính giữ mỗi fixture short dùng cùng source WAV và config, và mỗi lần D0 tạo project scratch mới từ cùng archive. Chỉ dùng các kết quả qua probe app và gate QA. Calibration, raw-frame experiment và graph-null có mục đích riêng.
