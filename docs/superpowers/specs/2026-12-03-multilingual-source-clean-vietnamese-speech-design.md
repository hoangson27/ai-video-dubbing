# Text tiếng Việt sạch và nhất quán từ nhiều ngôn ngữ nguồn

Trạng thái: người dùng duyệt và yêu cầu triển khai ngày 03/12/2026.

## Mục tiêu và phạm vi đã chốt

Người dùng muốn text sạch, nhất quán, phù hợp để tạo giọng; xử lý linh hoạt với nhiều ngôn ngữ nguồn. Người dùng đã chọn **nhiều ngôn ngữ nguồn → bản dịch và giọng tiếng Việt**. Giọng đầu ra bằng ngôn ngữ khác nằm ngoài phạm vi này.

Kết quả mong muốn gồm giữ đúng ý, tên gọi, thuật ngữ, số liệu, xưng hô phù hợp ngữ cảnh, cách đọc và nhịp câu. Việc một chuỗi chỉ còn chữ Latin không chứng minh các yêu cầu này đã đạt.

Thiết kế sử dụng Python/Vue/Tauri, Whisper/Ollama/VieNeu và cơ chế lưu dự án hiện có. Không yêu cầu tải model hoặc thêm dịch vụ cloud. Việc đổi model được quyết định bằng phép đo sau khi sửa prompt và kiểm tra chất lượng.

## Bằng chứng hiện tại

Dự án d4147508 có 162 đoạn, 23 bản dịch còn chữ Trung: 8 bản sao nguyên nguồn và 15 bản dịch lẫn chữ Trung. Có 103 WAV, 59 đoạn chưa có WAV. Bản dịch đầu có 29 đoạn chứa chữ Trung và một đoạn trống.

Các phép đối chứng đã dùng cùng digest Qwen2.5:3b với dự án:

- Prompt hiện tại cho nhóm 105–112 trả 8 bản sao tiếng Trung; phản hồi hoàn tất bình thường ở 189/696 token.
- Bỏ riêng previous_translations vẫn trả nguyên 8 câu.
- Cùng 8 câu, bỏ bớt ngữ cảnh chồng nhau thì trả tiếng Việt, nhưng vẫn có sai nghĩa và từ tiếng Anh. Chưa có bằng chứng rằng đơn giản hóa prompt tự nó đủ đảm bảo chất lượng.
- Normalizer TTS biến đoạn 44 từ “Chúng ta sẽ煎个十秒钟.” thành “chúng ta sẽ.”. Câu toàn tiếng Trung thành không có chunk và từng làm dừng ở đoạn 99/104.

Bằng chứng cục bộ: `.verification/translation-d4147508/diagnosis.json` và các request/response trong cùng thư mục. Dự án gốc không đổi trong các phép thử; độ chính xác nghe của ASR chưa được nghiệm thu.

## Các phương án và lựa chọn đề xuất

1. Chỉ rút prompt và tăng kiểm tra ngoại ngữ: thay đổi ít và chi phí thấp, nhưng thiếu một nguồn thuật ngữ/cách đọc dùng chung và không giải quyết đủ mục tiêu nhất quán.
2. Hồ sơ ngữ cảnh chung, prompt gọn, bản lời đọc riêng và kiểm tra trước TTS: **phương án đề xuất**. Tận dụng các trường glossary/character_names/addressing/pronunciations/spoken_text hiện có; giữ dữ liệu gốc và chỉ làm lại phần bị ảnh hưởng.
3. Thay model hoặc dịch lại toàn bộ bằng một prompt lớn: cần tài nguyên và vẫn phải giải quyết tiếp nhận kết quả lỗi, chuẩn hóa TTS và mất lời. Chưa chọn hướng này làm bước đầu.

Lựa chọn số 2 là đề xuất kỹ thuật đã được người dùng duyệt cùng thiết kế.

## Ràng buộc tương thích

- Giữ ID và mốc thời gian của cue; các bản xuất cũ và tệp thu tay được bảo toàn.
- Giữ text nguồn, phản hồi model và lịch sử sửa để đối chiếu. Làm sạch tạo phiên bản có thể xem và truy ngược, không ghi mất dữ liệu gốc.
- Tiếp tục chính sách một yêu cầu dịch cho mỗi nhóm được yêu cầu. Không tự thêm vòng gọi model để sửa đến khi qua kiểm tra. Người dùng có thể chủ động gọi “Sửa các đoạn lỗi”, mỗi nhóm nhận một yêu cầu mới.
- Hồ sơ tự đề xuất là một thao tác phân tích riêng, hiển thị số yêu cầu và lưu checkpoint; không chạy ngầm trong đọc/mở dự án hoặc tự thêm vào mỗi lần tiếp tục.
- Thay chính sách cảnh báo-only hiện tại ở phạm vi lỗi rõ ràng làm mất lời hoặc không tạo được lời tiếng Việt. Các cảnh báo ngữ nghĩa chưa chắc chắn vẫn phân biệt với lỗi kỹ thuật và lỗi chắc chắn.
- Đọc/liệt kê dự án vẫn chỉ đọc. Thay đổi format hoặc quy tắc không tự ghi lại hay tự xử lý dự án người dùng khi mở.
- Bản sửa tay có ưu tiên cao nhất. Sửa cách đọc chỉ ảnh hưởng phần giọng; sửa bản dịch chỉ ảnh hưởng WAV của các đoạn thay đổi và các kết quả phụ thuộc.

## Luồng và dữ liệu

Luồng đề xuất:

`Lời nguồn + ngữ cảnh → hồ sơ nhất quán → dịch tiếng Việt → lời đọc tiếng Việt → kiểm tra TTS → tạo giọng → nghe/đồng bộ`

Ba lớp nội dung có thể đối chiếu trên UI hiện có:

1. Lời nguồn: transcript và lịch sử sửa/ASR warning, kèm ngôn ngữ nhận dạng theo đoạn/khối.
2. Bản dịch: text tiếng Việt giữ nghĩa để hiển thị, sửa và xuất phụ đề.
3. Lời đọc: `spoken_text`, áp dụng cách phát âm, số/đơn vị rõ nghĩa và dấu câu phù hợp. Các biến đổi giữ giá trị, không thêm ý.

Phản hồi model nguyên bản được giữ trong artifact có version hoặc lịch sử tương đương; không cần đưa toàn bộ lịch sử vào payload UI sau mỗi cue. Lời đọc và kết quả kiểm tra được ghi cùng identity của bản dịch, hồ sơ, quy tắc và adapter TTS đã dùng.

## Hồ sơ nhất quán của video

Một hồ sơ versioned dùng chung chứa chủ đề, cách gọi thực thể/thuật ngữ, phong cách tiếng Việt, cách đọc và các quan hệ xưng hô có căn cứ. Mỗi mục tự đề xuất có cue nguồn và trạng thái đề xuất/đã xác nhận. Mục do người dùng khai báo hoặc sửa được ưu tiên.

Trước hết sử dụng các tùy chọn hiện có. Có thao tác chủ động “Đề xuất hồ sơ” dùng nguồn theo các cửa sổ giới hạn, gộp các đề xuất trùng và nêu xung đột. Người dùng có thể duyệt cả nhóm và sửa ngoại lệ. Giới hạn payload, số cửa sổ và cache hồ sơ được chốt bằng mẫu video dài trong bước lập kế hoạch; không đưa toàn bộ video không giới hạn vào một request.

Chỉ mục đã xác nhận tham gia quy tắc bắt buộc. Các mục chưa xác nhận hỗ trợ rà soát và không tự đổi đồng loạt tên hay từ nguồn. Đổi hồ sơ được lưu version; có thể xem các đoạn bị ảnh hưởng trước khi dịch/tạo giọng lại.

Xưng hô áp dụng theo nhân vật/quan hệ có thông tin hoặc hướng dẫn chung của người dùng. Classifier nam/nữ hiện tại không được xem là nhận dạng danh tính người nói. Khi thiếu căn cứ, giữ cách diễn đạt trung tính và đưa mâu thuẫn vào rà soát.

## Dịch và ngữ cảnh đa ngôn ngữ

- Giao thức và cách kiểm tra làm việc với Unicode, ngôn ngữ nguồn đã nhận dạng và mục tiêu tiếng Việt; không dựa vào một danh sách từ tiếng Trung của clip mẫu.
- Prompt gồm yêu cầu dịch ngắn, hồ sơ liên quan và một cách biểu diễn ngữ cảnh lân cận có giới hạn. Tránh lặp cùng câu trong nhiều trường lớn.
- Nguồn hiện tại và ID là dữ liệu có thẩm quyền. Ngữ cảnh phục vụ hiểu câu, không cho phép lấy ý từ cue khác hoặc chuyển ý sang ID khác.
- Các bản dịch có lỗi rõ ràng chưa được dùng làm bản dịch mẫu. Tên riêng hoặc chữ viết tắt hợp lệ không bị coi là câu chưa dịch chỉ vì trùng nguồn.
- Giữ schema mapping ID → chuỗi ở bước dịch để giảm yêu cầu định dạng cho model nhỏ. Không buộc model đồng thời xuất nhiều bản văn và giải trình dài cho từng cue.
- Chia nhóm theo câu, mốc ngắt, giới hạn nội dung/token và khả năng model. Không giả định một kích thước nhóm duy nhất luôn tốt; giữ ID/mốc gốc khi chọn nhóm.
- Lời nguồn vốn là tiếng Việt được giữ nghĩa và chỉ chuẩn hóa cần thiết, không áp dụng quy tắc “trùng nguồn là lỗi”.
- Lựa chọn ngôn ngữ nguồn phản ánh khả năng model ASR đang dùng. Ngôn ngữ không hỗ trợ phải được giải thích; video có nhiều ngôn ngữ có metadata theo đoạn thay vì một nhãn cố định giả tạo.

## Làm sạch lời đọc tiếng Việt

Các phép chuẩn hóa xác định được gồm Unicode/khoảng trắng/dấu câu, chữ số Unicode và quy tắc phát âm đã khai báo. Số, ngày, tiền tệ, đơn vị và viết tắt chỉ đổi sang cách đọc khi có cách hiểu rõ; trường hợp như mã sản phẩm, số điện thoại hay số thập phân mơ hồ cần ngữ cảnh hoặc quy tắc người dùng.

Tên và thương hiệu có thể giữ dạng hiển thị trong bản dịch, đồng thời có cách đọc tiếng Việt riêng. Không xem mọi từ Latin ngoại ngữ là lỗi bắt buộc; phân biệt tên riêng, trích dẫn chủ ý, viết tắt và câu nguồn chưa dịch.

Nhịp đọc/dấu ngắt thống nhất theo phong cách của dự án. Thời lượng cue là gợi ý nhịp; không rút câu bằng cách làm mất số liệu, phủ định, chỉ dẫn hoặc ý chính. Câu quá dài chuyển thành cảnh báo nhịp/cần biên tập. Chế độ một/hai giọng, voice mapping và tốc độ hiện có tiếp tục hoạt động.

## Kiểm tra chất lượng và trạng thái

Kết quả có nhiều trạng thái độc lập: đã nhận kết quả, cần sửa, cần rà soát và đủ điều kiện tạo giọng. UI không gọi tất cả chuỗi đã nhận là “dịch xong”. “Đủ điều kiện” chỉ có nghĩa đạt các kiểm tra đã chạy, không chứng nhận đúng nghĩa 100%.

**Lỗi rõ ràng cần xử lý trước khi tạo giọng mới hoặc xuất mới bằng đường giọng tự động:**

- Nguồn có lời nhưng bản dịch/lời đọc trống hoặc chỉ còn dấu câu.
- Câu nguồn ngoại ngữ còn nguyên hoặc đoạn ngoại ngữ chưa được dịch/định nghĩa cách đọc, với bằng chứng đủ rõ. Ngoại lệ có căn cứ như tên riêng/thuật ngữ được lưu riêng.
- Chuẩn hóa thực tế của adapter TTS làm mất phần lời có nghĩa hoặc trả không có chunk. Adapter trả các vùng bị bỏ/không hỗ trợ; không dùng so sánh thô chuỗi trước/sau để kết luận vì các phép đổi số, cách đọc và phonemization có thể hợp lệ.
- Quy tắc bắt buộc do người dùng xác nhận bị vi phạm và chưa có ngoại lệ/điều chỉnh phù hợp.

**Cần rà soát, không tự kết luận câu sai:** nghi ngờ số liệu/nghĩa/xưng hô, mức tin cậy ASR thấp, thuật ngữ mới, ngôn ngữ trên câu quá ngắn và câu dài hơn nhịp. Những cảnh báo này không tự xóa nội dung hoặc tạo chuỗi thay thế.

Checker ngôn ngữ sử dụng nguồn, ngôn ngữ đích, hồ sơ tên/thuật ngữ và mức độ đủ thông tin của đoạn. Có thể dùng Lingua hiện có khi hỗ trợ; không mở rộng mọi detector/model lên toàn bộ ngôn ngữ chỉ để kiểm tra một câu. Khi không đủ bằng chứng hoặc detector không hỗ trợ, trả cần rà soát thay vì mặc nhiên hợp lệ hoặc kết luận sai.

Số liệu/phủ định/hướng dẫn được trình bày để đối chiếu; việc chuyển đổi đơn vị/cách biểu diễn tương đương hợp lệ được xét theo ngữ cảnh. Không dùng phép so ký tự chữ số giữa hai ngôn ngữ như một chứng minh sai nghĩa.

Lệnh tạo giọng kiểm tra toàn bộ phạm vi yêu cầu trước khi chạy. Nếu còn lỗi bắt buộc, trả danh sách ID/lý do và giữ mọi WAV hiện có. Có thể chọn các đoạn đủ điều kiện để tạo trước, với tiến độ thể hiện rõ còn đoạn chờ sửa; xuất bản cuối cần đủ cue lời đọc hợp lệ hoặc bản thu tay đã xác nhận tương ứng. Bản xuất lịch sử vẫn xem/nghe được.

Phần lõi Python quyết định điều kiện; UI dùng cùng kết quả có mã/lý do thay vì tự mô phỏng chính xác normalizer của SDK bằng JavaScript. Nhập/sửa tay và lưu kết quả lỗi vẫn được phép để không mất công việc, nhưng không làm lỗi chắc chắn biến thành đạt kiểm tra.

## Sửa có chọn lọc và tiếp tục

Thao tác “Sửa các đoạn lỗi” chọn ID, gửi nguồn, hồ sơ liên quan và lỗi đã xác định bằng prompt gọn. Mỗi nhóm được yêu cầu có đúng một lượt model; kết quả mới vẫn được lưu cùng phản hồi gốc và kiểm tra lại. Không dùng kết quả chưa đạt làm mẫu ngữ cảnh. Các đoạn tốt hoặc sửa tay được giữ nguyên.

Điểm lưu tồn tại sau từng nhóm, tiếp tục qua hủy/tạm dừng/lỗi như hiện tại. Cache phụ thuộc nội dung nguồn liên quan, model/prompt, phiên bản hồ sơ, lời đọc và chính sách kiểm tra tương ứng. Thay bộ kiểm tra chỉ làm kết quả kiểm tra cũ cần đánh giá lại, không mặc nhiên gọi lại model hoặc xóa WAV. Thay lời đọc làm WAV tự động tương ứng cần tạo lại; take thủ công và bản xuất cũ vẫn được giữ, với xác nhận phù hợp trước khi dùng cho bản xuất mới.

## Text nguồn và ranh giới ASR

Giữ bằng chứng hai cửa sổ và mốc thời gian. Xử lý trùng ranh giới phải xét vị trí, chuỗi cụm từ và cách tách câu; chỉ gộp trường hợp có căn cứ đủ rõ. Trường hợp không chắc đưa vào rà soát kèm hai phương án để nghe/chọn, không âm thầm bỏ một câu lặp thật hoặc tạo một bản nguồn được đoán.

Quy tắc áp dụng trên Unicode và thời gian; fixture gồm hệ chữ không tách từ bằng khoảng trắng và hệ chữ Latin. Các từ đồng âm có thể được gợi ý theo hồ sơ nhưng chỉ sửa nguồn sau khi có xác nhận/đối chiếu. Sửa nguồn không làm mất liên kết sửa tay ở các cue chưa thay đổi; thay ID/mốc phải có thao tác đối chiếu có chủ đích.

## Giao diện và khả năng kiểm tra

Dùng các cột và màn rà soát hiện có. Hiển thị bản dịch, lời đọc và lý do cần sửa/cần rà soát; có xem trước thay đổi cách đọc, chọn đoạn cần sửa và xem hồ sơ nhất quán. Tiến độ tách “đã có kết quả”, “đủ điều kiện tạo giọng” và “cần xử lý”. Không thêm một ứng dụng hoặc màn hình quản lý độc lập.

Trạng thái/lý do được lưu có version hoặc tính lại từ receipt hợp lệ; đọc dự án cũ không cần Ollama và không ghi migration. Quyết định sửa/giữ một ngoại lệ có revision và phạm vi cụ thể, không phải nút bỏ qua mọi kiểm tra kỹ thuật.

## Nghiệm thu

1. Fixture từ lỗi đã lưu: 8 nguồn bị chép nguyên, 15 câu lẫn chữ Trung và lời TTS bị mất. Không chỉ vá theo ID hay từ của video này.
2. Nguồn đại diện Anh, Pháp, Trung, Nhật/Hàn, một hệ chữ Cyrillic/Arabic và nguồn trộn ngôn ngữ; đích tiếng Việt. Có tên riêng Latin, chữ viết tắt, số Unicode, số/đơn vị, câu ngắn và câu nguồn vốn tiếng Việt. Phân biệt kiểm thử giả lập với lượt model thật và hỗ trợ thực tế của model được chọn.
3. Bảo toàn nghĩa bằng tập câu tham chiếu có kiểm tra thủ công: tên/thuật ngữ, số lượng, phủ định, giấm/muối, nhiệt/lò vi sóng, trái/phải. Kiểm tra ngôn ngữ không thay thế bộ này.
4. Lời đọc được preflight bằng adapter VieNeu thực tế, không mất chữ có nghĩa; input lưu/cache/tạo lại đúng nhau. Có nghe mẫu tiếng Việt và kiểm tra nhịp, giọng, cách đọc.
5. Sửa chọn lọc giữ đoạn tốt, sửa tay, WAV/take thủ công và bản xuất cũ; resume không lặp yêu cầu đã lưu; đổi prompt/hồ sơ/quy tắc có invalidation đúng; mở/list không ghi và không gọi model.
6. Các bộ Python/UI và production build phù hợp đều đạt. Đo số model request, thời gian, bộ nhớ trên mẫu ngắn và video dài; không công bố cải thiện chất lượng/tốc độ chỉ từ fixture hoặc một nhóm câu.

## Quyết định để lại cho bước lập kế hoạch

Người lập kế hoạch chọn cấu trúc nội bộ/profile schema, giới hạn cửa sổ/token, cách mở rộng danh sách ngôn ngữ ASR, thuật toán so khớp ranh giới và chi tiết lưu receipt dựa trên mã hiện có. Các lựa chọn này phải thỏa các ràng buộc bảo toàn dữ liệu, có giới hạn, có thể kiểm tra và không giả nhận biết danh tính người nói hay đúng nghĩa 100%.

Trước khi sửa code cần người dùng duyệt thiết kế; sau đó mới lập kế hoạch triển khai và các kiểm thử hồi quy.
