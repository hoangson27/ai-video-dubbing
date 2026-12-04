# AI Video Dubbing

## Giao diện làm việc

Thanh điều hướng gồm **Bàn làm việc**, **Video của tôi**, **Thiết lập** và **Cài đặt**. Bàn làm việc đặt năm công đoạn cạnh nhau theo chiều ngang:

| Cột | Thao tác chính |
| --- | --- |
| Video gốc | Chọn/xem video, chọn giọng và tùy chọn, tách âm thanh |
| Lời gốc | Xem kết quả nhận dạng, sửa nội dung và mốc thời gian, nhập SRT/JSON |
| Bản dịch | Tìm đoạn, mở màn rà soát cảnh báo, sửa/lưu hoặc chủ động dịch lại |
| Giọng đọc | Nghe/tạo lại từng đoạn, chọn giọng nam/nữ, nhập WAV và đồng bộ |
| Kết quả | Chỉnh hai mức âm lượng, kiểu phụ đề, xem thử 10 giây và xuất video |

Ở cửa sổ nhỏ, cuộn ngang hoặc bấm tên công đoạn phía trên để đến cột đó; các cột không xếp chồng xuống dưới. Mỗi cột cuộn nội dung riêng, nút chạy bước luôn ở chân cột. Danh sách lời thoại phân trang 30 đoạn, chỉ đoạn đang chọn mở vùng chỉnh sửa. Chọn đoạn ở một cột sẽ chọn cùng đoạn ở hai cột còn lại và chuyển video gốc tới mốc đó, không tự phát. Với bản xem trước tương thích 90 giây, ứng dụng giải thích khi mốc nằm ngoài phạm vi.

Khi đang dịch hoặc tạo giọng, **ba cột Lời gốc, Bản dịch và Giọng đọc cùng chuyển trang và cuộn tới một đoạn vừa xử lý**, để đối chiếu nội dung. **Theo dõi mới nhất** dùng chung và bật mặc định: tắt ở một cột thì cả ba giữ vị trí, bật lại ở bất kỳ cột nào thì cả ba trở về đoạn mới nhất. Cuộn lên trong danh sách, tìm kiếm, đổi trang hoặc chọn đoạn thủ công cũng tạm dừng theo dõi cả nhóm. Tự theo dõi chỉ cuộn dọc bên trong các cột, không đổi đoạn đang chọn, tự tua/phát video hoặc kéo ngang bàn làm việc. Tiến độ bằng chữ vẫn ở thanh dưới cùng.

Bấm **Chạy tự động** để xử lý một mạch, hoặc chọn **Từng bước** và dùng nút ở từng cột. **Dừng sau** cho phép kiểm tra một đầu ra trước khi tiếp tục. **Tạm dừng để chỉnh sửa** chờ lưu nhóm/đoạn hiện tại; đang chạy vẫn xem được đầu ra đã lưu. **Chi tiết xử lý** giữ đủ bảy bước, kết quả, nhập tệp, nhật ký và công cụ quản lý thư mục. Các bản nháp lời gốc, bản dịch, tùy chọn và âm lượng được giữ khi chuyển qua lại giữa các dự án trong cùng phiên.

Các thao tác cần chờ hiện vòng quay và nhãn ngay tại nút hoặc vùng đang làm việc: mở dự án/video, kiểm tra và thiết lập máy, lưu, nhập tệp, nghe thử, tạo bản xem thử và xuất video. **Lưu tất cả bản sửa** lưu các đoạn trong một nhóm, hiển thị số đoạn cần lưu và xác nhận khi nhóm hoàn tất. Loading tự tắt khi xong, gặp lỗi hoặc hủy chọn tệp; các thao tác khác vẫn có thể xem/cuộn theo trạng thái cho phép. Video nguồn cũng báo khi đang tải hoặc chờ phát, giữ các nút điều khiển video sử dụng được.

Bấm **Cần kiểm tra** ở cột **Bản dịch** để mở **Rà soát bản dịch**. Màn hình có danh sách đoạn bên trái, lời gốc và ô sửa bản dịch bên phải, kèm lý do cảnh báo và **Ảnh hưởng đến tạo giọng**. Lọc theo **Cần sửa để tạo giọng**, **Nội dung dịch**, **Lời gốc**, **Thời gian và đồng bộ**, hoặc **Chưa lưu**; có tìm kiếm và phân trang cho video dài. Dùng **Lưu đoạn**, **Xác nhận bản dịch** khi nội dung được giữ nguyên và có thể xác nhận, hoặc **Lưu tất cả bản sửa**. Bản nháp dùng chung với bàn làm việc và được giữ khi đóng/đổi bộ lọc. Khi lưu tất cả, ứng dụng kiểm tra toàn bộ nhóm trước khi sửa; nếu chưa xác nhận lưu thành công, màn hình báo lỗi và giữ các bản nháp để thử lại. Khi video đang xử lý, có thể xem cảnh báo và bấm tạm dừng để chỉnh sửa.

Nhãn **Cần sửa để tạo giọng** chỉ ra lỗi chắc chắn cần xử lý trước khi tạo giọng hoặc xuất mới: lời đọc trống, bản dịch cần cập nhật, còn phần ngoại ngữ chưa có cách đọc, vi phạm thuật ngữ đã xác nhận, hoặc bộ tạo giọng làm mất chữ/số. Ứng dụng kiểm tra toàn bộ phạm vi trước khi chạy giọng. Các nghi vấn về ý nghĩa, số liệu, nhận dạng và nhịp đọc được tách thành **Cần rà soát**; cần nghe và đối chiếu để xác nhận chất lượng. Tiến độ phân biệt **đã có kết quả**, **đủ điều kiện tạo giọng** và **cần xử lý**, nên nhận đủ chuỗi từ model chưa có nghĩa tất cả đã dịch đúng.

**Sửa các đoạn lỗi** gửi lại những đoạn được chọn trong một lượt có chủ đích, giữ các đoạn tốt và bản sửa tay; có thể tạm dừng rồi tiếp tục từ nhóm đã lưu. Mỗi nhóm được yêu cầu chỉ có một lượt gọi model. Phản hồi model được lưu để đối chiếu. Trong tùy chọn dự án, mở **Hồ sơ thuật ngữ và cách đọc** để dùng **Gợi ý hồ sơ từ lời gốc**, xem ID làm bằng chứng, chỉnh và xác nhận cách dịch/cách đọc. Các gợi ý chưa xác nhận không tự trở thành quy tắc bắt buộc. Hồ sơ dùng chung giúp giữ tên, thuật ngữ và cách phát âm nhất quán với nhiều ngôn ngữ nguồn; đầu ra hiện vẫn là tiếng Việt.

Cột Giọng đọc hiển thị **lời đọc** đã chuẩn bị riêng với bản dịch để kiểm tra phát âm, dấu ngắt và chuẩn hóa số. Thay cách đọc làm giọng tự động tương ứng cần cập nhật; bản thu tay và bản xuất trước đó được giữ để nghe/đối chiếu. Bản thu tay cần được xác nhận phù hợp khi nội dung liên quan thay đổi. **Video của tôi** có tìm kiếm, mở lại và xóa dự án có xác nhận đưa vào Thùng rác.


Ứng dụng Windows x64 để dịch và lồng tiếng video sang tiếng Việt bằng model chạy trên máy. Mỗi video có một thư mục dự án chứa lời gốc, bản dịch, audio từng câu, âm thanh tổng, nhật ký và các bản xuất. Chạy tự động hoặc xem/sửa từng bước. FFmpeg trộn âm thanh gốc với lồng tiếng, giữ luồng hình bằng stream copy khi tắt phụ đề, hoặc render H264 khi ghi phụ đề dịch lên hình. Video gốc được giữ nguyên.

## Cài đặt từ repo trên máy Windows mới

Máy cần **Windows 10/11 x64**, Windows PowerShell 5.1 có sẵn trong Windows, Internet và dung lượng trống cho toolchain, thư viện AI và model. Lần đầu tải nhiều GB nên có thể mất thời gian. Chọn một thư mục trên ổ đĩa cục bộ; giữ toàn bộ mã nguồn trong thư mục đó. Không cần cài trước Node.js, Python, Rust hay Visual Studio.

Chạy các lệnh dưới đây từ PowerShell thông thường, bằng quyền tài khoản của bạn. Nếu máy thiếu WebView2, trình cài Microsoft được gọi ở chế độ người dùng; Microsoft Edge Updater có thể quản lý runtime ở cấp máy theo [cơ chế phân phối WebView2](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution).

Clone repo bằng Git, hoặc tải ZIP từ trang repo rồi giải nén:

```powershell
git clone https://github.com/hoangson27/ai-video-dubbing.git
cd ai-video-dubbing
.\setup.cmd
.\dev.cmd
```

Nếu tải ZIP, mở thư mục vừa giải nén bằng VS Code rồi chạy hai lệnh `setup.cmd` và `dev.cmd` ở terminal PowerShell trong thư mục có `package.json`. Đường dẫn thư mục có khoảng trắng vẫn được hỗ trợ. Không cần kích hoạt venv hoặc nhập đường dẫn công cụ bằng tay.

`setup.cmd` chuẩn bị Node/npm, Python portable, Rust/MSVC/Windows SDK cục bộ, cài các package frontend và thư viện AI, rồi tải Whisper `large-v3-turbo`, Hy-MT3 `hy-mt3:1.8b-q8_0` và VieNeu-TTS mặc định. Script kiểm tra phiên bản, hash hoặc chữ ký của các gói tải trước khi dùng; SDK được giải nén tại project, không chạy bộ cài MSI của SDK. Nếu Windows đã có WebView2, setup dùng runtime đó; nếu thiếu, setup tải trình cài Microsoft có chữ ký và cài WebView2 cho tài khoản hiện tại. WebView2 là thành phần Windows dùng chung, được xử lý riêng với các công cụ cục bộ của project.

Khi thiết lập hoàn tất, `dev.cmd` tự chạy Vite và mở cửa sổ Tauri. Mỗi lần dùng sau chỉ cần:

```powershell
.\dev.cmd
```

Có thể dùng `npm run setup` và `npm run desktop` sau khi Node/npm đã có trên PATH; các file `.cmd` là lối vào phù hợp cho máy mới chưa có npm. `npm run dev` chỉ chạy Vite, còn `dev.cmd` chạy đầy đủ ứng dụng desktop.

### Chỉ cài công cụ trước, tải AI sau

Nếu muốn mở giao diện trước khi tải model:

```powershell
.\setup.cmd -SkipAi
.\dev.cmd
```

Vào **Thiết lập → Thiết lập tự động** để cài thư viện AI và mô hình còn thiếu. Cấu hình mới mặc định dùng Hy-MT3 1.8B Q8_0. Trong **Cài đặt → Tùy chọn nâng cao**, danh sách nhận dạng lấy từ faster-whisper đang cài, còn danh sách dịch lấy từ các mô hình sinh văn bản đã tải vào Ollama đang chạy. Sau khi thêm mô hình vào Ollama, bấm **Cập nhật danh sách** để chọn nó. Với Whisper ở chế độ AUTO hoặc GPU, Setup tự tải runtime GPU riêng khi máy có NVIDIA tương thích. Driver NVIDIA vẫn cần có sẵn trên máy, và AUTO dùng CPU khi GPU chưa dùng được.

Nhận dạng dùng `faster-whisper` với model mặc định `large-v3-turbo`. Sau cập nhật, mở lại app để áp dụng mặc định mới; cấu hình cũ đang dùng `small` được chuyển sang Turbo một lần. Các dự án đã lưu có cấu hình riêng: chọn **Bàn dựng → Mô hình và thiết bị của dự án → Mô hình nhận dạng**, chọn Turbo rồi **Lưu tùy chọn** nếu muốn nhận dạng lại. Thao tác này đánh dấu nhận dạng và các bước sau cần cập nhật. Turbo dùng CPU INT8 hoặc CUDA INT8/FP16 khi GPU hỗ trợ; model cũ vẫn có thể chọn để so sánh.

### Âm lượng và phụ đề của dự án

Khi thêm video vào dự án mới, ứng dụng tự bỏ mọi track phụ đề nguồn trước khi tách âm thanh. Với chữ dính trên hình, ứng dụng dò nét tương phản và hình dạng thay đổi giữa các khung hình mẫu. Khi phát hiện dòng chữ ở vị trí lặp lại gần đáy hình, ứng dụng nội suy vùng đó. Cách dò này không đọc nội dung chữ và không cần gói ngôn ngữ. Chữ ít tương phản, đứng yên, xuất hiện ngắn hoặc nằm ngoài vùng dò có thể còn sót. Vùng xử lý có thể còn vệt trên nền chuyển động.

Bàn làm việc, bản xem thử và bản xuất dùng bản đã xử lý trong thư mục dự án. Tệp nguồn giữ nguyên. Để áp dụng cho video thuộc một dự án đã có, dùng **Chi tiết xử lý → Tạo dự án riêng từ video**.

Mở một dự án rồi dùng thẻ **Âm lượng và phụ đề** ở Bàn dựng, Dự án hoặc Lời thoại. Hai thanh **Âm thanh gốc** và **Giọng lồng tiếng** độc lập trong khoảng **0–100%**, mặc định đều 100%; ví dụ đặt gốc 80% và lồng tiếng 90%. Mức 0% tắt track đó. Âm thanh gốc gồm toàn bộ tiếng nói, nhạc và tiếng động của track nguồn đang chọn. Âm thanh được trộn ở 48kHz stereo, có giới hạn đỉnh để giảm vỡ tiếng.

Khi ứng dụng đã xử lý phụ đề nguồn cho dự án mới, tùy chọn **Hiển thị phụ đề tiếng Việt trong video xuất** tự bật để chèn phụ đề mới. Bạn vẫn có thể bật/tắt tùy chọn này và chỉnh font, cỡ chữ, màu, đậm/nghiêng, viền, bóng và vị trí. Mỗi bản xuất có thêm file `.srt` và `.ass` cùng tên. Tệp `.ass` giữ kiểu chữ đã chọn. Ghi phụ đề lên hình cần render nên xuất chậm hơn trường hợp chỉ trộn âm thanh.

Bấm **Lưu âm lượng và phụ đề** để lưu theo dự án. Sau khi có kết quả bước **Đồng bộ**, chọn giây bắt đầu và bấm **Xem thử 10 giây** để nghe/xem bản phối, kể cả thay đổi chưa lưu. Xem thử dùng cùng bộ trộn và trình ghi phụ đề với bản xuất, có thể hủy. Lưu thay đổi trước khi xuất hoặc chạy tự động. Đổi âm lượng/kiểu phụ đề chỉ cập nhật phần xuất, tái sử dụng âm thanh đã đồng bộ; không nhận dạng, dịch hay tạo giọng lại. Tính năng dùng FFmpeg đã có, không cần tải thêm model.

### Kiểm tra hoặc chạy lại thiết lập

```powershell
.\setup.cmd -CheckOnly
```

Lệnh này chỉ kiểm tra công cụ build, Node/Python, package frontend và WebView2; không tải/cài thêm thành phần hoặc khởi động Ollama. Kiểm tra AI/model đầy đủ ở **Thiết lập → Kiểm tra lại** trong ứng dụng. Khi mất mạng hoặc tải dở, đóng ứng dụng, chờ tác vụ đang xử lý hoàn tất rồi chạy lại `setup.cmd`; các gói hợp lệ đã có được dùng lại. Nếu chỉ cần chuẩn bị công cụ frontend/native, chạy lại với `-SkipAi`.

Nếu Windows Application Control hoặc chính sách của tổ chức chặn chương trình vừa tải/biên dịch, giữ thông báo lỗi để kiểm tra với người quản trị máy; script không đổi hoặc vượt qua chính sách bảo vệ. Nếu setup báo cổng Ollama dev 11435 đang bận, đóng phiên ứng dụng/thiết lập khác trước khi chạy lại.

**Fresh-clone verification:** đã dựng Python/Node/Rust/MSVC/SDK từ các archive chính thức đã xác minh trong bản sao chỉ chứa mã nguồn, không chép runtime/toolchain hay `node_modules` đã cài. `setup.cmd -SkipAi`, kiểm tra đường dẫn, 25 test giao diện, build frontend và build Tauri debug đều đạt khi PATH ban đầu chỉ có công cụ Windows. Lượt này dùng WebView2 có sẵn và kiểm thử luồng setup AI bằng fixture; chưa tải lại toàn bộ model hay nghiệm thu trên máy/VM Windows mới. Xem [kết quả kiểm thử](docs/testing.md). Bộ cài phát hành được xử lý sau.

## Test trên VS Code

Mở thư mục repo trong VS Code, hoàn tất `setup.cmd`, rồi chạy `dev.cmd` trong terminal. Hot reload cập nhật giao diện Vue/TypeScript/CSS khi lưu file; Tauri tự biên dịch lại khi mã Rust thay đổi. Python nạp mã mới ở lượt xử lý tiếp theo. Dùng `.\dev.cmd -CheckOnly` để xem các đường dẫn launcher đang dùng.

Bản debug luôn dùng `.dev` trong thư mục mã nguồn, kể cả khi gọi Tauri trực tiếp. Các đường dẫn công cụ và dữ liệu app quản lý trong dev được giới hạn trong project.

### Dữ liệu và dependency trong dev

Thư mục dữ liệu ứng dụng là `<repo>/.dev`:

| Đường dẫn trong `.dev` | Nội dung |
| --- | --- |
| `runtime/python311-nuget`, `venv` | Python 3.11.9 portable và thư viện AI |
| `runtime/whisper-cuda` | DLL CUDA/cuBLAS/cuDNN riêng cho Whisper, giấy phép và receipt kiểm tra |
| `tools/node`, `tools/ffmpeg/bin`, `tools/ollama` | Node/npm, FFmpeg/FFprobe và Ollama portable |
| `models/whisper`, `models/vieneu`, `models/ollama` | Model nhận dạng, giọng đọc và dịch |
| `projects`, `output`, `jobs` | Dự án video, kết quả và checkpoint cũ |
| `downloads`, `cache`, `temp`, `logs` | Gói tải, cache, tệp tạm và nhật ký |
| `profile`, `webview` | Hồ sơ của tiến trình phụ và dữ liệu WebView của app |

Ollama dev chỉ dùng dịch vụ do app quản lý tại `127.0.0.1:11435` và model trong `.dev/models/ollama`. Không dùng lại daemon ở cổng 11434 hoặc công cụ Python/FFmpeg/Ollama từ PATH/AppData. Có thể chọn video nguồn ngoài project; các tệp app tạo được lưu trong `.dev`. Muốn đăng ký một thư mục dự án có sẵn khi dev, sao chép thư mục đó vào `.dev/projects` trước.

**Lịch sử kiểm thử tại workspace phát triển:** môi trường `.dev` đã đạt **18 đã cài, 0 còn thiếu**; hai clip mẫu Anh/Trung đã lồng tiếng và xuất video thành công, giữ nguyên nguồn và payload hình. Kiểm tra Whisper phát hiện được model tải thiếu/hỏng và Setup có thể tải lại an toàn. Đây là kết quả trên môi trường đã chuẩn bị; nghiệm thu bootstrap từ bản clone mới được ghi riêng ở đầu README. Xem [kết quả kiểm thử và bằng chứng](docs/testing.md).

Rust/MSVC/Windows SDK và cache Cargo được tạo trong `<repo>/.verification/toolchain`; sản phẩm biên dịch nằm trong `<repo>/.verification/target`. Source bootstrap và metadata phiên bản/hash nằm trong `scripts/toolchain/`, nên người clone repo có thể dựng lại toolchain. `.dev`, `.verification`, `node_modules` và các file build không được đưa vào Git. Bộ cài phát hành được để lại cho giai đoạn sau.

## Thiết lập trong ứng dụng

1. Mở ứng dụng bằng `dev.cmd` sau khi hoàn tất `setup.cmd`. Bộ cài NSIS chưa được nghiệm thu.
2. Nếu đã chạy setup đầy đủ với model mặc định, kiểm tra môi trường sẽ báo các thành phần sẵn sàng. Nếu dùng `-SkipAi` hoặc đổi model, vào **Thiết lập** và bấm **Thiết lập tự động**. Ứng dụng kiểm tra các thành phần trong `.dev`, chuẩn bị Python 3.11 portable nếu cần, FFmpeg/FFprobe, Ollama portable, thư viện AI và các model đang chọn.
3. Chờ quá trình thiết lập hoàn tất. Màn hình hiển thị tiến độ và nhật ký. Nếu mất mạng hoặc dừng giữa chừng, bấm **Tiếp tục thiết lập**; các thành phần hợp lệ đã có được dùng lại. Không cần nhập lệnh hoặc tự điền đường dẫn.
4. Khi hiện **Các thành phần bắt buộc đã sẵn sàng**, bấm **Về bàn dựng**, chọn video và bắt đầu xử lý.

Lần thiết lập đầu cần Internet và vài GB dung lượng trống. Python dùng gói NuGet portable, không chạy Windows Installer; thư viện nằm trong venv riêng. FFmpeg và Ollama dev được giải nén vào `.dev/tools`. Các gói portable được kiểm tra SHA-256 và chữ ký của executable tương ứng trước khi dùng. Dịch vụ Ollama giới hạn ở loopback và tắt cloud.

Phần **Phần mềm và mô hình** trong Thiết lập liệt kê phần đã có, còn thiếu và chưa thể kiểm tra, kể cả khi Python Engine chưa khởi động được. CPU/RAM/GPU được đọc độc lập với Python. Các ô đường dẫn trong **Cài đặt** dành cho người muốn cấu hình riêng; thiết lập thông thường tự lưu các đường dẫn cần dùng.

Nếu thiết lập thất bại, **Chi tiết thiết lập** tự mở và giữ lỗi gốc. Nhật ký dev đầy đủ nằm ở `.dev/logs/setup-latest.log`; giao diện hiện đường dẫn và nút sao chép. Đóng/mở ứng dụng vẫn đọc lại được log gần nhất.

### Thiết lập thủ công dành cho người phát triển

Các script dưới đây mặc định dùng `.dev` của checkout. Dùng nút thiết lập trong ứng dụng để cài cả runtime còn thiếu; `setup-deps.ps1` dành cho môi trường đã có Python portable trong `.dev`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-deps.ps1 -DownloadModels
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-deps.ps1
```

`setup-deps.ps1` tạo venv riêng, cài thư viện vào venv và tải model khi có `-DownloadModels`. Các đường dẫn công cụ trong dev luôn được ghim vào `.dev`; không tìm Python qua `py` hoặc FFmpeg/Ollama qua PATH. Đóng app trước khi chạy kiểm tra/thiết lập độc lập: script tự khởi động rồi dừng Ollama tại cổng 11435 và báo lỗi nếu cổng đang bị tiến trình khác chiếm. `-ReleaseProfile` dành cho hồ sơ phát hành cũ, không dùng trong lượt test dev này.

Khi chọn model khác, chạy lại setup với `-WhisperModel` hoặc `-OllamaModel` rồi chọn cùng tên trong ứng dụng. Mặc định là Whisper `large-v3-turbo` chạy bằng `faster-whisper` và Hy-MT3 `hy-mt3:1.8b-q8_0`. Setup nhập GGUF Q8_0 chính thức của Tencent bằng `ollama create`, kiểm tra revision/kích thước/SHA-256 và dùng lại trọng số hợp lệ trên máy; tên này không dùng `ollama pull`. Các lựa chọn Qwen hoặc model local khác vẫn được giữ khi người dùng đã chọn rõ ràng. Cấu hình toàn ứng dụng cũ dùng mặc định Qwen 3B được chuyển sang Hy-MT; cấu hình riêng của dự án chỉ đổi khi lưu tùy chọn dự án. [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [GGUF Hy-MT3 chính thức](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF)

Trong **Thiết lập**, chọn **Kiểm tra lại**. **Bắt đầu xử lý** khả dụng khi môi trường sẵn sàng, video có audio và đã chọn một giọng. `check-deps.ps1 -Json` xuất báo cáo JSON và trả mã `1` nếu môi trường chưa sẵn sàng. Node.js, npm, Rust và MSVC dùng để phát triển hoặc build.

### Chế độ phần cứng

| Chế độ | Whisper | Ollama | VieNeu-TTS |
| --- | --- | --- | --- |
| AUTO | CUDA khi đủ runtime, CPU khi CUDA không khả dụng | Ollama tự chọn CPU hoặc GPU | PyTorch/CUDA khi đã cài đủ runtime và weights, hoặc ONNX/CPU |
| CPU | CTranslate2 INT8 | Yêu cầu `num_gpu=0` | ONNX FP32 |
| GPU | CUDA INT8/FP16, yêu cầu NVIDIA tương thích | Kiểm tra model dùng VRAM trong `/api/ps` | Yêu cầu NVIDIA và PyTorch CUDA |

**GPU cho Whisper:** chọn thiết bị nhận dạng **Tự động** hoặc **GPU** trong Cài đặt, lưu rồi bấm **Thiết lập → Thiết lập tự động**. Nếu môi trường đã sẵn sàng nhưng còn thiếu runtime GPU, bấm **Chuẩn bị GPU cho Whisper**. Setup tải khoảng **1,56 GB** archive chính thức của NVIDIA, kiểm tra kích thước/SHA-256 rồi giải nén DLL cần dùng vào `.dev/runtime/whisper-cuda`; archive hợp lệ được giữ trong `.dev/downloads/whisper-cuda` để dùng lại. Phiên bản và hash được ghim trong [manifest runtime](engine/dubbing/gpu_runtime_manifest.json). Ứng dụng tự nạp DLL từ thư mục này, không cài CUDA Toolkit, đổi PATH hệ thống hay cài/thay driver. Máy vẫn phải có GPU NVIDIA và driver phù hợp. Chế độ **Chỉ CPU** không tải/nạp runtime GPU; **Tự động** có thể chuyển sang CPU kèm lý do, còn **GPU** báo lỗi rõ nếu không dùng được.

**GPU cho TTS:** là tùy chọn độc lập, cần PyTorch CUDA và weights tương ứng. Chọn riêng thiết bị TTS là **GPU** rồi chạy Setup để chuẩn bị chúng; chỉ bật GPU cho Whisper không kéo theo bộ PyTorch CUDA. Lệnh `setup-deps.ps1 -Gpu -DownloadModels` dành cho người phát triển muốn yêu cầu GPU cho toàn pipeline. Ollama quản lý GPU qua runtime riêng và có thể hỗ trợ AMD. Lỗi hết VRAM được hiển thị để người dùng đổi model hoặc chọn CPU. [faster-whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu) · [VieNeu-TTS 3.8.3](https://pypi.org/project/vieneu/3.8.3/) · [Ollama Windows](https://docs.ollama.com/windows)

### Phiên bản và model

| Thành phần | Cấu hình mặc định | Nguồn |
| --- | --- | --- |
| Nhận dạng | `faster-whisper==1.2.1`, CTranslate2 `4.8.5`, PyAV `18.1.0`, Whisper `large-v3-turbo` đa ngôn ngữ | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [CTranslate2](https://github.com/OpenNMT/CTranslate2) · [PyAV](https://github.com/PyAV-Org/PyAV/releases/tag/v18.1.0) |
| Dịch | Hy-MT3 1.8B Q8_0, văn bản trực tiếp qua Ollama loopback; Qwen tùy chọn giữ luồng JSON | [GGUF và giấy phép Hy-MT3](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) · [Qwen 7B](https://ollama.com/library/qwen2.5:7b) |
| Kiểm tra ngôn ngữ | `lingua-language-detector==2.1.1`, chọn ngôn ngữ từ danh mục cài sẵn và so với tiếng Việt; Setup tự cài | [Lingua 2.1.1](https://github.com/pemistahl/lingua-py/tree/v2.1.1) |
| Giọng đọc | SDK `vieneu==3.8.3`, VieNeu-TTS v3 Turbo 48 kHz với revision model cố định | [SDK Apache 2.0](https://github.com/pnnbao97/VieNeu-TTS) · [Weights Apache 2.0](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo) |
| Codec TTS | OpenMOSS Nano ONNX cho CPU, OpenMOSS Nano cho CUDA, revision cố định | [ONNX và giấy phép](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX) · [PyTorch và giấy phép](https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano) |

Giọng hiển thị lấy từ preset của VieNeu-TTS. Engine dùng model local và bật chế độ offline của Hugging Face. Các lượt tải package và model chỉ diễn ra khi người dùng bấm nút thiết lập hoặc chạy script thiết lập; build có thể tải dependency phát triển. Ollama nhận bản dịch qua loopback.

## Sử dụng

**Nhiều ngôn ngữ nguồn → lời đọc tiếng Việt (`vi`)**, bao gồm khi mở dự án cũ. Chọn tự động nhận diện hoặc mã nguồn trong danh mục Whisper; trước khi giải mã, engine kiểm tra mã với model thực tế đang dùng. Bộ kiểm tra không giới hạn Anh/Pháp: nhận diện ứng viên Latin từ danh mục Lingua cài sẵn, so với tiếng Việt và xét bằng chứng ngôn ngữ nguồn. Chữ thuộc hệ chữ khác cần bản dịch hoặc cách đọc đã xác nhận. Câu ngắn, tên riêng và bằng chứng mơ hồ được đưa vào rà soát.

Hy-MT dịch trực tiếp một đoạn mỗi yêu cầu, nhận văn bản tiếng Việt rồi engine gắn lại ID và mốc thời gian. Lượt đầu dùng lời gốc cùng văn phong, tên/xưng hô và thuật ngữ liên quan đã xác nhận; không yêu cầu JSON hoặc ép độ dài theo giây. Qwen và các model local khác giữ luồng JSON theo nhóm, tách nhóm khi bằng chứng ASR đổi ngôn ngữ. Kết quả và phản hồi gốc được lưu sau mỗi yêu cầu, không tự gọi lại vì nghi ngờ sai ngôn ngữ. Bản sửa tay được giữ.

Trước TTS, engine chuẩn bị lời đọc và kiểm tra bằng normalizer VieNeu thực tế. Câu chưa dịch rõ ràng, lời đọc rỗng, nội dung bị SDK bỏ mất, bản dịch hết hạn hoặc thuật ngữ đã xác nhận bị vi phạm sẽ chặn tạo giọng/xuất mới và nêu ID cần sửa. Những nghi ngờ chưa đủ bằng chứng vẫn là cảnh báo. Kiểm tra kỹ thuật và ngôn ngữ không chứng minh đúng nghĩa; cần đối chiếu nguồn và nghe lại.

Trong **Bàn làm việc → Bản dịch**, chọn **Cần kiểm tra (N)** để lọc và đọc lý do. Số thứ tự vẫn theo vị trí gốc. Sửa rồi lưu, bấm **Dịch lại** từng đoạn hoặc chọn **Sửa các đoạn lỗi**. Thao tác sửa có checkpoint để tiếp tục, giữ đoạn tốt và bản sửa tay. Hồ sơ nhất quán cho phép đề xuất, sửa và xác nhận thuật ngữ/cách đọc theo bằng chứng nguồn; xem các câu bị ảnh hưởng trước khi lưu. Bản thu tay và bản xuất cũ được giữ; khi lời đọc đổi, cần xác nhận bản thu phù hợp trước khi dùng lại.

### Chọn cách dùng giọng đọc

Trong **Bàn làm việc → Video gốc → Chế độ giọng đọc**, chọn một trong hai cách:

- **Một giọng cho toàn bộ video:** chọn preset và nghe thử; mọi đoạn dùng giọng đó.
- **Hai giọng theo nam/nữ trong video:** chọn một preset nam, một preset nữ và giọng dự phòng. App ước lượng giọng nguồn của từng đoạn audio trước khi tạo tiếng Việt; đoạn quá ngắn, im lặng hoặc không đủ chắc dùng giọng dự phòng. Có thể nghe thử riêng từng preset.

Trong **Bàn làm việc → Giọng đọc**, mỗi đoạn của chế độ hai giọng có nhãn ước lượng và lựa chọn **Tự động / Giọng nam / Giọng nữ / Dùng giọng dự phòng**. Sửa nhãn được lưu ngay; bấm **Tạo lại giọng** để nghe kết quả mới. Đổi một giọng chỉ tạo lại những WAV bị ảnh hưởng, không chạy lại nhận dạng hoặc dịch. Các dự án cũ mặc định dùng một giọng; chọn chế độ mới rồi **Lưu tùy chọn** nếu muốn chuyển.

Model phân loại ONNX khoảng 95 MB được chuẩn bị khi chạy Setup. Nếu chưa có, vào **Thiết lập → Cài mô hình giọng nam/nữ**; thiếu model này vẫn dùng được chế độ một giọng. Nhận dạng và phân loại chạy trên máy, không tải audio lên dịch vụ bên ngoài. Phân loại là ước lượng đặc tính giọng, có thể sai khi âm thanh nhiễu hoặc có nhiều người nói trong cùng đoạn; không tách danh tính từng nhân vật hay sao chép giọng gốc. [Model và giấy phép Apache-2.0](https://huggingface.co/prithivMLmods/Common-Voice-Gender-Detection-ONNX)

### Xử lý và chỉnh sửa dự án

Thanh điều khiển Bàn làm việc có đồng hồ tổng và lượt gần nhất; **Chi tiết xử lý** có đầy đủ mốc thời gian: tổng thời gian đã xử lý, thời gian lượt hiện tại/gần nhất, mốc bắt đầu và kết thúc. Đồng hồ cập nhật mỗi giây khi chạy. Tổng cộng dồn các lượt tự động, từng bước và xuất video; không cộng thời gian tạm dừng, chỉnh sửa, nhập dữ liệu hoặc tạo lại một câu riêng. Mỗi bước vẫn có thời gian riêng trong phần kết quả. Thời gian được lưu cùng dự án; dự án cũ chưa có số liệu sẽ bắt đầu ghi từ lượt chạy tiếp theo. Nếu tiến trình bị tắt đột ngột, app giữ thời gian đã kịp lưu và không tính thời gian máy nghỉ thành thời gian xử lý.

1. Chọn hoặc thả video ở **Bàn làm việc**. App tạo hoặc mở lại thư mục dự án. Mặc định tham chiếu video gốc; bật sao chép nguồn nếu muốn giữ nguyên bộ trong dự án. Chọn track, ngôn ngữ, giọng, tốc độ, thuật ngữ và văn phong rồi lưu thiết lập.
2. Trong **Bàn làm việc → Chi tiết xử lý**, chọn **Tự động** để chạy xuyên suốt hoặc **Từng bước** để chạy/xem kết quả riêng. Có thể dừng sau một bước; nút **Tạm dừng để chỉnh sửa** lưu kết quả trước khi trả quyền chỉnh sửa.
3. Nhận dạng có lời gốc/mốc thời gian để sửa; dịch hiển thị từng nhóm đã lưu; tạo giọng có WAV từng câu; đồng bộ có audio tổng và cảnh báo. Có thể nhập SRT/JSON hoặc WAV thay thế qua hộp thoại. Những bước phụ thuộc được đánh dấu cần cập nhật.
4. Chỉnh một câu dịch rồi tạo lại giọng và xuất lại: những WAV còn hợp lệ được tái sử dụng. Các bản xuất lưu trong `07-output` của dự án với phiên bản riêng. Khi đổi model hoặc ngữ cảnh dịch, bản sửa tay được giữ và các câu tự động liên quan cần cập nhật.
5. Trong **Video của tôi**, bấm **Xóa dự án** cạnh dự án cần bỏ, kiểm tra tên/thư mục rồi xác nhận **Đưa vào Thùng rác**. Thư mục dự án cùng dữ liệu và bản xuất bên trong được đưa vào Thùng rác; video nguồn tham chiếu bên ngoài và tài nguyên dùng chung được giữ nguyên. Có thể hủy bằng **Giữ dự án**. Xóa một dự án khác không làm mất bản sửa của dự án đang mở. Mở thư mục/output, gỡ khỏi danh sách hoặc dọn tệp tạm trong phần **Thư mục và dữ liệu dự án**. Dùng **Mở thư mục dự án** để đăng ký lại thư mục đã di chuyển; chọn lại nguồn chỉ chấp nhận video có SHA-256 khớp.
6. Công việc cũ có nút **Chuyển thành dự án**: sao chép checkpoint/audio/bản xuất vào cấu trúc mới, giữ nguyên dữ liệu cũ. Bật đối chiếu packet hash khi cần kiểm tra luồng hình. [FFmpeg stream copy](https://ffmpeg.org/ffmpeg.html#Streamcopy) · [FFprobe packet hashes](https://ffmpeg.org/ffprobe.html)

Trong tùy chọn dự án, mở **Văn phong, tên và cách đọc** để khai báo tên nhân vật và cách xưng hô dùng chung. Hy-MT dịch lượt đầu độc lập từng đoạn để tránh chuyển ý giữa các ID. Khi chủ động dịch lại một đoạn, engine cung cấp ngữ cảnh hai phía phù hợp và loại bản dịch cũ của chính đoạn đó. Qwen vẫn nhận ngữ cảnh theo nhóm và gợi ý độ dài theo thời gian từng đoạn. Mỗi yêu cầu chỉ gọi model một lần; kết quả khác tiếng Việt hoặc đáng ngờ được giữ nguyên để xem và sửa tay.

Luồng dịch dùng hệ số chống lặp mặc định `1.05`; backend có thể ghi đè qua setting `translation_repeat_penalty` bằng số dương hữu hạn. Nếu Ollama dừng vì model lặp token hoặc phản hồi chưa hoàn tất, ứng dụng giữ nội dung đã nhận, đánh dấu để kiểm tra và tiếp tục đoạn/nhóm sau, không tự gửi lại. Với luồng JSON, chỉ các chuỗi đọc được đầy đủ được giữ; những ID còn thiếu được giữ trống và gắn cảnh báo. Cần sửa các đoạn trống trước khi tạo giọng. Lỗi mất kết nối, hết bộ nhớ và HTTP lỗi khác vẫn được báo riêng. Kết quả đã lưu được dùng lại; sửa tay hoặc dịch lại thành công có thể xóa cảnh báo lỗi tạo nội dung.

**Cách đọc tên và từ riêng** dùng mỗi dòng `tên gốc = cách đọc`, ví dụ `John = Giôn`. Chỉ nội dung đưa vào tạo giọng thay đổi; bản dịch và phụ đề vẫn giữ nguyên. Cột **Giọng đọc** hiển thị **Nội dung đã tạo giọng** của tệp hiện tại. Đổi cách đọc chỉ đánh dấu bước giọng đọc trở đi cần cập nhật, tái sử dụng những câu không bị ảnh hưởng và giữ WAV đã nhập. Đổi tên/xưng hô đánh dấu bản dịch tự động cần cập nhật, giữ bản dịch đã sửa tay.

**Cần kiểm tra** phân biệt chất lượng lời và thời gian audio. Ước lượng độ dài trước tạo giọng chỉ là thông tin; khi có WAV, ứng dụng đo thời lượng thực tế. Dùng khoảng nghỉ hoặc tăng tốc trong giới hạn không làm tăng số cảnh báo. Lỗi lời đọc có thể chặn tạo giọng; audio quá dài vẫn được nghe đủ và tạo lại, nhưng chặn đồng bộ hoàn tất/xuất mới. Mốc nguồn chồng nhau có hướng dẫn kiểm tra nguồn riêng.

Ở **Giọng đọc**, tùy chọn **Tự căn lời đọc, giữ đủ nội dung** nằm trước nút tạo giọng và được bật mặc định cho dự án mới. Dự án cũ giữ lựa chọn đã lưu. Khi chưa có giọng, lựa chọn được lưu để áp dụng ở bước đồng bộ sau TTS; luồng tự động chạy bước này trước khi xuất, còn chế độ từng bước dùng nút **Đồng bộ với video**. Bật khi đã có giọng sẽ chạy căn toàn bộ. Ứng dụng dùng tối đa 0,75 giây khoảng nghỉ và tăng tốc tối đa 1,30×; có thể tạo lời đọc nhóm cho những cue liền nhau đủ điều kiện. Không cắt audio để ép vừa khung. Đoạn còn quá dài làm lượt căn tạm dừng với báo cáo đầy đủ, giữ bản xuất cũ. Dự án cũ cần căn lại theo chính sách mới trước khi xuất mới. Mở/list dự án không chạy model hoặc quét WAV cho kiểm tra thời gian.

Mở **Căn lời đọc → Xem đoạn cần xử lý** để nghe đủ câu/nhóm và so sánh bản dịch, lời đọc hiện tại, ứng viên lời đọc. Có thể sửa trực tiếp hoặc bấm **Gợi ý lời đọc ngắn hơn** bằng `qwen2.5:3b` local đã cài; mỗi thao tác gọi một lần, không tải model ngầm. Chỉ **Áp dụng lời đọc** mới thay đầu vào tạo giọng; bản dịch, phụ đề và mốc nguồn được giữ. Sau duyệt cần tạo lại giọng phần liên quan và căn lại; lời ngắn hơn chưa chắc đã vừa khung. Lời đã duyệt hết hạn sau thay đổi có nút duyệt lại. Bản thu thủ công được giữ lịch sử và cần xác nhận/chọn lại hoặc chủ động chuyển sang TTS. Gợi ý model và các kiểm tra số/tên/phủ định không chứng minh giữ đủ nghĩa; luôn đối chiếu trước khi duyệt.

MVP giữ luồng hình chính, dùng track audio người dùng chọn (hoặc mặc định/track đầu tiên), và thay toàn bộ audio bằng giọng đọc tiếng Việt. Mốc thời gian tính từ đầu luồng hình. Engine dành một khoảng riêng cho từng đoạn/nhóm, chèn khoảng lặng và giới hạn biên độ trước khi ghép. Nhóm giữ toàn bộ lời theo thứ tự nhưng chưa có đồng bộ từng chữ trong nhóm. WAV PCM 48 kHz có giới hạn kích thước xấp xỉ 4 GiB. Câu quá dài vẫn cần rà soát cảnh báo đồng bộ và sửa lại; kiểm tra định dạng tự động không chứng minh bản dịch đúng nghĩa.

## Phát triển và build

Luồng chuẩn là `setup.cmd` rồi `dev.cmd` như phần đầu README. Bootstrap trong `scripts/toolchain/` dựng Rust/MSVC/SDK từ metadata nguồn chính thức có phiên bản/hash cố định vào `.verification/toolchain`. Launcher dùng Node 22.22.3 tại `.dev/tools/node` và nạp môi trường từ `scripts/toolchain/env.ps1`. Native debug ghim hồ sơ `.dev` ở backend.

Tauri tự quản lý frontend khi chạy dev. Chỉ chạy Vite riêng khi sửa phần web và không cần các thao tác native. Để tạo bộ cài Windows x64, chạy lệnh sau trong terminal PowerShell tại thư mục project.

```powershell
.\build.cmd
```

Lệnh dùng bộ công cụ và package đã chuẩn bị bởi `setup.cmd`. Máy build mới có thể dùng `setup.cmd -SkipAi` để chuẩn bị phần này. Khi cần, Tauri tải NSIS và bộ cài WebView2 offline. Kết quả nằm ở `release/AI-Video-Dubbing-Setup.exe`.

Lượt nâng cấp dự án theo thư mục ngày 11/11/2026 đã build được native debug và chạy 14 bài Rust đạt. UI được kiểm tra bằng bridge giả lập; lượt mở cửa sổ Tauri thật với báo cáo hệ thống thuộc lần nghiệm thu trước đó. Các lượt build cũ từng bị Windows Application Control chặn với `os error 4551`; bước build debug hiện đã chạy được. Chưa xác minh bộ cài NSIS trên máy Windows khác. `src-tauri/Cargo.lock` cố định các phiên bản Rust dependency. Xem [kết quả kiểm thử và giới hạn](docs/testing.md).

## Cấu trúc và dữ liệu

| Đường dẫn | Trách nhiệm |
| --- | --- |
| `src/` | Giao diện Vue Composition API, Tailwind, cài đặt, lịch sử, editor |
| `src-tauri/` | Hộp thoại, quyền đọc media theo tệp, quản lý cây tiến trình Windows, IPC và NSIS |
| `engine/dubbing/` | CLI JSON Lines, FFprobe/FFmpeg, provider AI, timeline, kiểm tra hệ thống và checkpoint |
| `engine/tests/` | Unit test, kiểm thử FFmpeg thật và bộ kiểm thử AI chạy theo yêu cầu |
| `scripts/` | Kiểm tra độc lập Python, cài dependency từ nút thiết lập, kiểm thử PowerShell và build Windows |

Tauri chạy Python bằng mảng đối số, gửi một JSON qua stdin và chuyển sự kiện JSON Lines trên stdout thành progress/log. Khi hủy, engine nhận dấu hủy ở checkpoint. Nếu đang kẹt trong native inference, Windows Job Object dừng cả cây tiến trình. Lần mở tiếp theo phân biệt tác vụ bị hủy với tiến trình lỗi và dọn tệp xuất tạm.

Dự án dev mới nằm trong `.dev/projects/<tên-video>-<id-ngắn>`. Manifest `project.json` dùng đường dẫn tương đối cho tệp thuộc dự án; `01-source` đến `07-output` chứa dữ liệu từng bước và `logs` chứa nhật ký. WAV đã dùng được sao chép độc lập vào dự án nên dọn cache không làm mất kết quả. `.dev` giữ chỉ mục dự án, cache/tài nguyên dùng chung và `jobs/<id>` của phiên bản cũ. Bản dịch được ghi sau mỗi nhóm thành công. ASR lưu từng khối 120 giây với 2 giây chồng biên, dùng lại một model trong mỗi lượt và tiếp tục từ khối đã hoàn thành. Các giả thuyết chồng biên khác nhau được giữ kèm cảnh báo để rà soát; ID cuối cùng được chốt trước bước dịch. Checkpoint nằm trong `03-transcript/asr-<key>.checkpoint.json` và gắn với nguồn/model/cấu hình. TTS lưu từng đoạn vào `05-voice/segment-progress.jsonl`, gộp vào manifest mỗi 50 đoạn và khi lưu toàn bộ/dừng/kết thúc. Mở dự án khôi phục các bản ghi còn lại; chỉ đọc danh sách hoặc dự án không sửa tệp. Khi sao chép dự án đang dở, giữ cả thư mục cùng checkpoint/journal. Hồ sơ release cũ ở `%LOCALAPPDATA%\com.aivideodubbing.desktop` không được dùng khi dev.

## Kiểm thử

```powershell
$devRoot = Join-Path (Get-Location) '.dev'
$node = Join-Path $devRoot 'tools\node\node.exe'
$npmCli = Join-Path $devRoot 'tools\node\node_modules\npm\bin\npm-cli.js'
$env:PATH = "$devRoot\tools\node;$devRoot\tools\ffmpeg\bin;$env:PATH"
& $node $npmCli run build
& $node $npmCli run test:ui
$runtime = Join-Path $devRoot 'venv\Scripts\python.exe'
Push-Location engine
try { & $runtime -B -m unittest discover -s tests -v } finally { Pop-Location }
```

Lệnh trên dùng FFmpeg/FFprobe của project cho các test media. Hai bài live AI mặc định được bỏ qua; kiểm tra đầy đủ qua cửa sổ Tauri với clip ngắn. [Hướng dẫn kiểm thử và nghiệm thu](docs/testing.md)
