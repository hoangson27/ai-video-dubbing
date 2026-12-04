# Kiểm thử AI Video Dubbing

## Kiểm tra thời gian, tự căn và duyệt lời đọc — 04/12/2026

Đã thống nhất planner/receipt thời gian cho đo WAV, render, giao diện/list và cổng xuất. Giữ toàn bộ audio, tăng tốc tối đa 1,30×, thêm tối đa 0,75 giây nghỉ; **Tự căn lời đọc, giữ đủ nội dung** nằm trước nút tạo giọng ở **Giọng đọc**, mặc định bật cho dự án mới. Dự án cũ giữ lựa chọn; cả giá trị tắt lẫn flag lịch sử bị bỏ trống đều được giữ đúng khi lưu/tiếp tục. Bật khi giọng đã sẵn sàng chạy căn và có thể tạo nhóm giới hạn; khi chưa có WAV chỉ lưu để dùng ở bước đồng bộ sau TTS. Điều chỉnh thành công là thông tin, không tăng cảnh báo. Câu vẫn quá dài làm align tạm dừng và chặn xuất mới. Dự án cũ phải kiểm tra/căn lại trước xuất; bản xuất cũ giữ nguyên.

Lời đọc có ứng viên và bản đã duyệt riêng với bản dịch/phụ đề. Qwen local đã cài gợi ý một lần theo thao tác; chỉ duyệt mới dùng cho TTS, chỉ tạo lại phần bị ảnh hưởng rồi đo lại. Cache WAV/nhóm bị sửa ngoài ứng dụng không được xác nhận lại bằng receipt mới để bỏ qua lỗi. Thay đầu vào/mốc hàng xóm làm kết quả cũ hết hạn; list/open không thêm đọc WAV/model/ghi manifest.

Python cuối **497 bài: 492 đạt, 5 bỏ qua, không lỗi**; UI **235/235 đạt**, TypeScript/Vite build đạt; Rust **22/22 đạt**. Review độc lập cuối không còn phát hiện quan trọng. Clone production 162 cue cho 133 đoạn có phương án vừa khung, 29 đoạn còn bị chặn, 5 đoạn rà soát nguồn; planner từng cue trên cùng snapshot có 59 đoạn bị chặn trước khi dùng nhóm. Đây là số đo/phương án, chưa phải bản phối hoàn tất vì preflight còn chặn. Direct mux bị chặn đúng, không xuất MP4 mới. Mô phỏng duyệt chỉ trên clone đổi đúng một WAV cue và một nhóm; source project/video giữ hash.

Thử Qwen thật ba câu cho hai ứng viên ngắn hơn và một phản hồi không hữu ích; chưa nghiệm thu đúng nghĩa/độ tự nhiên bằng nghe. Benchmark summary 2.696 cue: 0,406–0,563 giây, không mở WAV. Báo cáo đầy đủ: `.verification/timing/REPORT.md`; log cuối `python-complete.log`, `ui-complete.log`, `build-complete.log`, `native-tests-unrestricted.log` và dữ liệu `live-summary.json`, `live-analysis.json` trong cùng thư mục. Các phần lịch sử bên dưới mô tả hành vi cũ về cắt lời/cảnh báo không còn áp dụng cho căn/xuất mới.

Bổ sung mặc định bật và chuyển tùy chọn trước tạo giọng: Python **499 bài, 494 đạt, 5 bỏ qua, không lỗi**; UI **237/237 đạt**, TypeScript/Vite build và kiểm tra whitespace đạt. Review độc lập không còn phát hiện quan trọng. Các bài hồi quy chạy engine thật xác minh tự gom nhóm ở dự án mới không cần bật riêng, lưu tắt/mở lại/tiếp tục, và dự án lịch sử thiếu flag; App được mount thật để lưu lựa chọn trước khi có WAV và xác minh không khởi chạy model/stage. Cả hai đường tạo dự án từ UI đều mặc định bật, giữ lựa chọn của dự án cũ. Bằng chứng: `.verification/timing-default/REPORT.md`.

## Chuyển model mặc định Hy-MT3 — 04/12/2026

Mặc định và dự án dev `65aeb998` đã chuyển sang `hy-mt3:1.8b-q8_0`, nhập từ GGUF Tencent Q8_0 có revision/hash/size cố định. Adapter dịch trực tiếp từng đoạn, giữ ID/checkpoint trong code; các model khác giữ luồng JSON. Smoke thật sáu ngôn ngữ nguồn → Việt đạt kiểm tra kỹ thuật. Lượt riêng đủ 162 đoạn bằng production adapter hoàn tất trong 44,125 giây, không generation issue/blocker/lẫn hướng dẫn; normalizer VieNeu được kiểm tra thật cho 162 đoạn. Đây không phải tỷ lệ đúng nghĩa: các lỗi ASR/thuật ngữ còn gây dịch sai.

Python cuối: **452 bài, 447 đạt, 5 bỏ qua**, không lỗi; UI **213/213 đạt**, production build đạt; **9 tệp PowerShell 5.1** đạt. Review độc lập và các bài giữ bản sửa tay/take/history, pause/resume từng phản hồi đã qua. Thứ tự prompt bị phát hiện sai trong smoke đã được sửa và xác minh lại trên toàn video. Cấu hình giao diện native đã lưu Hy-MT và báo Sẵn sàng.

Dự án thật chỉ đổi cấu hình và đánh dấu 162 bản dịch tự động cần cập nhật; source/lời gốc/bản dịch/audio/các tệp có sẵn được giữ, có backup trước đổi. Kết quả dịch thử được lưu riêng. Báo cáo và bằng chứng: `.verification/hy-mt-switch/REPORT.md`; bộ log cuối `.verification/hy-mt-full-python-final.log`, `.verification/hy-mt-ui.log`, `.verification/hy-mt-build.log`.

## Nguồn đa ngôn ngữ và lời đọc tiếng Việt — 03/12/2026

Luồng hiện tại phân biệt lời nguồn, bản dịch hiển thị và lời đọc đã chuẩn bị. Kết quả đánh giá Python có phiên bản, mã lỗi và số đoạn đã nhận kết quả/đủ điều kiện/bị chặn/cần rà soát. Tạo giọng, tạo lại một câu, xem thử bản phối và xuất mới đều kiểm tra phạm vi tương ứng; lỗi chắc chắn không được che bởi WAV cũ. Cảnh báo mơ hồ vẫn cho rà soát, không tự viết lại nội dung. Các mô tả lịch sử về chỉ kiểm tra Việt/Anh/Pháp hoặc cho phép mọi câu chưa dịch đi qua TTS ở các phần bên dưới không còn mô tả hành vi hiện tại.

Ngôn ngữ nguồn dùng danh mục Whisper đa ngôn ngữ và được xác thực với `supported_languages` của model đang chạy. Kiểm tra lời đọc Latin chọn ứng viên từ danh mục Lingua được cài, rồi so với tiếng Việt/ngôn ngữ nguồn; không còn bộ ba Việt/Anh/Pháp cố định hoặc từ khóa chỉ dành cho Anh/Pháp. Hệ chữ ngoài Latin cần bản dịch/cách đọc phù hợp. Câu ngắn hoặc thiếu bằng chứng được đưa vào rà soát. Nhóm dịch tách tại thay đổi ngôn ngữ có bằng chứng ASR; ngữ cảnh từ ngôn ngữ khác chỉ nhận bản dịch tiếng Việt phù hợp đã lưu.

Hồ sơ thuật ngữ/cách đọc chỉ áp dụng mục đã xác nhận. Đề xuất giữ ID nguồn, xung đột và tiến độ từng cửa sổ; UI cho sửa, chấp nhận nhóm đề xuất hợp lệ, xem câu bị ảnh hưởng và số yêu cầu dự kiến. Sửa chọn lọc giữ đoạn tốt/sửa tay và phản hồi model gốc, có checkpoint để không gọi lại nhóm đã lưu khi tiếp tục. Đổi tốc độ/giọng không làm lặp yêu cầu dịch. Take nhập tay có lịch sử và revision; đổi lời đọc cần xác nhận trước khi dùng lại, đổi giọng/tốc độ có thể tạo tự động mới và vẫn giữ take cũ. ASR chỉ loại trùng chồng biên khi đủ bằng chứng; hai giả thuyết mơ hồ được giữ và hiển thị để đối chiếu.

Kiểm thử trên runtime cục bộ, không tải model/dependency và không sửa dự án d4147508:

- Python đầy đủ: **440 bài, không lỗi, 5 bỏ qua**; FFmpeg/normalizer SDK thật, model được giả lập trong unit/integration tests. Năm bài bỏ qua là hai live AI mặc định tắt và ba fixture liên kết bị host hạn chế. Bộ đầy đủ được chạy lại sau thay đổi ngữ cảnh cuối; log `.verification/clean-speech/python-final.log`.
- UI: **207/207 đạt**. TypeScript/Vite production build đạt. Rust offline: **21 đạt**, một bài xác định tiến trình sở hữu TCP được lọc vì giới hạn sandbox đã biết; đây không phải bằng chứng nghiệm thu native tương tác.
- Các regression bổ sung bao gồm nguồn Đức, Tây Ban Nha, Ý, Bồ Đào Nha, Thổ Nhĩ Kỳ, Ba Lan, Hà Lan; đầu ra Việt từ Cyrillic/Arabic/Nhật/Hàn; số Unicode, dấu âm cách chữ số, phần trăm fullwidth; SDK làm mất chữ; take thủ công; hủy ngay sau phản hồi; checkpoint, source draft và list/open nhất quán.

Đối chiếu model thật `qwen2.5:3b` theo digest của dự án, qua Ollama cục bộ đã xác thực tiến trình:

| Mẫu | Yêu cầu chat | Thời gian lượt cuối | Quan sát |
| --- | ---: | ---: | --- |
| 8 cue Trung đã từng bị chép nguyên, ID 105–112 | 1 | 8,49 s | Cả 8 ra chữ Việt, nhưng còn dịch sai thuật ngữ và thêm/bớt nghĩa |
| 8 cue Anh/Pháp/Trung/Nhật/Nga/Arabic/Hàn/Việt | 8 | 5,50 s | Tách nhóm ngôn ngữ đúng; vẫn sai “vinegar”, số âm và lượng muối |
| TTS tiếng Việt, có −5 °C và 10 ml | Không gọi chat | 8,14 s gồm nạp TTS | Preflight không báo mất chữ; WAV mono 48 kHz có 130.560 frame, chưa nghiệm thu bằng nghe |

Phép thử prompt riêng cho thấy ngữ cảnh lẫn ngôn ngữ và nhịp câu ảnh hưởng đầu ra; một mẫu không ngữ cảnh hoặc có thuật ngữ `vinegar → giấm` trả đúng, nhưng lượt đa ngôn ngữ sau vẫn có câu sai. Không coi thay prompt/tách nhóm là bằng chứng đã chữa đúng nghĩa. Chưa tự thay model, tải model mới hoặc dựng bộ từ điển riêng cho một ngôn ngữ. Khi cần bảo đảm thuật ngữ, xác nhận hồ sơ và đối chiếu nguồn; thiếu/sai thuật ngữ đã xác nhận sẽ bị chặn. Các phép đo chạy khi có kiểm thử khác, không dùng để công bố tăng tốc hay tỷ lệ chính xác.

Benchmark listing tổng hợp 2.696 cue: 0,569 s lần đầu, 0,245/0,252 s hai lần sau; working set từ 21,7 lên 58,0 MiB (peak 60,5 MiB). Có thêm đánh giá nội dung so với listing cũ, vẫn không nạp SDK TTS, không mở WAV tự động và không trả cue trong danh sách. Đây là benchmark tổng hợp, không phải tốc độ giao diện/video dài thật.

Các phát hiện review và sửa lại được ghi tại `.verification/clean-speech/final-verdict.md`; báo cáo request/response và benchmark nằm cùng thư mục. SHA-256 manifest d4147508 giữ nguyên `a10347919e5bc522d59a7ab31feb091acfcde61e1e9d8fee02a78ea1aa86e0fe`. Chưa nghiệm thu tương tác toàn ứng dụng, nghe chất lượng giọng, hoặc cam kết ASR/dịch chính xác 100%.

## Tối ưu lưu dữ liệu, phân loại giọng và waveform — 30/11/2026

Các thay đổi giữ cấu trúc dự án và cache hiện có:

- **Lưu tất cả bản dịch:** một lệnh `edit_segments` kiểm tra toàn bộ ID/văn bản trước khi sửa, dùng receipt model offline, cập nhật các đoạn và ghi bản dịch/manifest một lần. Xác nhận nội dung không đổi giữ WAV thủ công; thay nội dung làm hết hạn giọng tương ứng. Cả nhóm có chung revision. Pause/cancel sau khi ghi artifact vẫn lưu đủ nhóm để tiếp tục; lỗi lưu giữ bản nháp trên UI để thử lại.
- **Phân loại hai giọng:** checkpoint từng câu dùng journal/fsync hiện có, gộp manifest mỗi 50 câu; transcript/bản dịch và project event được xuất ở biên kết thúc, tạm dừng hoặc lỗi. Resume từ journal cập nhật lại artifact kể cả khi toàn bộ nhãn giọng đã có. Tiến độ vẫn gửi từng câu.
- **Waveform:** chuẩn hóa theo khối 16.384 frame bằng NumPy import lười. Giữ gain/fade, thứ tự nhân, round-to-even và checkpoint; các fixture so SHA-256 toàn WAV với thuật toán trước. Tốc độ 1 chỉ chép trực tiếp WAV PCM mono 16-bit/48 kHz có header và dữ liệu hoàn chỉnh; trường hợp khác tiếp tục qua FFmpeg. Kiểm tra alias để không ghi đè nguồn.
- **Thư viện:** `list_jobs` trả `segment_count`/`review_count` sau replay journal, bỏ cue trước deepcopy và chuyển đường dẫn. Vẫn kiểm tra đường dẫn nguồn/artifact/export được trả về. Fixture dùng chung kiểm tra quy tắc cảnh báo Python/Vue và payload `list_jobs` thật đi qua component thư viện.

Benchmark dữ liệu tổng hợp trên máy hiện tại, không chạy model hoặc sửa dự án người dùng:

| Phép đo | Trước | Sau |
| --- | ---: | ---: |
| CLI lưu 5 bản sửa trên dự án 2.696 đoạn | 2,191 giây / 5,08 MB stdout | 0,396 giây / 1,02 MB stdout |
| Lưu checkpoint phân loại 100 câu, classifier giả lập | 5,038 giây / 10,73 MB JSON/SRT | 1,379 giây / 0,237 MB gồm journal |
| Chuẩn hóa WAV 30 giây, median 3 lượt | 0,915 giây | 0,0233 giây |
| Đổi tốc độ 1 của WAV 3 giây, median 10 lượt | 0,0745 giây | 0,00232 giây |
| Liệt kê 1 dự án 2.696 đoạn với đường dẫn WAV riêng, median 3 lượt | 13,671 giây | 0,0342 giây |

Đây là phép đo riêng CLI, persistence, waveform và listing; không phải tốc độ toàn pipeline hay chất lượng AI. Đo waveform không gồm lần import NumPy đầu tiên. Phép đo listing chạy khi có kiểm thử khác trên máy, nên thời gian chỉ mang tính tham khảo; regression riêng xác nhận không xử lý các đường dẫn cue đã lược bỏ. Các bài mẫu waveform không thay thế việc nghe đầu ra thực tế.

Kiểm chứng lại trên mã nguồn cuối ngày **02/12/2026**, gồm bản sửa header WAV sau review: **199/199 UI tests**, TypeScript/Vite production build đạt; bộ Python đầy đủ chạy **364 bài, không lỗi, 5 bỏ qua** trong 148,287 giây bằng TEMP/TMP ngắn và chuẩn hóa tại `.verification/rt`. Rust offline: **21 bài đạt**; bài truy vấn tiến trình sở hữu cổng TCP bị sandbox trả Windows 5 trong lượt trước, cùng giới hạn đã biết. Lượt cuối chạy với `--skip listener_owner_matches_the_actual_process_and_port`. Năm ca Python bỏ qua gồm hai bài live AI và ba fixture tạo hardlink/directory link bị host chặn; test hardlink WAV từng đạt khi dùng TEMP mặc định. Review độc lập ngày 02/12 xác nhận trường hợp PCM hợp lệ vẫn chép trực tiếp, header sai chuyển qua FFmpeg và không còn phát hiện cần xử lý. Không nghiệm thu model thật hoặc bộ cài NSIS trong lượt tối ưu này.

Bằng chứng cục bộ: `.verification/optimization-resume-{ui,build,python,rust}.log` cho lượt cuối ngày 02/12; `.verification/optimization-final-{ui,build,python,rust}.log`, `optimization-rust-supported.log`, `batch-edits-final.log`, `batch-save-benchmark.json`, `gender-after.json`, `summary-list-benchmark.json` và các báo cáo `gender-optimization-report.md`, `summary-optimization-report.md`, `audio-optimization-report.md`, `optimization-review-findings.md` cho quá trình triển khai/review.

## Loading theo thao tác — 26/11/2026

Trạng thái chờ gắn với tên thao tác và ID đích: chỉ nút đang lưu/mở/dịch/tạo giọng/nhập tệp có vòng quay và nhãn tương ứng; thao tác không liên quan không bị hiểu nhầm là đang chạy. Trạng thái lệnh được đặt trước khi chờ và xóa trong `finally`. Màn rà soát phân biệt lưu một đoạn và lưu tất cả, kể cả chỉ còn một bản sửa; số đã lưu cập nhật sau mỗi lần ghi thành công. Tiến độ xử lý và cài đặt tiếp tục dùng dữ liệu thật sẵn có.

Nghe/xem kết quả có trạng thái riêng, không giữ khóa xử lý; ID yêu cầu và ID dự án ngăn phản hồi cũ thay nội dung hoặc xóa loading mới. Đổi dự án xóa các trạng thái media đang chờ ngay. Video nguồn báo tải/buffering, kết thúc khi nhận metadata/canplay/error; lớp báo chờ không chặn điều khiển phát video. Các trạng thái danh sách trống không xuất hiện trong lúc đang tải danh sách ban đầu. Spinner tĩnh khi người dùng bật giảm chuyển động; nút có `aria-busy`, thông báo trạng thái có nhãn đọc được.

Đạt **189/189 kiểm thử UI**, TypeScript/Vite build và kiểm tra whitespace. Log `.verification/loading-ui-full.log`, `loading-build.log`, `loading-diff-check.log`; RED/GREEN cho lifecycle, thư viện/thiết lập và các bộ soạn thảo ở `loading-actions-*`, `loading-library-*`, `loading-editors-*`. Có kiểm thử mount App và toàn bộ SFC để chờ một lệnh lưu, kiểm tra đúng nút hiện loading, khóa bấm lặp và trở lại trạng thái bình thường sau khi lưu. Các ca lỗi/hủy/đổi dự án và hai yêu cầu media hoàn tất khác thứ tự được kiểm tra riêng. Không chạy model hoặc sửa dự án người dùng trong lượt kiểm thử UI này.

QA hình ảnh với Edge headless và các component thật trên fixture tổng hợp: năm ảnh rà soát lưu một/hàng loạt, mở đúng dự án, chờ video và kiểm tra hệ thống ở 1280×860/1920×1030 đều đạt, không tràn ngang hoặc lỗi JavaScript. Kiểm tra pending → success/error, `aria-busy`, lớp chờ video không chặn chuột và giảm chuyển động. Báo cáo/ảnh ở `.verification/loading-ui-qa/`; shell điều hướng/status trong fixture mô phỏng App, còn lifecycle App đầy đủ được kiểm tra bằng bộ test tích hợp nói trên. Helpers riêng đã được đóng.

## Độ trễ khi lưu bản dịch thủ công — 26/11/2026

Đo trên fixture 2.696 đoạn tìm được vòng tìm lời gốc cũ cho từng đoạn trong `App.storeJob`, làm ghép draft tốn 615–653 ms mỗi lần cập nhật. Dùng một Map theo ID đưa phần xử lý đó xuống 10,6–15,5 ms trong cùng bộ đo, giữ bản sửa tay qua đổi thứ tự/thêm/xóa đoạn và chuyển dự án. Đây là thời gian handler, không bao gồm render/native.

Python trước đây hỏi `/api/tags` ba lần khi lưu một bản dịch và phát hai project event. Lưu tay nay chỉ so cấu hình với receipt đã lưu, không cần liên lạc Ollama, giữ digest cũ khi cấu hình khớp; xử lý/dịch/tạo giọng tiếp theo vẫn kiểm tra trọng số thật. Đổi model, prompt hoặc sampling đã biết vẫn làm kết quả tự động cần cập nhật. Bỏ lần ghi/phát event trung gian trùng: context kết thúc vẫn ghi bền vững trước khi trả kết quả, kể cả qua ranh giới tạm dừng. Giữ nguyên kiểm tra nội dung và cơ chế WAV.

Benchmark qua CLI thật trên fixture, gồm khởi động tiến trình Python mới: **0,50–0,56 giây/lần**, ba mẫu, một project event mỗi lần; `.verification/save-latency/cli-after.json`. Không đo thao tác desktop thật hoặc sửa dự án người dùng. Profile trước/sau, benchmark handler và RED/GREEN nằm cùng thư mục.

Kiểm thử: **169/169 UI đạt**, **325 bài Python không lỗi (4 bỏ qua)**, TypeScript/Vite build đạt. Log `save-latency/{ui-full,python-full,build}.log`; kiểm tra riêng việc lưu offline, stale/receipt, tạm dừng và kiểm tra trọng số khi tiếp tục nằm trong `python-green.log` và `project-refresh-final.log`.

## Màn rà soát cảnh báo bản dịch — 26/11/2026

Bấm **Cần kiểm tra** ở cột Bản dịch mở dialog hai vùng: danh sách cảnh báo có tìm kiếm/phân trang và chi tiết lời gốc/bản dịch sửa được. Bộ lọc tách điều kiện cần sửa để tạo giọng mới khỏi cảnh báo nội dung, nguồn và đồng bộ. Thông tin tác động dựa trên bản đã lưu; bản sửa có phần xem trước riêng và dùng chung draft với bàn làm việc. Giữ cảnh báo ngôn ngữ ở mức thông tin, không thêm lần gọi model hoặc tự dịch lại.

Kiểm thử: **167/167 bài UI đạt**, **320 bài Python không lỗi (4 bỏ qua theo môi trường)** và **TypeScript/Vite build đạt**. Log `.verification/review-ui-full.log`, `review-python-full.log`, `review-build.log`. Regression bao phủ phân loại lời trống/ký hiệu/khoảng lặng, cách đọc riêng, stale, WAV có điều kiện; filter/tìm kiếm/phân trang/giữ đoạn đã sửa; lưu một hoặc nhiều đoạn bằng API hiện có, lỗi giữa chừng, nhập sai, giữ draft qua đóng dialog và giữ WAV thủ công khi xác nhận nội dung không đổi. Chọn cảnh báo ở trang sau tự hiện đúng trang và chỉ cuộn danh sách trong dialog.

QA bằng Edge headless với fixture tổng hợp, không đọc/ghi dự án người dùng: 1280×860 và 1920×1030, gồm nguồn dài 20.000 ký tự, ô sửa/nút lưu nhìn thấy ngay, lưu một đoạn có thông báo, không tràn ngang hoặc lỗi JavaScript. Ảnh và `report.json` ở `.verification/review-ui-qa/`. Đây là kiểm tra UI và hợp đồng sửa/lưu; không phải nghiệm thu toàn bộ TTS/xuất video hay bộ cài production.

## Tái hiện và xử lý model bị lặp token — 26/11/2026

Đã kiểm tra dự án `86aa4fa32f7a41f4afec37f6a7372e1b` và chạy lại **từ đoạn 1 của bước dịch** trên dữ liệu thử trong `.verification/ollama-86aa4fa3`. Không chạy lại ASR, TTS hoặc xuất video trong lượt này. SHA-256 manifest dự án gốc giữ nguyên `f5a13c43b50ad8f25e517c63a5998fa1ffae1257f193a96efa0e1514bc524a8a`; 424 bản dịch đã lưu vẫn có thể dùng lại.

- Baseline lặp lại đúng lỗi ở yêu cầu thứ 54, nhóm 425–432, sau 424 kết quả. Body HTTP 500 là `prediction aborted, token repeat limit reached`. Thử thêm streaming với cùng cấu hình cho thấy model lặp từ “là” trong giá trị của ID 425, chưa có JSON hoàn chỉnh; không phải lỗi parser của app hoặc tràn context thông thường.
- Thử `repeat_penalty=1.1` chạy hết nhưng làm tăng lỗi ở mẫu đầu: 424 đoạn có 11 chuỗi trống/39 cờ kiểm tra, so với baseline 4/20. Không dùng mức này làm mặc định.
- Chọn mức nhẹ `1.05` theo [generation_config chính thức của Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/generation_config.json). Mức này vượt nhóm 425 nhưng model còn trả JSON bị cắt ở nhóm 721–728. Bộ xử lý nay chỉ đọc các trường chuỗi hoàn chỉnh từ đầu object, không sửa nội dung hoặc đoán chuỗi đang dở; ID trùng bị loại là mơ hồ. Những phần thiếu giữ `''` và đánh dấu để sửa tay. Toàn bộ nhóm bị JSON hỏng/chưa hoàn tất có lý do rà soát riêng.
- Lỗi HTTP 500 đã biết do repeat guard được chuyển thành kết quả có cờ; mất kết nối, hết bộ nhớ, HTTP 400 hoặc HTTP 500 không rõ nguyên nhân vẫn dừng với lỗi kỹ thuật. Không tự thử lại yêu cầu model, không đổi model, batch 8 hoặc tắt guard của Ollama.
- Lý do rà soát được giữ qua callback, aggregate, checkpoint, tái sử dụng cache và JSON artifact. Một lượt dịch lại khỏe mạnh có thể xóa lý do generation cũ dù chuỗi mới giống chuỗi cũ; sửa tay/nhập bản dịch cũng xóa lý do này, vẫn kiểm tra nội dung như trước. Giá trị sampling tùy chỉnh tham gia identity/invalidation; giá trị mặc định tương đương không làm hết hạn các kết quả đã lưu.

Lượt cuối `fixed-one-pass-full` hoàn tất **2.696 ID bằng đúng 337 yêu cầu**; kiểm tra danh sách ID xác nhận mỗi ID chỉ được gửi một lần. Nhóm 721–728 được gắn cờ lỗi generation, bước dịch tiếp tục tới cuối. Có **81 chuỗi trống**, đều có lời gốc chứa chữ/số, cần người dùng sửa trước TTS. Đây là nghiệm thu luồng dịch và xử lý lỗi, không phải xác nhận bản dịch chính xác hay toàn bộ video đã xuất thành công. Lượt chạy qua đêm không dùng thời gian wall-clock làm benchmark tốc độ.

Thử tiếp tục riêng từ 424 kết quả của dự án gốc: nhóm 425–432 xử lý được trong **một yêu cầu**, không cần dịch lại 424 đoạn. Dữ liệu dự án gốc không thay đổi. Bằng chứng: `baseline/summary.json`, `baseline/failure.json`, `baseline-stream-425/partial-output.txt`, `fixed-one-pass-full/{summary,translations,review-issues}.json` và `fixed-resume-425/summary.json` trong thư mục kiểm thử trên. Các báo cáo chứa dữ liệu thử cục bộ và không đưa lên Git.

Kiểm thử cuối: **317 bài Python không lỗi (4 bỏ qua), 132/132 bài UI và build TypeScript/Vite đạt**. Log `.verification/ollama-recovery-{python,ui,build}-final.log`. Các bài regression bao phủ prefix JSON bị cắt, key lặp, giá trị có escape, giữ cảnh báo qua cache/callback, xóa cảnh báo khi sửa/dịch lại, không gửi lại model, và phân biệt lỗi nội dung với lỗi kỹ thuật.

## Lỗi Ollama HTTP 500 và trạng thái bản nháp — 25/11/2026

Nhật ký thực tế ghi `/api/chat` trả HTTP 500 lúc 14:35:00 sau 424/2696 đoạn đã lưu. Dữ liệu dự án xác nhận 424 chuỗi có thể dùng lại và khóa dịch khớp danh tính đã lưu. Chỉ gọi chẩn đoán riêng nhóm 425–432 một lần trên Ollama local của project (0.40.16): trả HTTP 200 sau 7,656 giây. So sánh manifest trước/sau khớp; không lưu kết quả chẩn đoán vào dự án và không chạy tiếp video. Báo cáo nằm trong `.verification/ollama-425-diagnosis.json`. Không tái hiện được lỗi 500 khi model đã được nạp lại; log cũ không giữ body lỗi HTTP nên chưa xác định được nguyên nhân nội bộ của lần 500 đầu.

- Thông báo dịch trước đây bỏ mất mã HTTP. Adapter nay giữ status có kiểu riêng, hiển thị mã HTTP và hướng dẫn tiếp tục; giữ body riêng khỏi thông báo/log công khai, vẫn nhận biết hết bộ nhớ. Không tự thử lại yêu cầu model.
- Bản dịch đầu tiên được đẩy về khi bản dịch cũ thiếu/null làm draft rỗng mặc định bị nhận nhầm là sửa tay: gây “Chưa lưu” giả và khóa thao tác. Phân biệt ID đã có bằng `Map.has` thay vì lấy bản dịch mới làm mốc so sánh. Sửa tay thật, kể cả xóa trắng một bản dịch đã có, vẫn được giữ.
- Các đoạn đang chờ dịch có cờ stale trước đây bị cộng vào “Cần kiểm tra”. Chỉ cộng stale/needs_review khi đã có chuỗi kết quả (kể cả chuỗi rỗng do model trả); cảnh báo dịch cụ thể, ASR, thời lượng và âm thanh vẫn độc lập. Đoạn chưa dịch không còn hiện giải thích sai rằng nguồn vừa thay đổi.

Đạt **49 bài Python liên quan provider/dev-profile/ngữ cảnh dịch**, **132/132 UI tests** và build TypeScript/Vite. Log RED/GREEN: `.verification/ollama-http-{red,green}.log`, `translation-draft-{red,green}.log`, `pending-review-{red,green}.log`; build `.verification/ollama-ui-build.log`. Với cửa sổ đang giữ bản nháp giả trong bộ nhớ, cần khởi động lại app và mở dự án đã lưu để tiếp tục; bản sửa không tự xóa draft đang tồn tại vì có thể là sửa tay thật.

## Nhất quán và tiếp tục pipeline — 25/11/2026

Kết quả: bộ Python **290 bài, không lỗi, 4 bài bỏ qua**, **128/128 UI tests** và build TypeScript/Vite đạt. Sau bổ sung nhãn đơn vị tiến độ ASR, chạy lại nhóm project/ASR và toàn bộ UI/build. Log: `.verification/pipeline-python.log`, `pipeline-progress-unit.log`, `pipeline-ui.log`, `pipeline-build.log`.

- Ngữ cảnh dịch có nhóm mảnh câu chỉ đọc, tên/xưng hô tùy chọn, bản dịch lân cận ở cả hai phía và gợi ý độ dài theo mốc gốc. Kiểm tra một lượt gọi, không lặp vì ngôn ngữ, giữ nguyên chuỗi trả về và ID/thời gian. Đoạn dịch lại không nhận bản dịch cũ của chính nó làm ngữ cảnh.
- Cách đọc là thay thế literal có ranh giới từ, ưu tiên tên dài và không thay thế nối tiếp. Nội dung TTS thực tế được lưu riêng, chuẩn hóa chữ số Unicode đúng với provider; cache, tạo mới và tạo lại dùng cùng cách tính. Bản dịch/SRT và WAV thủ công được giữ. Tùy chọn trống tương thích dự án cũ; đổi/xóa tên/xưng hô hoặc cách đọc làm hết hạn đúng bước phụ thuộc.
- Cảnh báo nhận dạng/nhịp đọc và các cờ cũ dùng cùng bộ lọc ở ba cột. Cảnh báo không khóa tạo giọng/xuất video. Sửa nội dung nguồn xóa cảnh báo ASR đang hoạt động; thông số nhận dạng ban đầu vẫn là provenance. Đồng bộ dùng khoảng nghỉ tối đa 0,75 giây trước khi tăng tốc/cắt, không vượt câu kế tiếp/cuối video hoặc đổi mốc gốc.
- ASR kiểm tra dừng giữa lúc giải mã, lưu các khối hoàn thành, bỏ checkpoint cũ khi nguồn/model đổi, tiếp tục với thời gian tuyệt đối và ID cuối ổn định. Kiểm tra khối im lặng, câu biên có sai lệch timestamp và các câu giống nhau chồng thời gian trong cùng cửa sổ. Chỉ ghép trùng một đối một giữa cửa sổ kế cận; giả thuyết khác nhau được giữ kèm cảnh báo. Tiến độ khối âm thanh phân biệt với số đoạn thoại đã chốt.
- Journal giọng đọc được xác minh khi đọc và khi mở thư mục dự án: đường dẫn tương đối, cấm thoát thư mục, guard ID/revision/generation, bỏ tail bị ghi dở và sửa tail khi ghi tiếp. Kiểm tra lỗi append, lỗi snapshot, journal cũ bị khóa, gộp định kỳ và đọc không ghi tệp. Bốn lỗi phát hiện trong review đã được tái hiện trước sửa và kiểm tra lại sau sửa (`pipeline-review-red.log`, `pipeline-review-green.log`).

Benchmark lưu dữ liệu giả lập 3.000 đoạn, 100 lần cập nhật: lưu toàn manifest mất **19,274 giây / 109,12 MB payload JSON**; journal kèm hai snapshot mất **1,941 giây / 2,24 MB**. Phần lưu nhanh hơn **9,93×**, giảm **97,94%** payload trong lượt đo này. Replay ở lần 99 (journal chưa gộp) và trạng thái cuối đều khớp. Đây là benchmark riêng persistence, không đo tốc độ inference hoặc I/O vật lý của hệ điều hành. Kết quả ở `.verification/pipeline-persistence-benchmark.json`; fixture tạm đã được dọn.

Lượt này dùng fixture tổng hợp, adapter AI giả lập và các bài media/FFmpeg sẵn có. Không tải model, chạy lại hoặc chuyển đổi dự án người dùng, thay OS/toolchain hay nghiệm thu bộ cài. Chất lượng thực tế của chia khối ASR/ngữ cảnh dịch/cách đọc cần nghe và xem bằng video mẫu trong lần test dev tiếp theo.

## Đồng bộ theo dõi ba cột — 25/11/2026

Đạt **125/125 UI tests** và build TypeScript/Vite. Log: `.verification/sync-follow-ui.log`, `.verification/sync-follow-build.log`.

Lời gốc, Bản dịch và Giọng đọc dùng cùng progress ID và tùy chọn Theo dõi mới nhất trong App. Tắt hoặc xem thủ công ở một cột tạm dừng cả nhóm; bật lại từ cột bất kỳ xóa các bộ lọc cục bộ và đưa cả ba tới cùng đoạn. Kiểm thử gồm trang cuối 90/90 của fixture 2696 đoạn, cùng ID qua chuyển bước dịch/tạo giọng, tìm kiếm và bộ lọc cảnh báo ở các cột khác, checkpoint không tự bật lại theo dõi, đổi dự án đặt lại mặc định, và giữ nguyên video/bản nháp. Không thay đổi engine hay chính sách dịch.


## Tự theo dõi kết quả dịch và giọng đọc — 25/11/2026

Đạt 122/122 UI tests, 7/7 kiểm thử App tích hợp, 6/6 test progress Python hiện tại và build TypeScript/Vite. Log `.verification/live-follow-ui.log`, `.verification/live-follow-integration.log`, `.verification/live-follow-python.log`, `.verification/live-follow-build.log`.

- Progress event có thêm `segment_id` tùy chọn; event cũ giữ nguyên hình dạng. Bản dịch dùng ID cuối theo thứ tự transcript trong nhóm đã nhận, không dùng số lượng hoàn tất làm chỉ số. Giọng đọc gửi ID ở mỗi progress, cả khi dùng WAV thủ công/cache, giữ nguyên nhịp checkpoint.
- Cột đang chạy tự chuyển trang 30 đoạn và cuộn dọc tới đúng ID. Có nút bật/tắt Theo dõi mới nhất, giữ vị trí khi xem thủ công và kiểm tra lại project/stage/ID trước khi cuộn sau nextTick.
- Theo dõi không phát sinh select/seek, không đổi bản nháp hoặc vị trí video, không cuộn ngang hay điều khiển cột khác. Bộ lọc ngôn ngữ vẫn chỉ cảnh báo.
- Kiểm tra bằng fixture Python, component Vue và App đầy đủ với 2696 đoạn; không chạy AI hoặc sửa dữ liệu dự án thật.

## Giao diện năm cột ngang — 20/11/2026

Kết quả: **106/106 UI tests đạt**, kiểm tra TypeScript và build production đạt. Log: `.verification/horizontal-ui-final.log`, `.verification/horizontal-build-final.log`.

- Bàn làm việc thay sidebar/trang xử lý rời bằng năm cột không xuống hàng: Video gốc, Lời gốc, Bản dịch, Giọng đọc, Kết quả. Cuộn ngang ở 1280px; ở 1920px đủ năm cột với vùng nội dung cuộn riêng và nút bước cố định.
- Thư viện dự án có tìm kiếm, mở/xóa có xác nhận. Danh sách trả về không kèm cues không được báo sai 0 đoạn; dùng receipt nhận dạng hoặc số đoạn đã nạp.
- Bộ soạn lời thoại có tìm kiếm, phân trang, liên kết chọn cùng ID qua ba cột và seek video; bản xem trước 90 giây báo giới hạn thay vì tua nhầm. Bộ lọc gồm translation_error, translation_needs_review và translation_stale, giữ cảnh báo mềm.
- Bản nháp nguồn/bản dịch/tùy chọn/model/âm lượng giữ qua chuyển dự án. Không báo chưa lưu chỉ vì chuỗi model có khoảng trắng đầu/cuối. Kết quả chưa có/null hiển thị an toàn; chuỗi rỗng đã được model trả về được giữ/đếm riêng với đoạn chưa xử lý.
- Preview media kiểm tra ID dự án và thứ tự request để kết quả cũ không đè dự án mới. Chuyển video xóa cờ proxy cũ, nguồn video mới được resolve lại cả khi nhân bản.
- Test tích hợp mount App và toàn bộ SFC với fixture 2696 đoạn; chỉ giả lập ranh giới OS/Tauri. Không đọc/ghi dự án thật trong test.
- Kiểm tra desktop thật bằng dữ liệu có sẵn chỉ dùng check/list/get/media URL và điều hướng; không bấm chạy/dịch/lưu/xuất/xóa. Đã kiểm tra 1280×860 và cửa sổ phóng to 1920×1030; nhật ký build/test ở `.verification/horizontal-*`.


## Dịch một lượt, cảnh báo không chặn xử lý — 20/11/2026

Chính sách hiện tại theo yêu cầu mới của người dùng thay thế việc thử lại và chặn ngôn ngữ bên dưới: đích vẫn là tiếng Việt, nhưng mỗi đoạn đang cần dịch chỉ được gửi một lượt, có thể theo nhóm. Giữ nguyên chuỗi model trả về, kể cả tiếng khác, khoảng trắng hoặc chuỗi trống; gắn cờ để người dùng xem/sửa. Chuỗi đã lưu được dùng lại khi tiếp tục, cả khi có cờ; không tự dịch lại vì cờ. Một lần người dùng bấm **Dịch lại**, sửa nguồn hoặc chủ động chạy lại bước là yêu cầu mới. Dữ liệu cũ chưa có chuỗi kết quả không được tự coi là đã dịch xong chỉ vì có cờ lỗi.

`translation_error` là tên trường cũ giữ để tương thích; giờ có ý nghĩa cảnh báo. Nó không làm mất hiệu lực receipt/cache, không chặn sửa/nhập bản dịch, nhập WAV, tạo giọng, đồng bộ hay xuất. Gỡ cả kiểm tra ngôn ngữ trong provider TTS. Bộ phát hiện ngôn ngữ không tải/nạp được hoặc lỗi khi tính điểm chỉ sinh cảnh báo; dependency này là tùy chọn đối với trạng thái sẵn sàng, Setup vẫn cài bình thường. Hủy/tạm dừng và ngôn ngữ đích không hỗ trợ vẫn giữ hành vi riêng.

Không thay đổi ID, lời gốc hoặc start/end khi dịch. Schema chỉ yêu cầu chuỗi JSON, không ép khoảng ký tự Latin. JSON lỗi cấu trúc, lỗi kết nối/model, văn bản thực sự không tạo được chunk SDK, waveform rỗng/không hữu hạn và tệp không hợp lệ vẫn là lỗi kỹ thuật; không thêm lần gọi model để chữa chúng và không chèn âm thanh giả cho lời thoại. Đổi nội dung dịch làm recording cũ cần tạo lại kể cả khi có cờ; recording không đổi vẫn được dùng lại và tệp recording cũ được giữ trên đĩa.

Kiểm thử RED→GREEN xác nhận giữ nguyên đầu ra ngoại ngữ, lưu cờ trong artifact, tiếp tục hết pipeline với text đọc được, sửa/nhập/dịch lại không bị chặn vì ngôn ngữ, dùng lại checkpoint có cờ, số thứ tự/mốc thời gian giữ nguyên và không dùng recording cũ cho lời đã đổi. Kiểm thử cuối: **248 bài Python — 244 đạt,4 bỏ qua theo môi trường**; **57/57 UI**; **vue-tsc + Vite build** đạt; **8 nhóm kiểm kê PowerShell** đạt. Log: `.verification/advisory-python-full.log`, `advisory-pipeline-red.log`, `advisory-edges-red.log`, `advisory-recording-red.log`, `advisory-pipeline-final.log`, `vi-output-one-pass-provider-focused.log`.

Lượt thật với daemon thuộc project trên127.0.0.1:11435: Qwen3B nhận đúng **1 yêu cầu chat cho3 đoạn**, trả ba chuỗi tiếng Pháp; cả ba chuỗi được giữ nguyên và nhận cảnh báo. Thử riêng câu tiếng Pháp có cờ `robe bleue` qua VieNeu ONNX/CPU tạo được38400 frame ở48kHz, peak PCM16=18408. Snapshot ID/start/end không đổi; SHA-256 manifest dự án người dùng trước/sau không đổi. Bằng chứng: `.verification/advisory-live-2026-11-20/result.json` và `advisory-live-proof.log`. Đây là kiểm tra hành vi một lượt/cảnh báo/TTS, không phải nghiệm thu độ đúng nghĩa hoặc toàn bộ video người dùng.

## Ngôn ngữ đích tiếng Việt và kiểm tra trước TTS — 19–20/11/2026

Phần này ghi lại chính sách chặn cũ để truy vết; chính sách đang dùng là **Dịch một lượt, cảnh báo không chặn xử lý** ở trên.

Ngôn ngữ đích được lưu rõ là `vi` trong dự án mới và mặc định khi mở dự án cũ; đọc dự án cũ không ghi lại manifest hoặc đổi cache dịch. VieNeu hiện chỉ hỗ trợ đích tiếng Việt. Schema sinh bản dịch dùng các khoảng ký tự Latin/tiếng Việt có neo, tách dấu ngoặc kép ASCII và backslash khỏi giá trị để giữ ranh giới JSON. Sau khi sinh vẫn kiểm tra JSON, ID, chữ/số, hệ chữ và ngôn ngữ; không dựa hoàn toàn vào grammar của backend.

Thử nghiệm thật cho thấy chỉ kiểm tra ký tự chưa đủ: ID21 còn `窒息` sau bốn lượt, ID1214 tự thêm ID1215, và lượt sửa cấu trúc đầu tiên ở2269–2271 lại trả tiếng Pháp. Báo cáo đó được giữ dưới tên `.verification/vi-output-repair-2026-11-19/result-structural-only.json`; nó chỉ xác nhận WAV không rỗng. Vì vậy đã bổ sung Lingua2.1.1 offline, ghim cho Python3.11 và nối vào requirements, Setup và cả hai bộ kiểm kê dependency. Model ngôn ngữ đi kèm wheel; runtime không gọi dịch vụ ngoài.

Bộ kiểm tra dùng Việt/Anh/Pháp, từ hai từ, từ chối khi xác suất tương đối Anh/Pháp≥0,80 và Việt≤0,025; một detector và kết quả văn bản NFC được cache có giới hạn. Đây là ngưỡng đã thử trên dữ liệu thực, không phải cam kết xác suất dịch đúng. Tên riêng có chữ hoa, cách gọi tên kèm `à/ạ/ơi/nhé/nhỉ/nha`, số, tiếng Việt không dấu và các đoạn ngắn mơ hồ có regression. Ca thật421 `Ông Ramírez à` được giữ. Thiếu thư viện có lỗi yêu cầu Setup thay vì âm thầm bỏ kiểm tra. Lượt dịch thứ tư chỉ dùng câu nguồn và chỉ dẫn tiếng Việt, giữ style/glossary, bỏ ngữ cảnh và câu trả sai trước đó; tổng số lượt vẫn là bốn và các nhóm đạt được lưu ngay.

Trước tạo giọng hoặc dùng WAV cache, engine kiểm tra bằng câu nguồn thật. Provider TTS kiểm tra độc lập hệ chữ/ngôn ngữ và chuẩn hóa SDK trước khi nạp model; không tự coi bản dịch là nguồn. Chữ số Unicode được chuyển sang ASCII cho cả chuẩn hóa lẫn infer. Kiểm tra xuất video trực tiếp cũng yêu cầu bản dịch hợp lệ.

Người dùng chọn **giữ Qwen3B và đánh dấu đoạn còn lỗi**. Trường `translation_error` và `translation_needs_review` được lưu trong manifest/artifact; các đoạn cũ lỗi được ghi nhận trước khi gọi model, nên dừng ở một ID không che mất các lỗi phía sau. Bản dịch mới chưa chạy chưa bị gọi là lỗi; tạm dừng, hủy và thiếu bộ kiểm tra ngôn ngữ cũng không biến các đoạn đang chờ thành lỗi nội dung. Có cờ lỗi thì chặn receipt dịch/audio/căn chỉnh/xuất, tạo lại một câu và WAV cache. Giao diện có lý do từng dòng, số lượng, bộ lọc **Cần kiểm tra (N)**, phân trang theo kết quả lọc và **Xem tất cả**.

Rà soát dữ liệu thật cũng phát hiện giới hạn của số đo ngôn ngữ: 2269=`vêtú d'une simple` vẫn được Lingua cho điểm Việt1,0; 2270 bị lặp, thêm ý và còn `l'argent`. Báo cáo số đo/WAV được giữ dưới tên `.verification/vi-tts-language-samples/result-language-detector-only.json`, không coi là nghiệm thu bản dịch tiếng Việt. Hai đoạn đó cùng hai lỗi nội dung quan sát được ở1175/1176 đã gắn cờ QA; không ghi câu dịch thay thế bằng tay.

Trạng thái dự án15596 trong lượt19/11: **241 đoạn cần kiểm tra** gồm237 lỗi do bộ kiểm tra và4 cờ QA. Các lượt chạy Qwen qua code đã thay đổi225 bản dịch so với bản sao trước sửa, giữ2471 bản dịch khác; các con số này không xác nhận độ đúng ý. Lượt đánh dấu thay đổi0 nội dung dịch và đối chiếu giữ nguyên SHA-256 của toàn bộ2268 WAV cũ. Đã xác nhận2269/2270 có cờ thì bị chặn trước TTS. Bằng chứng: `.verification/vi-output-final-marking-2026-11-19/result.json`, `project-before.json`, `translation-before.json`, `vi-mark-translation-errors.log`. Không tải7B và không chạy lại/xuất toàn bộ video.

Rà soát cuối20/11 sửa thêm ba đường đi: chỉ exception `TranslationContentExhausted` mang đúng các ID hết lượt lỗi nội dung mới gắn cờ cho câu đang trống; lỗi kết nối, model/bộ nhớ/dependency và những ID chưa gửi vẫn giữ trạng thái chờ. Một câu QA được model trả y nguyên sẽ bị từ chối ngay trong kiểm tra từng ID, nên câu hàng xóm đã sửa vẫn được lưu và chỉ ID lỗi thử lại. Khi sửa câu có cờ QA, recording nhập tay được giữ giống trường hợp bản dịch cũ sai hệ chữ; đổi lời vốn hợp lệ chưa có cờ vẫn làm recording cũ cần cập nhật. Nội dung giữ nguyên sau trim/NFC không tự xóa được cờ qua batch, sửa, dịch lại hay import.

Lượt thử mới của người dùng là dự án `e7982278`, dừng ở802, đã có803 bản dịch. Đã sao lưu rồi gỡ1.892 cờ lỗi gắn nhầm vào những câu chưa thử; chúng trở về chờ. Giữ cờ802, đánh dấu803 còn tiếng Pháp và bảy cặp18–24 quan sát được bị lấy ý từ đoạn lân cận. Trạng thái mới: **9 đoạn cần kiểm tra**,1.892 đoạn chưa dịch; các bước đánh dấu không sửa nội dung dịch. Bằng chứng: `.verification/vi-pending-flag-recovery-2026-11-20/result.json`, `.verification/vi-source-alignment-review-2026-11-20/result.json` cùng bản sao manifest/artifact trước mỗi lượt.

Đã kiểm tra bằng cửa sổ Tauri thật: ngôn ngữ đích là Tiếng Việt, hệ thống sẵn sàng, mở lại dự án mới và lọc **Cần kiểm tra (9)** hiển thị đúng các hàng/lý do, có **Xem tất cả**. Bộ lọc giữ số đoạn gốc và nhãn audio, không đánh số lại thành01/02. Cửa sổ có lúc trắng tạm thời trong lúc phát triển; sau tải lại/mở lại đã thao tác được, không suy đoán và thêm bản sửa runtime khi chưa tái hiện được lỗi trong code. SSR, compile template dev và client mount với2696 đoạn thật cũng không có lỗi Vue.

Kiểm thử cuối: **247 bài Python — 243 đạt,4 bỏ qua theo môi trường**; **56/56 UI** đạt; **vue-tsc + Vite build** đạt; bộ kiểm kê dependency PowerShell có7 nhóm đạt. Rà soát độc lập thông qua các sửa cuối và chạy lại5 regression trọng tâm. Log: `.verification/vi-output-python-release-check.log`, `vi-output-final-review-focused.log`, `vi-output-language-setup-inventory.log`; kiểm tra package thật trả `lingua-language-detector 2.1.1` installed. Chưa nghiệm thu chất lượng ngữ nghĩa hoặc xuất hết video.

## Khôi phục TTS khi bản dịch chỉ có dấu câu — 19/11/2026

Nguyên nhân đã tái hiện bằng thư viện VieNeu3.8.3 cài trong project: `normalize_to_chunks_v3_with_gaps('«')` trả về không có chunk, và `infer` trả waveform rỗng. Dự án2696 đoạn dừng ở1125 sau khi lưu1124 WAV; bản dịch1125 chỉ là `«`. Hai bản dịch tự động khác408=`...`,2496=`!` cũng không có lời đọc dù nguồn có chữ. Cảnh báo thiếu weightsPyTorch/GPU chỉ dẫn tới AUTO chọn ONNX/CPU, không phải nguyên nhân waveform rỗng.

Bộ dịch và checkpoint giờ kiểm tra có chữ/số khi nguồn có lời; chỉ retry các ID tự động lỗi, tái sử dụng các ID hợp lệ, không đổi prompt/model identity. Bản sửa tay không hợp lệ được báo đúng ID để chỉnh lại. Cặp nguồn/bản dịch thực sự không có lời được tạo WAV im lặng đúng thời lượng, hỗ trợ cả batch và tạo lại một câu; không dùng im lặng để che lỗi waveform của câu có lời. Lỗi synth/retime có số đoạn, thời gian, giọng và tốc độ; waveform không hợp lệ có shape/size/nonfinite. Các exception hủy/tạm dừng được giữ nguyên.

Review bổ sung các regression giữ recording nhập tay khi sửa bản dịch lỗi, đánh dấu recording cũ cần tạo lại khi nội dung hợp lệ đổi, và thống nhất trạng thái ready của edit/import. Các case retry, Unicode/số, âm thanh không hữu hạn, cache, waveform im lặng, batch và regeneration có kiểm thử. Không cài lại dependency hay tải thêm model.

Đã sao lưu manifest và artifact dịch trước khi sửa vào `.verification/tts-repair-2026-11-19`. Tác vụ dùng engine.lock và daemonOllama127.0.0.1:11435 có executable trong `.dev/tools/ollama`; không dừng/khởi động daemon khác. Chỉ408/1125/2496 được dịch lại rồi rà sửa thành tiếng Việt qua edit_segment. Giữ2693 bản dịch khác, toàn bộ1124 fileWAV cũ và1123 liên kết audio không bị ảnh hưởng;408 cần tạo lại theo bản dịch mới. Ba câu sửa đã tạo WAV48kHz thật bằng ONNX/CPU, có dữ liệu âm thanh khác0. Không chạy lại toàn bộ video.

Một giới hạn phát hiện khi rà dữ liệu: một số câu khác vẫn giữ tiếng Pháp hoặc phân bổ nội dung lệch giữa các đoạn. Kiểm tra chữ/số chỉ bảo đảm cấu trúc và khả năng tạo giọng, không xác nhận chất lượng dịch; cần đánh giá chất lượng riêng trước khi coi video hoàn chỉnh là bản dịch đã nghiệm thu.

Kiểm thử cuối: **205 bài Python — 201 đạt, 4 bỏ qua**; **49/49 UI** đạt. Bằng chứng: `.verification/tts-normalization-diagnosis.log`, `tts-translation-red.log`, `tts-waveform-red.log`, `tts-resume-red-root.log`, `tts-review-red.log`, `tts-manual-audio-red.log`, `tts-focused-green.log`, `tts-python-final-stable.log`, `tts-ui-final.log`, `tts-repair-live-reviewed.log`, `tts-repair-2026-11-19/result.json`. Dữ liệu dự án và bản sao nằm trong thư mục bị Git ignore. Review cuối đã chấp thuận thay đổi.

## Âm lượng gốc/lồng tiếng và kiểu phụ đề — 17/11/2026

Phạm vi đã triển khai theo chỉnh sửa của người dùng: hai mức âm lượng độc lập 0–100%, mặc định100/100, cấu hình phụ đề dịch và xem thử/xuất. Không thêm tách nguồn âm thanh hoặc xóa chữ trong pixels. `presentation` lưu ở cấp dự án, tách khỏi phong cách dịch. Dự án cũ nhận mặc định qua view mà không ghi khi đọc; sửa cấu hình chỉ làm mux stale. Bản xuất lưu snapshot presentation, sidecarASS/SRT theo phiên bản, và tái sử dụng aligned WAV ngay cả khi môi trường AI chưa sẵn sàng.

Mixer đọc âm thanh trực tiếp từ video nguồn, giữ stereo và mốc video zero, không dùng ASR mono16k. Kiểm thử FFmpeg thật xác nhận biên độ80%/90%, tắt từng/both track, limiter không tự tăng gain, nguồn thiếu/đến sớm/đến trễ audio và chọn đúng stream. Không bật sub thì giữ packet hình; bật sub dùng libass/H264. Preview có seek đầu vào với pre-roll2giây, giữ đúng thời điểm phụ đề và audio ở mốc bất kỳ. Hai regression review về video90độ và previewVFR đã được sửa; metadata dự án cũ thiếu kích thước hiển thị được probe bổ sung cục bộ khi render.

Kiểm thử toàn luồng dùng video tự tạo12giây trong `.verification/presentation-live`: lưu80%/90%, xuất bản stream copy rồi bản có phụ đề tiếng Việt bằng SegoeUI, kiểm tra pixels chữ, xuất ASS/SRT, xem thử từ8,2giây bằng thay đổi chưa lưu50%/60%, mở lại dự án vẫn giữ80%/90%. SHA256 video nguồn và aligned WAV không đổi; không gọi model AI. Kiểm thử hủyMKV, dọn scratch thuộc sở hữu và cache chỉ phụ thuộc hậu kỳ đã đạt. Bộ191 bài Python,49 UI và21 native cùng frontend build được kiểm tra trong lượt hoàn thiện; các bằng chứng cuối ở các file bên dưới.

Bộ Python cuối: **191 bài — 187 đạt, 4 bỏ qua** (hai live tùy chọn và hai bài cần quyền symlink). **49 UI**, **21 native** và production frontend build đạt. Kiểm tra trực quan desktop/mobile chưa thực hiện được: Computer Use dừng vì không xác minh được URL trình duyệt để áp dụng chính sách; không ghi nhận visual pass. Harness dùng dữ liệu giả nằm trong `.verification/presentation-ui`, server riêng đã dừng.

Bằng chứng: `.verification/presentation-integration-red.log`, `presentation-integration-final.log`, `presentation-python-final.log`, `presentation-native-tests.log`, `presentation-ui-final.log`, `presentation-build-final.log`, `presentation-live-smoke.log`, `presentation-live/result.json`. Dữ liệu thử, video và log bị Git ignore.

## Runtime GPU riêng cho Whisper — 17/11/2026

Thiết lập tự động chuẩn bị CUDA/cuBLAS/NVRTC/cuDNN trong `.dev/runtime/whisper-cuda` khi nhận dạng chọn AUTO/GPU và phát hiện NVIDIA tương thích. CPU bỏ qua runtime này. ASR GPU không kéo theo cài PyTorch CUDA cho TTS; lựa chọn thiết bị của từng bước vẫn độc lập. Kiểm tra hệ thống có dòng tùy chọn `Whisper GPU runtime` và nút chuẩn bị GPU khi các thành phần bắt buộc đã đủ. AUTO có thể dùng CPU nếu thiếu runtime, còn yêu cầu GPU báo lỗi rõ ràng.

Manifest trong source ghim bốn ZIP redistributable chính thức của NVIDIA: cudart 12.8.90, cuBLAS 12.8.4.1, NVRTC 12.8.93 và cuDNN 9.10.2.21 cho CUDA 12. Tổng archive **1.555.623.672 byte** được kiểm tra kích thước và SHA-256 trước giải nén. Chỉ 13 DLL cần dùng và giấy phép được trích xuất, có receipt kiểm tra hash từng file. Loader giữ handle và phạm vi tìm DLL trong tiến trình, xác minh đường dẫn module đã nạp; không tải khi nhận dạng hoặc kiểm tra trạng thái. Driver NVIDIA vẫn do máy cung cấp.

Đã cài thật vào `.dev` và chạy `large-v3-turbo` qua adapter nhận dạng ở **chế độ bắt buộc GPU** trên RTX 3050 Laptop 4 GB, driver 610.74. Cả hai mẫu đều ghi `CUDA · int8_float16`: Anh 7,152 giây → **7,163 giây xử lý**, Trung 5,592 giây → **3,454 giây xử lý**, có văn bản và mốc thời gian hợp lệ. VRAM toàn GPU quan sát cao nhất **1.209 MiB**; mỗi lượt gồm nạp model, chưa phải benchmark video dài hoặc toàn pipeline. Đối chiếu Windows module paths xác nhận cả 13 DLL từ thư mục project. PATH và CUDA_PATH cấp tài khoản/máy giữ nguyên; SHA-256 audio nguồn giữ nguyên. Không cài lại venv/TTS hay đổi driver để thử nghiệm này.

Kiểm tra tích hợp provider/system-check **16/16**, runtime GPU **19 bài — 18 đạt, 1 bỏ qua**, UI **41/41**, TypeScript và frontend production build đạt; các fixture PowerShell đạt **36 checkpoint**. Full Python cuối **156 bài — 152 đạt, 4 bỏ qua** (hai live tùy chọn, hai bài cần quyền tạo symlink). Suite dùng thư mục TEMP ngắn trong `.verification` để tránh khác biệt chữ hoa/thường và đường dẫn dài của sandbox Windows. Review độc lập đã xác nhận sửa xong hai P2: dọn file cài dở an toàn khi thử lại, và thêm resource mapping cho bản đóng gói. Nghiệm thu bộ cài NSIS và máy Windows mới vẫn thuộc bước build sau.

Bằng chứng cục bộ: `.verification/cuda-prefetch.log`, `cuda-live.log`, `whisper-gpu-smoke.json`, `whisper-gpu-integration-tests.log`, `cuda-runtime-final-tests.log`, `cuda-python-final.log`. Archive, DLL và dữ liệu thử nằm trong thư mục bị Git ignore; repository chỉ thêm source, manifest và kiểm thử.

## Thời gian xử lý video — 17/11/2026

Thẻ thời gian dùng chung trên màn hình Dự án và Lời thoại hiển thị tổng xử lý, lượt hiện tại/gần nhất, mốc bắt đầu/kết thúc, cập nhật mỗi giây và giữ kết quả khi mở lại. `job.timing` được lưu trong manifest; mỗi `run`, `run_stage`, `export` được đo bằng monotonic, gồm chuẩn bị nguồn và cleanup. Snapshot có tổng cộng dồn, thời gian lượt hiện tại và wall-clock anchor cho UI. Các thao tác đọc, chỉnh sửa, import và tạo lại một câu không tăng đồng hồ. Paused/resume chỉ cộng thời gian xử lý thật; hard interruption giữ snapshot cuối và đánh dấu tổng có thể thiếu phần chưa kịp lưu.

Frontend chỉ chạy đồng hồ khi đúng tác vụ xử lý đang hoạt động. Khi tiếp tục một snapshot cũ còn ghi running, cả ba lối chạy đóng băng anchor cũ trước khi chờ native, đến khi nhận timing mới; không cộng nhầm thời gian đã tắt app. Dự án cũ không bị dựng lại thời gian từ updated hoặc cộng các duration của bước đã ghi đè, mà hiển thị chưa có dữ liệu.

Kiểm thử đạt **39/39 UI** (bao gồm render component thật, đồng hồ mounted tick và cleanup interval, stale snapshot, mở lại dữ liệu và old-project empty state), **11/11 test timing backend** và full Python **133 bài — 130 đạt, 3 bỏ qua** (hai live tùy chọn, một symlink không được host cho phép). Fake-clock integration xác nhận đủ 7 bước + init/cleanup, loại 120 giây tạm dừng, lỗi/hủy/prepare-source failure, edits/import/read/regenerate không cộng thời gian, đồng hồ không phụ thuộc clock hệ thống đổi và recovery giữ số đã lưu. Các regression chính đã được quan sát RED trước sửa và GREEN sau sửa. Build frontend production đạt; review độc lập không còn lỗi bắt buộc sửa trong phạm vi này.

Kiểm thử thật dùng lại dự án video mẫu trong `.verification/voice-mode/live-proof/data`, audio đã có cache và FFmpeg thật, không chạy ASR/Ollama/TTS mới hoặc tác vụ người dùng. Hai lần export được ghi lần lượt **484 ms** và **500 ms**, tổng **984 ms**; mốc bắt đầu đầu tiên được giữ, dữ liệu lưu/mở lại khớp, đọc dự án không tăng bộ đếm và khoảng chờ giữa hai lượt không cộng vào tổng. Đây là kiểm tra ghi thời gian, không phải benchmark xử lý video từ đầu.

Bằng chứng: `.verification/processing-timing-ui-red.log`, `processing-timing-ui-green.log`, `processing-timing-resume-red.log`, `processing-timing-tests.log`, `processing-timing-python-tests.log`, `processing-timing-frontend-build.log`, `processing-timing-live.json` và `processing-timing-live.log`.

## Hai chế độ giọng đọc — 17/11/2026

Chế độ `single` giữ một preset cho toàn video; `gender` dùng hai preset nam/nữ do người dùng chọn và một giọng dự phòng. Nhãn tự động, confidence, khóa audio/timing/classifier và lựa chọn sửa tay được lưu theo đoạn. Phân loại chạy trước TTS, không thay transcript hoặc bản dịch; đổi giọng/map/override chỉ làm các bước từ TTS cần cập nhật. Cache WAV tính theo giọng thực dùng, text, model và tốc độ. Các dự án cũ mặc định single; so sánh tùy chọn theo giá trị đã chuẩn hóa để các trường mới không tạo báo sửa giả hoặc làm mất draft.

Classifier ONNX INT8 95.387.461 byte, repo `prithivMLmods/Common-Voice-Gender-Detection-ONNX`, revision `8d7fc28d26889a8763098f9e49fed002b15d2d3f`, SHA-256 `8ef0097a3d52219a71de74a52d35bdf4eafa96e560e5735b2c4cb31113c480b5`, Apache-2.0. Setup tải có chủ đích, staging/hash/receipt được kiểm tra trước khi thay; inference chỉ đọc model local và không gọi mạng. Model được đánh dấu tùy chọn trong cả Python và inventory PowerShell; thiếu model không chặn chế độ single. Các lối chạy auto/từng bước của dự án cũng kiểm tra model khi cần tạo hai giọng.

Đã tải model thật và chạy native ONNX Runtime CPU. Hai fixture Anh/Trung có sẵn đều được gán male. Hai fixture tiếng Việt mới tạo từ preset có metadata giới tính rõ: Hải Đăng → male, Trúc Ly → female. Kết quả này không phải benchmark độ chính xác trên các ngôn ngữ. Model tác giả đánh giá bằng tiếng Anh; nhiễu, giọng trẻ em, giọng biến đổi hoặc nhiều người trong một đoạn cần kiểm tra và sửa nhãn. Không có phân tách danh tính người nói hay tách lời chồng lấn trong tính năng này.

Kiểm tra tích hợp thật dùng video nguồn tự tạo gồm audio nam, khoảng lặng và audio nữ, trong dữ liệu scratch riêng `.verification/voice-mode/live-proof/data` (không đăng ký vào danh sách dự án người dùng). Transcript và bản dịch được nhập thủ công để không khởi động Ollama hoặc chạy lại ASR. Engine thật với classifier và VieNeu-TTS thật đã tạo đúng Hải Đăng / Đức Trí dự phòng / Trúc Ly cho ba đoạn. Đổi preset nam sang Thiện Minh giữ nguyên đường dẫn WAV nữ; sửa nhãn nam thành nữ rồi tạo lại dùng Trúc Ly; chuyển single tạo toàn bộ bằng Hải Đăng. Transcript/bản dịch và SHA-256 video nguồn được giữ. Lượt đầu mất 27,047 giây; lượt dùng lại cache sau đó 9,391 giây cũng xuất MP4 và đối chiếu packet hình thành công. Các số này không phải benchmark toàn pipeline.

Kiểm thử cuối: **31/31 UI**, **122 bài Python — 119 đạt, 3 bỏ qua** (hai live tùy chọn, một symlink không được host cho phép), frontend production build, **32 checkpoint PowerShell** và 3 probe merge tùy chọn. Review tìm được hai P2: lối chạy từ màn hình dự án bỏ qua kiểm tra classifier tùy chọn, và tùy chọn dự án cũ bị báo sửa giả sau chuẩn hóa. Cả hai đã có regression RED→GREEN; review cuối không còn lỗi bắt buộc sửa trong phạm vi này.

Bằng chứng: `.verification/voice-gender-smoke.log`, `voice-mode-fixtures.log`, `voice-mode/fixture-classification.json`, `voice-mode-live.log`, `voice-mode/live-proof/result.json`, `voice-mode-ui-green.log`, `voice-mode-ps/`, `voice-mode-python-final.log`, `voice-mode-frontend-build-final.log`. Kết quả suite cuối được ghi trong ledger của kế hoạch [hai chế độ giọng](superpowers/plans/2026-11-17-two-voice-modes.md).

## Chuyển mặc định sang Whisper Large v3 Turbo — 17/11/2026

Nhận dạng tiếp tục dùng `faster-whisper==1.2.1` và CTranslate2 `4.8.5`; model mặc định của giao diện, Python, setup và inventory đổi sang `large-v3-turbo`. Cấu hình ứng dụng trước phiên bản thiết lập 3 đang dùng `small` được chuyển một lần; các model tùy chọn khác và lựa chọn `small` lưu lại sau cập nhật được giữ. Dự án đã lưu giữ snapshot riêng, có ô chọn model nhận dạng và gửi lựa chọn qua `update_project`; backend đánh dấu ASR và các bước sau cần cập nhật, tiếp tục bảo vệ lời gốc sửa tay.

Turbo trên CUDA ưu tiên `int8_float16` khi CTranslate2 báo hỗ trợ, dùng FP16 nếu không có kiểu đó; CPU dùng INT8. Log ghi rõ thư viện `faster-whisper`, tên model, thiết bị và kiểu tính toán. Các model cũ vẫn được hỗ trợ.

Model thật đã tải và kiểm tra SHA-256 bằng receipt Hugging Face trong `.dev/models/whisper/large-v3-turbo`; `model.bin` có **1.617.884.929 byte**. Không cài lại Python, venv, FFmpeg, Ollama hay Qwen. Hai audio fixture nội bộ được nhận dạng thật qua adapter của project: Anh 7,152 giây → **10,953 giây xử lý**, Trung 5,592 giây → **8,953 giây xử lý**, đều có đoạn văn bản và mốc thời gian hợp lệ. Các số này gồm nạp model mỗi lượt, không phải benchmark so với `small` hoặc xác nhận độ chính xác trên video dài. Máy thiếu `cublas64_12.dll` từ CUDA 12/cuDNN 9 nên AUTO chuyển sang CPU INT8; chưa coi đây là nghiệm thu Turbo trên GPU.

Kiểm thử đạt: **27/27 UI**, Python **93 bài — 91 đạt, 2 live mặc định bỏ qua**, frontend production build và **23 checkpoint PowerShell** (installer 11, controller 5, inventory 7). Hai regression UI (migration một lần và lưu model theo dự án), cùng regression kiểu tính toán CUDA Turbo đều đã thấy thất bại trước thay đổi và đạt sau sửa. Test vocabulary được chỉnh để vẫn kiểm tra đúng model thiếu vocabulary sau khi mặc định thay đổi; suite system-check 7/7 đạt. Review độc lập không có lỗi bắt buộc sửa còn lại trong phạm vi này.

Bằng chứng cục bộ: `.verification/turbo-download.log`, `turbo-smoke.json`, `turbo-smoke.log`, `turbo-ui-green.log`, `turbo-python-tests.log`, `turbo-system-check-tests.log` và `turbo-frontend-build.log`. Các file model, log và clip thử đều nằm ngoài Git.

## Thiết lập từ bản clone mới

Luồng người dùng cần nghiệm thu, từ PowerShell trong thư mục có `package.json`:

```powershell
.\setup.cmd
.\dev.cmd
```

Máy thử cần Windows 10/11 x64, Windows PowerShell 5.1 và Internet; không chuẩn bị trước Node, Python, Rust hoặc Visual Studio. Có thể clone bằng Git hoặc giải nén ZIP. Thử cả đường dẫn có khoảng trắng hoặc ký tự ngoài ASCII. Setup đầy đủ phải chuẩn bị công cụ build, package frontend, runtime AI và model mặc định; ứng dụng mở được và kiểm tra môi trường sẵn sàng.

Trường hợp chỉ kiểm tra frontend/native:

```powershell
.\setup.cmd -SkipAi
.\dev.cmd -CheckOnly
.\setup.cmd -CheckOnly
```

`setup.cmd -CheckOnly` chỉ đọc trạng thái, không tải/cài. Sau `-SkipAi`, nhóm AI còn thiếu là kết quả dự kiến; vào **Hệ thống → Thiết lập tự động** trong app để hoàn tất. Đóng app và chờ tác vụ hiện tại hoàn tất trước khi chạy lại setup có cài thư viện/model. `npm run setup` và `npm run desktop` là lệnh tiện dụng khi npm đã có trên PATH; các file `.cmd` vẫn chạy được khi máy chưa có Node/npm toàn cục.

Source và metadata tái lập native toolchain nằm trong `scripts/toolchain/`. Bootstrap dựng công cụ vào `.verification/toolchain`, không yêu cầu thư mục này có sẵn trong clone. SDK MSI được đọc để giải nén payload đã xác minh, không được chạy làm bộ cài. Runtime/model/cache của ứng dụng nằm trong `.dev`. WebView2 dùng bản Windows đã cài; nếu thiếu, setup dùng bootstrapper Microsoft có chữ ký để cài cho tài khoản hiện tại. Không thay PATH hệ thống, registry/chính sách bảo vệ hoặc shortcut của người dùng để chuẩn bị các công cụ cục bộ.

**Fresh-clone verification — 13/11/2026:** đã tạo bản sao chỉ chứa mã nguồn tại `.verification/clone-bootstrap-proof`. Python 3.11.9, Node 22.22.3, Rust 1.99.1, MSVC 14.44.35207 và Windows SDK 10.0.26100.0 được dựng thật từ archive chính thức đã xác minh lại hash; không chép runtime/toolchain đã cài, `node_modules`, model hay target biên dịch từ workspace gốc. Manifest nhỏ trong source ghim 36 artifact. Bootstrap biên dịch, liên kết và chạy được cả C++ lẫn Rust bằng PATH chỉ gồm toolchain cục bộ và Windows System32. Receipt ghi phiên bản manifest, kết quả link và danh sách file để không nhận nhầm một thư mục toolchain còn thiếu thành sẵn sàng.

`setup.cmd -SkipAi` đã cài 71 package từ `package-lock.json` và hoàn tất với PATH ban đầu chỉ có công cụ Windows; `setup.cmd -CheckOnly` trả `ready=true`. `dev.cmd -CheckOnly` xác nhận các đường dẫn Node/npm/Rust/cache/model thuộc bản sao. **25/25 test giao diện**, build frontend, **build Tauri debug offline** và **21/21 test Rust** đạt. Build native dùng Cargo home/target riêng, chỉ chép cache archive và index registry để tránh tải lại; không chép Cargo source đã giải nén hoặc target cũ. Lượt Rust trong sandbox có một lỗi Windows 5 khi hỏi tiến trình sở hữu cổng TCP; chạy lại cùng suite ngoài sandbox đạt đầy đủ. Không mở cửa sổ app thứ hai để tránh ảnh hưởng phiên đang xử lý video.

Kiểm thử bootstrap native đạt **10/10**, gồm hash/cache, đường dẫn và junction thoát thư mục, rollback, receipt sai kiểu JSON, manifest đổi và thiếu thư viện ngoài danh sách file tối thiểu. PowerShell đạt **45 checkpoint**: installer 11, inventory 7, dev profile 9, controller setup 5, WebView2 10 và khóa sửa Python 3. Một nhánh tạo junction trong suite installer bị sandbox từ chối và dùng fixture reparse thay thế; test junction thật của bootstrap native đã chạy riêng và đạt. Hai lỗi review được sửa và kiểm thử lại: receipt JSON `[]` phải báo chưa sẵn sàng để cài lại; sửa Python phải tạo và giữ khóa engine ngay cả khi chưa có file khóa. Review cuối không còn lỗi bắt buộc sửa trong phạm vi này.

Bằng chứng cục bộ, không đưa vào Git: `.verification/clone-proof-bootstrap-runtimes.log`, `clone-bootstrap-native.log`, `clone-proof-setup.log`, `clone-proof-check.json`, `clone-proof-launch-paths.json`, `clone-proof-ui-tests.log`, `clone-proof-frontend-build.log`, `clone-proof-cargo-build.log`, `clone-proof-cargo-test-unsandboxed.log`, `clone-final-summary.json` và `clone-final-tests/`.

Giới hạn: đây là bản sao nguồn trên cùng máy Windows, không phải máy/VM mới. WebView2 157.0.4341.46 có sẵn được dùng lại; nhánh tải/cài WebView2 được kiểm thử bằng fixture, không cài lại runtime hệ thống. Lượt này dùng `-SkipAi` để giữ nguyên venv/model và tác vụ AI đang chạy; controller đầy đủ và việc giữ khóa khi cài AI được kiểm thử bằng fixture. Không coi đây là bằng chứng tải lại toàn bộ model từ đầu hoặc nghiệm thu bộ cài NSIS. Kết quả inference thật của môi trường dev được ghi riêng ở dưới.

Các trường hợp cần kiểm tra thêm: cache tải bị thiếu/hỏng được tải lại; archive có đường dẫn vượt thư mục bị từ chối; setup bị gián đoạn giữ công cụ hợp lệ; lần chạy lại dùng cache hợp lệ; lỗi công cụ truyền mã thoát rõ; WebView2 đã có được dùng lại, installer thiếu chữ ký bị chặn. Không tự vượt qua Windows Application Control. Nếu cổng dev Ollama 11435 đã bị tiến trình khác chiếm, setup báo lỗi thay vì nhận nhầm daemon.

## Lưu dự án khi Windows giữ file

Đã tái hiện đúng `WinError 5` khi thay JSON trong lúc có handle đọc chưa cho phép đổi tên; cùng file thay được sau khi handle đóng. File dự án được báo lỗi không có cờ ReadOnly, và phép kiểm tra quyền rename hiện tại thành công mà không ghi dữ liệu. Chưa xác định tiến trình ngoài nào giữ file tại thời điểm xảy ra lỗi. Bằng chứng: `.verification/project-save-lock-proof.json`.

`write_json` nay dùng file tạm riêng cùng thư mục, đóng file trước khi thay nguyên tử, và retry tối đa khoảng 2,175 giây cho Windows 5/32/33. Manifest cũ không bị ghi đè trực tiếp; nếu thay vẫn thất bại, JSON mới hoàn chỉnh được giữ ở `.pending.json` và lỗi nêu rõ đường dẫn. Lỗi ghi/dung lượng không retry sai loại; cleanup không che lỗi gốc. Các file phục hồi không bị thao tác dọn tệp tạm xóa mất. Sáu test persistence đã thất bại trước sửa và đạt sau sửa; toàn bộ Python chạy bằng `.dev` đạt **90/92 bài, 2 bài live bỏ qua**. Log: `.verification/project-save-python-tests.log`. Không chạy lại video dài hoặc dừng tác vụ người dùng để test; thay đổi áp dụng cho tiến trình Python mới.

## Xóa dự án từ danh sách

Mỗi dòng trong **Dự án đã lưu** có nút **Xóa**, mở xác nhận theo đúng dự án của dòng đó. Xác nhận đưa thư mục vào Thùng rác qua backend hiện có; video nguồn tham chiếu ngoài thư mục được giữ nguyên. Năm test handler trong `tests/project-actions.test.mjs` chạy App thật với native bridge giả lập: hủy không gửi lệnh, xóa đúng ID đã xác nhận, giữ editor/draft/media của dự án khác, dọn trạng thái dự án đang mở sau thành công, lỗi backend giữ nguyên danh sách và chặn thao tác khi đang bận. Chạy cùng `npm run test:ui`; không xóa dự án thật trong bộ test.

## Lịch sử xác minh môi trường dev trong project — 12/11/2026

Chạy từ PowerShell tại thư mục mã nguồn:

```powershell
.\dev.cmd
```

Tauri tự chạy Vite và mở cửa sổ native. Không cần chạy giao diện riêng. Dùng `.\dev.cmd -CheckOnly` để xem Node/npm, Rust và các đường dẫn cache/model được chọn. Node/npm nằm trong `.dev/tools/node`; Rust/MSVC/SDK nằm trong `.verification/toolchain`. Debug backend luôn ghim dữ liệu vào `<repo>/.dev`, kể cả khi chạy Tauri trực tiếp. Những bằng chứng trong mục này thuộc môi trường đã được chuẩn bị tại workspace, không thay cho kiểm tra bản clone mới phía trên.

Python portable, venv, FFmpeg/FFprobe, Ollama portable, model, cache, nhật ký, dự án/output và WebView profile đều nằm trong `.dev`. Ollama dev dùng dịch vụ do app sở hữu tại `127.0.0.1:11435`; không dùng daemon hệ thống ở cổng 11434. Worker không tìm công cụ qua PATH, registry hoặc AppData. Video nguồn có thể ở ngoài checkout; dữ liệu dự án do app ghi phải ở trong `.dev`. Windows, PowerShell, WebView2 runtime và driver vẫn là điều kiện của máy.

Đã sao chép và xác minh SHA-256 của **24.897 tệp, khoảng 6,67 GiB** sang `.dev`, giữ nguyên bản cũ. Báo cáo: `.verification/dev-migration-audit.json`. Venv được tạo lại đường dẫn interpreter nền và launcher; Python/pip cục bộ chạy được, `pip check` không có yêu cầu hỏng. FFmpeg và Ollama tại `.dev/tools` đã chạy thật; kiểm tra độc lập đã khởi động và dừng daemon của chính project.

**Trạng thái kiểm tra dev hiện tại:** Setup hoàn tất với Whisper `small`, VieNeu-TTS ONNX và Qwen `qwen2.5:3b`. Kiểm tra độc lập trả `ready=true`, **18 đã cài, 0 còn thiếu**; cửa sổ Tauri khởi động bằng `scripts/dev.ps1` cũng hiển thị hệ thống sẵn sàng, 100%, và các đường dẫn trong `.dev`. Hai clip mẫu đã chạy hết pipeline và xuất video trong `.dev/projects`: Anh **86,235 giây**, Trung **19,938 giây**. Lượt đầu gồm khởi động model, nên các số này không phải benchmark so sánh model. Cả hai giữ nguyên SHA-256 nguồn và payload packet hình; từng đoạn có bản dịch và WAV. Bằng chứng: `.verification/dev-live-summary.json`, `dev-live-en.jsonl`, `dev-live-zh.jsonl`; báo cáo môi trường: `.verification/dev-final-inventory.json`.

Các kiểm thử cuối đã đạt: Rust **21 bài** và build native debug; Python **86 bài, 84 đạt và 2 live mặc định bỏ qua**; frontend **20 bài** và build bằng Node/npm cục bộ; PowerShell inventory **7 nhóm** và dev profile **9 nhóm**, cùng các fixture cài đặt/lease/offline orchestration. Hai clip inference được chạy riêng bằng harness quản lý daemon dev, như bằng chứng phía trên. Log Python: `.verification/dev-python-tests-after-whisper-integrity.log`.

Lượt thực tế đã phát hiện và sửa hai lỗi: audio nguồn ngắn hơn phần hình cần được bù khoảng lặng khi tách, trong khi WAV thay thế nhập thủ công vẫn phải khớp thời lượng; file Whisper tải dở vẫn tồn tại nên bị kiểm tra theo sự tồn tại bỏ sót. File `model.bin` 401.604.608 byte được giữ dự phòng và thay bằng bản chính thức 483.546.902 byte, SHA-256 đã xác minh; xem `.verification/dev-whisper-repair.json`. Model tải qua Hugging Face nay phải có metadata hoàn tất và khớp SHA-256; Setup tải vào thư mục tạm, xác minh rồi mới thay bản cũ, giữ backup. Mười regression integrity/setup và các test FFmpeg thật đã đạt. Rà soát độc lập không còn finding.

Các lỗi đăng ký Python MSI của lượt reset trước đã được khôi phục và gỡ bằng trình cài chính thức, kết quả **0 bản ghi MSI còn lại**; xem `.verification/python-msi-recovery-result.json`. Setup hiện dùng gói NuGet CPython 3.11.9 portable nên không lặp lại bước Windows Installer. Bộ cài phát hành và chạy trên máy khác được để lại sau giai đoạn test dev.

## Lịch sử nâng cấp dự án theo thư mục — 11/11/2026

Bản nâng cấp bổ sung manifest/index theo dự án, thư mục 01-source đến 07-output, trạng thái từng bước, auto/manual, tạm dừng an toàn, checkpoint từng nhóm dịch, chỉnh lời gốc/mốc thời gian/bản dịch, nhập WAV/SRT/JSON, WAV riêng trong dự án, lịch sử xuất, đăng ký thư mục đã chuyển chỗ, liên kết lại nguồn bằng SHA-256 và sao chép dữ liệu cũ sang dự án.

Đã kiểm tra bộ Python trên Python hệ thống 3.12, không cài lại môi trường AI của ứng dụng: **63 bài tổng cộng, 55 đạt, 8 bỏ qua**. Hai bài cần inference thật, sáu bài cần FFmpeg/FFprobe trong PATH. FFmpeg WinGet có sẵn được giữ nguyên, nhưng lần gọi trực tiếp trong sandbox bị Access denied; không sao chép công cụ để né hạn chế. Log: `.verification/project-workflow-python-tests.log`.

Rust **14 bài đạt**, `cargo build --offline --features custom-protocol` thành công với toolchain của workspace. Bộ UI/state **20 bài đạt**, `npm run build` đạt. PowerShell có **13 nhóm fixture đạt**, không cài phần mềm thật. Browser QA với bridge giả lập kiểm tra các chế độ, kết quả từng bước, tạm dừng, nhập artifact, giữ draft khi có sự kiện mới, mở lại dự án, relink nguồn và xác nhận xóa. Các kích thước 1440/800/390px không có lỗi JavaScript hoặc tràn ngang. Bằng chứng: `.verification/ui/projects/report.json`; kiểm thử log cài đặt trước đó cũng được chạy lại và đạt. Browser QA chưa xác nhận thao tác Recycle Bin/Explorer thực tế hoặc inference trên bản nâng cấp.

Rà soát độc lập đã phát hiện và sửa: dọn nhầm source/output có `.part.` trong tên; sửa một câu vô tình xác nhận lại bản dịch từ model cũ; công việc cũ bị quên xuất hiện lại; công việc cũ bị gián đoạn không chuyển được thành dự án; xóa dự án cha có thể bao gồm dự án con. Các trường hợp có regression fixture. Khi Ollama/model không sẵn sàng, cached translation dùng receipt cũ chỉ nếu provider/model/prompt vẫn trùng và digest hiện tại chưa biết; digest mới đã biết vẫn làm kết quả tự động cần cập nhật.

Lượt reset để test Setup từ đầu từng để lại năm bản ghi MSI sau khi runtime Python bị xóa. Trạng thái này đã được xử lý trong lượt khôi phục và chuyển sang portable ghi ở đầu tài liệu; không còn là blocker hiện tại. Chất lượng/tốc độ thực tế của Qwen3B so với 7B, runtime GPU và bộ cài NSIS vẫn cần nghiệm thu riêng.

Checklist test dev: chạy Tauri, chọn model trong Cài đặt, Setup; dùng video mẫu ngắn, chạy auto rồi thử chế độ từng bước; dừng sau nhận dạng/dịch để sửa; tạm dừng và tiếp tục để kiểm tra số đoạn đã lưu; mở folder và xem các bản xuất; thử gỡ/xóa trên dự án mẫu. Với job cũ, dùng Chuyển thành dự án và kiểm tra dữ liệu cũ còn nguyên.

## Bộ kiểm thử tự động

```powershell
$devRoot = Join-Path (Get-Location) '.dev'
$node = Join-Path $devRoot 'tools\node\node.exe'
$npmCli = Join-Path $devRoot 'tools\node\node_modules\npm\bin\npm-cli.js'
$runtime = Join-Path $devRoot 'venv\Scripts\python.exe'
$env:PATH = "$devRoot\tools\node;$devRoot\tools\ffmpeg\bin;$env:PATH"
& $node $npmCli run build
& $node $npmCli run test:ui
Push-Location engine
try { & $runtime -B -m unittest discover -s tests -v } finally { Pop-Location }
. .\scripts\toolchain\env.ps1
cargo test --manifest-path src-tauri/Cargo.toml
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/dependency-inventory.test.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/install-deps.test.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/dev-profile.test.ps1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/tests/webview2.test.ps1
$bootstrapPython = Join-Path $devRoot 'runtime\python311-nuget\python.exe'
& $bootstrapPython -B -m unittest discover -s scripts/tests -p test_toolchain.py -v
```

Bộ Python kiểm tra ánh xạ ID khi dịch, retry JSON, lỗi Ollama/model, fallback CUDA và lỗi hết bộ nhớ, timeline có khoảng lặng, đoạn đọc quá dài, đoạn chồng mốc, hủy và khôi phục checkpoint. Các regression mới kiểm tra đường dẫn dev, cấu hình cũ trỏ ra ngoài project, chặn HTTP khi chưa sở hữu daemon và chặn đọc/ghi dự án ngoài `.dev`. Bài kiểm tra media tạo clip bằng FFmpeg, đọc metadata, ghép MP4 và MKV, so sánh packet hash và kiểm tra tệp nguồn. PATH trong lệnh trên ưu tiên FFmpeg/FFprobe của project. Hai bài live inference mặc định được bỏ qua.

## Hai clip thật với model local

Chuẩn bị một video tiếng Trung phổ thông và một video tiếng Anh, mỗi clip khoảng 15–60 giây, có nhiều câu thoại và một khoảng lặng rõ. Chọn MP4 H.264/AAC cho phép so sánh packet hash giữa hai file MP4. Chạy app bằng `scripts/dev.ps1`, hoàn tất **Thiết lập tự động**, chọn Whisper `small` và Qwen `qwen2.5:3b`, rồi xử lý từng clip trong Tauri. Native backend khởi động và xác nhận quyền sở hữu daemon dev; không mở Ollama hệ thống bằng tay.

Xác nhận dự án và bản xuất nằm trong `.dev/projects`, từng đoạn có transcript/bản dịch/WAV, SHA-256 video nguồn giữ nguyên và đối chiếu packet hình đạt. Nghe bản xuất để kiểm tra nội dung tiếng Việt, thuật ngữ, khoảng lặng, âm lượng và mốc lời thoại. Thử chạy tự động, dừng sau bước, sửa một câu và xuất lại để xác nhận WAV không đổi được dùng lại.

Hai bài trong `engine/tests/test_live.py` là harness CLI đã dùng cho các lượt lịch sử bên dưới; chưa truyền xác nhận sở hữu daemon cho hồ sơ dev. Lượt dev hiện tại dùng `.verification/dev-live-smoke.ps1` và `.verification/dev-live-smoke.py`: tự sở hữu daemon 11435, dùng đúng Python/model của `.dev`, ghi JSON Lines và so sánh nguồn/payload hình. Đóng app trước khi chạy lại harness này. Các tệp `.verification` là bằng chứng tại workspace, không được đưa vào Git. Chất lượng ngữ nghĩa vẫn cần người nghe đối chiếu.

## Nghiệm thu giao diện và bộ cài

| Tình huống | Cách kiểm tra | Kết quả mong đợi |
| --- | --- | --- |
| Chọn file và kéo thả | Mở MP4 qua hộp thoại, rồi kéo một MKV hoặc MOV vào cửa sổ | Preview hoặc tùy chọn proxy, metadata đúng, chỉ nhận một video |
| Tiếng Trung và tiếng Anh | Chạy một clip `zh`, một clip `en`, sau đó thử tự nhận diện | Transcript chia đoạn đúng thứ tự, bản tiếng Việt phát được, video không mất hình |
| Clip không có audio | Tạo bằng `ffmpeg -i input.mp4 -an -c:v copy silent.mp4` | Báo không có audio và vô hiệu hóa nút bắt đầu |
| File lỗi hoặc định dạng khác | Chọn MP4 hỏng và kéo file `.wmv` | Báo lỗi cụ thể, không tạo bản xuất |
| Câu dịch dài và nhiều đoạn | Kéo dài một câu trong editor, xuất lại, sau đó rút ngắn và xuất lần nữa | Hiện cảnh báo khi vượt mốc, đoạn không đổi dùng cache, các khoảng lặng được giữ |
| Thiếu Ollama hoặc Qwen | Dùng fixture môi trường thiếu công cụ; chọn một model chưa tải trong app rồi kiểm tra lại | Thành phần thiếu được báo đúng; dev không dùng công cụ hoặc daemon hệ thống thay thế |
| Không có CUDA | Chạy kiểm tra ở AUTO và GPU trên máy không có CUDA | AUTO dùng CPU cho các provider hỗ trợ. GPU báo thành phần không tương thích |
| Python dừng đột ngột | Trong khi xử lý clip thử, dừng tiến trình engine từ Task Manager | Giao diện báo lỗi và mở lại được checkpoint. Tiếp tục tác vụ đã lưu |
| Hủy | Hủy trong lúc dịch hoặc TTS, kiểm tra Task Manager rồi tiếp tục | UI trở về trạng thái ổn định, cây tiến trình engine dừng, kết quả đã lưu còn dùng được |
| Máy Windows khác | Cài `AI-Video-Dubbing-Setup.exe` trên máy không có toolchain, chạy setup deps và xử lý một clip | Cửa sổ mở vào Kiểm tra hệ thống. Cấu hình model xong thì xuất được video |

Phần bộ cài được nghiệm thu ở giai đoạn sau bằng tài khoản thường. Xác nhận thư mục cài chứa `engine/dubbing`, `engine/requirements.txt`, các script `setup-deps.ps1`, `check-deps.ps1`, `dependency-inventory.ps1`, `install-deps.ps1`, `dev-profile.ps1` và README. Xác nhận file xuất có đúng thời lượng hình, độ phân giải, FPS và codec. Khi chuyển container, so sánh packet hash có thể báo chênh do định dạng đóng gói bitstream.

## Nghiệm thu thiết lập tự động và kết quả lịch sử

Trong môi trường dev, mở ứng dụng và bấm **Thiết lập tự động**. Không cài thủ công Python hoặc nhập đường dẫn trước. Xác nhận phần kiểm tra vẫn liệt kê đủ các thành phần, tiến độ và nhật ký hiển thị trong lúc tải, các phần hợp lệ trong `.dev` được dùng lại. Khi hoàn tất, ứng dụng tự lưu đường dẫn và cho chuyển về bàn dựng. Đóng/mở ứng dụng rồi xác nhận Ollama của project được khởi động lại. Thử dừng khi tải và bấm **Tiếp tục thiết lập**; thử mất mạng và thiếu dung lượng để xem thông báo/thử lại. Không thay đổi chính sách bảo mật Windows tự động. Kiểm tra trên tài khoản Windows mới được để lại cho giai đoạn bộ cài.

Các bài PowerShell dùng fixture offline để kiểm tra lựa chọn phiên bản, danh sách đầy đủ khi chưa có Python 3.11, merge báo cáo AI, truyền tham số an toàn, hủy, kiểm tra/tải lại cache lỗi và khôi phục venv riêng. Bài orchestration chạy thân script thật với các thao tác tải/cài được thay bằng fixture, không cài phần mềm lên hệ điều hành. Ba bài Python kiểm tra dùng lại model và giữ nguyên weights do người dùng cung cấp.

Các kết quả từ đây đến cuối tài liệu thuộc hồ sơ AppData trước khi chuyển sang `.dev`.

Ngày 11/11/2026: frontend build và 8 bài workflow đạt, PowerShell có 12 nhóm kiểm thử đạt, Rust có 6 bài đạt. Bộ Python trên CPython 3.11.9 chạy 27 bài: 25 đạt, 2 bài live được bỏ qua trong lượt này. `cargo check` và `cargo build --features custom-protocol` thành công. Đã mở bản native debug và kiểm tra trực tiếp qua Windows UI Automation: 18 hàng dependency, Python 3.12/3.14 đã có, FFmpeg/FFprobe được nhận diện, RAM 15,7 GB, RTX 3050 Laptop 4096 MB và Intel UHD. Nút **Kiểm tra lại** chạy IPC thật và giữ nguyên danh sách trong lúc kiểm tra. Kiểm tra giao diện trạng thái cài/thử lại/hủy/thành công bằng bridge giả lập đã qua ở 1280×860 và 800×650.

Lượt thiết lập thực tế tiếp theo đã được chạy trực tiếp từ nút trong cửa sổ Tauri trên máy này. Python 3.11.9, Ollama, venv và các package AI được cài; Whisper `small`, VieNeu-TTS và Qwen `qwen2.5:7b` được tải thật. FFmpeg/FFprobe đã có được dùng lại. Báo cáo cuối: **18 đã cài, 0 còn thiếu**, 25 preset giọng và `ready=true`.

Lượt thực tế phát hiện hai lỗi mà fixture trước đó chưa bao phủ: Windows PowerShell 5.1 làm mất dấu ngoặc kép trong Python `-c`, và .NET Process không kế thừa `Push-Location` nếu chưa đặt `WorkingDirectory`. Hai lỗi đã được sửa bằng truyền tham số qua ProcessStartInfo với quoting đầy đủ và đặt thư mục làm việc rõ ràng. Kiểm thử regression dùng Python 3.11 thật đã thất bại trước sửa và đạt sau sửa. stdout/stderr, mã thoát và lệnh chạy được lưu vào `logs/setup-latest.log`; lỗi gốc tự mở trong giao diện, có đường dẫn và nút sao chép. Nhật ký cũ không được phép ghi đè kết quả readiness mới.

Hai bài live Anh/Trung đã chạy lại trên venv vừa cài, Whisper `small`, Qwen 7B và VieNeu-TTS ONNX/CPU, hoàn tất trong **124,049 giây**. Cả hai xuất được video, giữ nguyên SHA-256 tệp nguồn và payload packet hình. Bằng chứng nằm trong `.verification/installed-e2e-20261111-204715/live-test.log`. Lượt gọi CLI đầu trong sandbox bị chặn đọc FFmpeg ở WinGet; lượt kiểm thử được cấp quyền thực thi ngoài sandbox đã đạt. NSIS và chạy trên máy Windows khác vẫn chưa được nghiệm thu; thử cài mới toàn bộ FFmpeg trên tài khoản sạch còn là một trường hợp bổ sung.

Sau các bản sửa thực tế: **12 test workflow, 7 test Rust và 14 nhóm test PowerShell** đạt. Kiểm thử UI log gồm khôi phục lỗi sau restart, tự mở chi tiết, đọc log bền vững, sao chép và xử lý clipboard bị chặn đã đạt ở hai kích thước cửa sổ, không lỗi JavaScript hoặc tràn ngang. Bằng chứng: `.verification/ui/setup-logs/report.json`.

## Kết quả pipeline AI và các lượt build trước đó

Frontend đã qua `npm run build` và 5 bài kiểm thử workflow. Năm màn hình ở trạng thái chờ đã được kiểm tra bằng Edge headless ở kích thước 1280×860 và 800×650. Lỗi cắt nội dung vùng chọn video ở cửa sổ hẹp đã được sửa và kiểm tra lại. Bộ Python chạy 22 bài kiểm thử unit/media thành công với FFmpeg và FFprobe thật. Hai bài live được bật và chạy riêng trên CPython 3.11.9, hoàn tất trong 23,224 giây.

`check-deps.ps1` đã chạy bằng Windows PowerShell 5.1 với Python 3.11.9 và FFmpeg/FFprobe thật. Script trả JSON UTF-8 hợp lệ, nhận diện package, model và 25 preset giọng. Mã thoát `1` và `ready=false` khớp môi trường thử: Ollama đã dừng và Python embedded không phải venv của ứng dụng.

Lượt live dùng cache trống, Whisper `tiny`, Qwen `qwen2.5:0.5b` trên Ollama local và VieNeu-TTS v3 Turbo ONNX/CPU với giọng Hải Đăng. Cả clip tiếng Anh và tiếng Trung tạo được bản xuất. SHA-256 toàn tệp nguồn giữ nguyên và payload packet video đầu ra khớp nguồn. Transcript và bản dịch của các model nhỏ vẫn có lỗi, nên kết quả này xác nhận pipeline vận hành. Chất lượng ngữ nghĩa của cấu hình mặc định Whisper `small` và Qwen `7b` cần lượt đánh giá riêng.

Đã tải và kiểm tra checksum Rust 1.99.1, chuẩn bị MSVC và Windows SDK cục bộ trong thư mục kiểm thử. Công cụ biên dịch chạy được và chương trình C thử đã biên dịch/liên kết thành công. Tuy nhiên, Windows Application Control chặn chạy chương trình vừa tạo. Lệnh `scripts/build-windows.ps1 -SkipInstall` thực tế đã build frontend thành công rồi dừng ở Cargo:

```text
error: failed to run custom build command for `serde_core v1.0.229`
could not execute process ...\build-script-build (never executed)
An Application Control policy has blocked this file. (os error 4551)
```

Trong lượt build cũ, `cargo check` và `cargo test` cũng dừng với `os error 4551`. Nhật ký cũ nằm trong `.verification/toolchain/native-build.log`, `cargo-check.log` và `cargo-test.log`; thư mục này không được đóng gói. Kết quả native debug mới đã được ghi trong mục Thiết lập tự động phía trên và thay thế giới hạn compile/khởi động cửa sổ của lượt cũ. Agent không thay đổi chính sách Windows. Hộp thoại/kéo thả, bộ cài NSIS và chạy trên máy Windows khác vẫn cần nghiệm thu riêng.

| Milestone | Phần đã xác minh | Phần cần môi trường desktop/build |
| --- | --- | --- |
| 1 | Vue, TypeScript, Tailwind build thành công, giao diện được kiểm tra ở hai kích thước | Hộp thoại và kéo thả trong cửa sổ Tauri |
| 2 | CLI JSON Lines, System Check độc lập Python qua IPC WebView2 thật và FFprobe/FFmpeg | Pipeline video đầy đủ qua IPC |
| 3 | Nhận dạng, dịch bằng model thật trên CPU | Đánh giá ngữ nghĩa bằng model mặc định |
| 4 | VieNeu-TTS thật, timeline và ghép stream copy | Inference CUDA với đủ runtime |
| 5 | Cache, chỉnh sửa, tạo lại giọng, khôi phục và hủy qua bộ test | Nghiệm thu tương tác trên ứng dụng native |
| 6 | Bản native debug, unit test Rust/PowerShell, cấu hình NSIS và tài nguyên được kiểm tra | Setup mới toàn bộ, bộ cài và cài thử trên máy Windows khác |
