# Thiết kế thống nhất kiểm tra và tự căn lời đọc

Ngày: 04/12/2026. Trạng thái: đã triển khai và xác minh kỹ thuật; chưa nghiệm thu bằng nghe. Báo cáo: `.verification/timing/REPORT.md`.

## Mục tiêu và quyết định của người dùng

Nguồn nhiều ngôn ngữ được dịch và đọc bằng tiếng Việt. Người dùng muốn việc phát hiện, tự xử lý và hiển thị cảnh báo đồng bộ nhất quán, đặc biệt với các câu bị cắt dù đã bật **Tự căn lời đọc theo mốc gốc**.

Quyết định người dùng đã xác nhận: **tự căn audio; lời rút gọn cần duyệt**. Không tự áp dụng nội dung do model viết lại. Bản dịch hiển thị/phụ đề, lời gốc, ID và mốc nguồn được giữ. Thiết kế đã được thực hiện trong code và thử production trên bản sao riêng; không áp dụng ứng viên biên tập lên dự án người dùng.

## Bằng chứng trước triển khai

Dự án dev `d6cc6ab88f304e1dbbe8f1ddc451ad0c`: 162 đoạn, 162 WAV, `fit_speech_to_cues=true`, 68 đoạn có cảnh báo; 58 bị cắt, 5 trùng mốc, 15 dùng khoảng nghỉ. Các loại có thể trùng trên cùng đoạn.

Đo chỉ đọc toàn bộ WAV tái hiện đúng 58 trường hợp vượt khung; lượng audio vượt sau giới hạn tốc độ 1,3× ước tính tổng 23,846 giây. Đây là thời lượng PCM, chưa phân biệt lời nói với khoảng lặng và chưa phải đo forced alignment. Không khẳng định toàn bộ 23,846 giây đều là âm tiết bị mất.

Kiểm tra hiện tại `duration_warning` dùng số từ/âm tiết ước lượng theo mốc end−start: báo 34 đoạn, trong đó 31 trùng với đoạn bị cắt, 3 không bị cắt; bỏ sót 27 đoạn bị cắt. Đoạn 85 có khung nguồn 5,1 giây nhưng chỉ còn 0,45 giây trước cue kế tiếp và WAV dài 5,28 giây. Gợi ý “rút ngắn bản dịch” chung cho trường hợp này không nêu đúng nguyên nhân mốc chồng nhau.

Code hiện có bốn nguồn tình trạng: `duration_warning`, `speech_quality`, `segment.warning`, `job.warnings`; UI và danh sách dự án hợp nhất bằng chuỗi/tự đếm. Mượn khoảng nghỉ và mất audio đều đi vào cùng nhóm advisory. Bật checkbox chỉ lưu tùy chọn, chưa tự chạy căn lại. Dự án đang có bản xuất dù một số đoạn đã bị cắt.

Bằng chứng: `.verification/alignment-redesign/audit.json`, tạo bởi `audit.py`. Manifest dự án không bị sửa.

## Các cách đã cân nhắc

1. Chỉnh nhãn, giảm cảnh báo và tăng tốc mạnh hơn: ít code, nhưng không giải quyết khung bị bóp bởi overlap hoặc bảo đảm giữ lời. Không chọn.
2. Một bộ tính lịch và đánh giá thời gian dùng chung, căn audio có giới hạn, rút gọn phải duyệt: chọn hướng này. Giải quyết nguyên nhân và cho cùng kết quả ở bàn làm việc, rà soát, danh sách dự án và cổng xuất.
3. Kéo dài/chậm video để giữ mọi lời đọc: đổi nhịp hình và mốc nguồn, không phù hợp yêu cầu căn theo video hiện tại. Không đưa vào lượt này.

## Nguyên tắc bắt buộc

- Không cắt phần audio còn chứa nội dung để coi là đã căn xong. Không cho tốc độ tăng vô hạn để xóa cảnh báo.
- Không tự sửa/deduplicate ASR, đoán lại thời gian nguồn hay gộp hai người nói chỉ vì trùng mốc. Những việc cần đối chiếu nguồn phải được nêu đúng.
- Không đánh đồng điều kiện tạo giọng với điều kiện xuất video: chữ sạch có thể tạo TTS nhưng audio vẫn chưa vừa khung.
- Ước lượng trước TTS là thông tin dự kiến; số đo WAV hợp lệ mới là bằng chứng về thời lượng. Không gọi ước lượng là lỗi đã xảy ra.
- Chỉ sửa kết quả bị ảnh hưởng. Giữ bản sửa tay, take, WAV gốc, bản đồng bộ và bản xuất trước đó để nghe/khôi phục.
- Các kết quả/đề xuất có khóa phụ thuộc; thay lời đọc, voice, speed, mốc hoặc hàng xóm làm kết quả liên quan hết hạn. Không để cảnh báo cũ mô tả dữ liệu mới.
- Mở/list/search không gọi model, tải model, chạy TTS, FFmpeg, quét PCM hoặc sửa manifest.

## Một nguồn dữ liệu cho cảnh báo

Giữ kiểm tra nội dung trong `speech_quality`, thêm đánh giá thời gian có cấu trúc `timing_quality`; một hàm tổng hợp backend tạo findings dùng chung cho API/detail/list. UI chỉ trình bày mã, mức độ, hành động và số đo. Không phân loại bằng cách tìm chuỗi tiếng Việt trong `warning`.

Mỗi finding có `code`, `severity` (`info|warning|error`), `phase` (`estimate|measured|aligned`), `blocks` (tập các bước), `segment_ids`, `message`, `action`, `metrics` và `key`. Số đếm là số đoạn có ít nhất một finding cùng loại, không phải tổng số câu thông báo. Với nhóm, tất cả thành viên có finding liên quan và được đếm mỗi đoạn một lần.

| Trường hợp | Mức độ | Ảnh hưởng |
| --- | --- | --- |
| Dự kiến có thể dài khi chưa có WAV | info, phase estimate | Không chặn, không tính vào “Cần xử lý” |
| Đã dùng khoảng nghỉ/tăng tốc trong giới hạn, giữ đủ audio | info | Được tạo/xuất; nằm trong chi tiết điều chỉnh |
| Mốc nguồn trùng nhưng lịch audio thực tế không đè/mất lời | warning | Rà soát lời nguồn, được xuất nếu tất cả điều kiện khác đạt |
| Chưa có audio hiện hành hoặc kết quả thời gian hết hạn | trạng thái pending/stale | Chưa kết luận vừa khung; cần tạo/kiểm tra/căn lại |
| Audio còn vượt khung sau các điều chỉnh cho phép | error `timing_overflow` | Cho tạo/nghe TTS; chặn hoàn tất align và xuất mới |
| Khung khả dụng không dương, audio chồng/ra ngoài video | error `timing_no_slot`/`timing_collision` | Chặn align/xuất; chỉ rõ đoạn/mốc cần xử lý |
| WAV lỗi/thiếu hoặc khác receipt | error `audio_invalid`/`audio_stale` | Cần nhập/tạo lại giọng; không coi duration cũ là đúng |
| Lời đọc trống, chưa dịch, normalizer làm mất chữ | giữ blocker nội dung hiện có | Chặn tạo giọng mới và các bước phụ thuộc |

“Cần xử lý” chỉ tính error đang hiện hành; “Cần rà soát” tính warning đang hiện hành; info có mục chi tiết riêng. Khi mới có kế hoạch theo số đo, hiển thị “Có phương án tự căn”; chỉ kết quả render đã đo mới là “Đã tự điều chỉnh”. Không gộp lỗi thời gian vào nhãn “Cần sửa để tạo giọng”. Giữ `text_quality_summary` cho tình trạng văn bản; thêm `timing_quality_summary` cho thời gian, không đổi ý nghĩa số `ready` cũ.

UI/backend/summary dùng cùng fixtures có code, phase, severity, blocks và số đoạn. Legacy string được hiển thị là cảnh báo lịch sử/chưa kiểm tra theo chính sách mới; không đoán thành kết quả `ready` hoặc xóa khi đọc. Chạy kiểm tra/căn mới sẽ tạo receipt thay thế.

## Bộ lập lịch dùng chung

Tách phần tính slot khỏi `align()` thành hàm thuần, dùng số frame 48 kHz, một lần sắp xếp rồi duyệt tuyến tính. Validator trước render, renderer và validator sau render đều dùng kế hoạch này.

Đầu vào: mốc nguồn, cuối video, lời đọc hiện hành, voice, speed, thời lượng/identity WAV, tùy chọn căn và phiên bản chính sách. Mỗi slot công bố: khung gốc, khung còn trước cue/nhóm kế, khoảng nghỉ được phép, thời lượng audio, tốc độ dự kiến, thời gian thiếu và nguyên nhân hạn chế.

Phải tách `source_overlap` khỏi `audio_collision`. Cue có end vượt start kế không được mặc nhiên coi toàn bộ end−start là thời gian thực sự còn dùng được. Tại tie/containment, thứ tự quyết định ổn định theo start/end/vị trí gốc; không bỏ bất kỳ ID nào. Gap không đi qua cue/nhóm tiếp theo, không ra ngoài video, và không bị cấp hai lần.

Giữ giới hạn đầu tiên: tốc độ tối đa 1,3×; khoảng nghỉ thêm tối đa 0,75 giây; dung sai 20 ms dùng cho sai khác frame/retime, không phải cho phép mất 20 ms lời nói. Không xác nhận một kế hoạch chỉ dựa vào phép chia thời lượng: phải đo file sau `atempo` thật.

Tách biệt hai chính sách: khi tắt tùy chọn, bố trí các WAV hiện tại, tận dụng gap và tăng tốc có giới hạn, không gộp/tạo lại lời. Khi bật, thêm tự xử lý nhóm câu đủ điều kiện dưới đây. Cả hai đều giữ đủ audio; vượt khung chuyển sang cần xử lý thay vì cắt.

## Luồng tự căn

1. Kiểm tra receipt nội dung và giọng hiện hành; dùng hoặc bổ sung phép đo WAV tại thao tác căn. Thu thập tất cả vấn đề trong phạm vi, không dừng ở đoạn lỗi đầu tiên.
2. Tận dụng khoảng nghỉ thật và tăng tốc nhỏ nhất cần thiết, không vượt 1,3×. Không có mô hình AI ở bước căn tốc độ.
3. Với đoạn vẫn không vừa do phân mảnh câu, có thể tạo một đơn vị đọc từ các cue liên tiếp đủ điều kiện: cùng voice và speed, không take thủ công, không lỗi nội dung, không mốc nguồn chồng nhau, không qua dấu kết thúc câu/đổi giọng/khoảng nghỉ >0,25 giây. Giới hạn ban đầu 6 cue và 12 giây khung; phân nhóm ổn định, tối đa một WAV thử cho mỗi nhóm được chọn. Đây là lựa chọn kỹ thuật đề xuất, cần kiểm tra trên audio thật trước khi chốt hiệu quả.
4. Ghép nguyên văn các lời đọc đã chuẩn bị theo thứ tự và tạo TTS nhóm; không sửa từ hay xóa đoạn trùng. Giữ ID/lời/phụ đề nguồn, ghi mapping nhóm→cue. Mốc neo của nhóm là start đầu và giới hạn trước nhóm kế/cuối video; vị trí chính xác từng cue trong WAV nhóm chưa có forced alignment nên không được quảng cáo đồng bộ từng chữ/cue. Hiển thị phương án nhóm khi chưa render, “Đã căn liền N đoạn” khi đã căn và đo thực tế, cùng nút nghe đủ nhóm.
5. Đo WAV sau tạo/retime và kiểm tra không vượt slot/không đè lời. Nhóm vẫn không vừa được đánh dấu cần xử lý, không tạo vòng lặp regroup/rewrite vô hạn.
6. Trả kết quả toàn dự án: đủ khung, đã tự điều chỉnh, cần duyệt lời đọc, cần sửa mốc nguồn. Chỉ những trường hợp phù hợp mới được đưa sang gợi ý rút gọn; với overlap làm sụp khung như cue 85, ưu tiên đối chiếu nguồn, không đặt yêu cầu rút còn 1/10 câu.

Không hứa xử lý hết 58 đoạn bằng code audio. Nhóm là biện pháp bổ sung, không phải bằng chứng ASR đúng hoặc đoạn chắc chắn cùng một người nói.

## Lời đọc rút gọn có duyệt

Thêm một đầu vào lời đọc đã duyệt riêng với `translation`, sử dụng chung hàm chuẩn bị lời đọc cho preflight, TTS, audio key, manual-take revision và giao diện. Trường này không làm thay bản dịch/phụ đề.

Đề xuất có `base_key` gắn lời gốc/bản dịch/lời đọc hiện hành, thuật ngữ, voice, speed, khung thực dùng được và model/prompt biên tập. Đề xuất được lưu trước điểm pause/cancel nhưng chưa tham gia TTS. Chỉ khi người dùng **Áp dụng lời đọc** mới trở thành override hiện hành; khi bất kỳ phụ thuộc thay đổi thì đề xuất/override cần duyệt lại, không tự dùng sai hoặc âm thầm bỏ bản người dùng đã sửa.

Gợi ý rút gọn là thao tác chủ động cho đoạn được chọn, tối đa một yêu cầu/đoạn/lượt, không tự chạy vì có warning. Đánh giá kỹ thuật phải giữ số/đơn vị/tên đã xác nhận, không mất phủ định đã biết, không trống/ngoại ngữ, qua normalizer và thuật ngữ đã duyệt. Các kiểm tra này không chứng minh giữ đủ nghĩa; người dùng luôn đối chiếu/duyệt. Đề xuất không thay đổi hoặc không ngắn hơn phải được báo là không có phương án hữu ích, không tính là đã sửa.

Hy-MT vẫn là model dịch. Không mặc định coi model chuyên dịch có năng lực biên tập lời Việt. Đề xuất kỹ thuật: dùng một model Ollama local biên tập riêng, ban đầu thử `qwen2.5:3b` nếu đã có, với adapter và prompt/version riêng. Không thay model dịch, không tải ngầm. Nếu model biên tập chưa có/không đạt thử năng lực, chức năng vẫn có biên tập lời đọc trực tiếp và thông báo chưa có model gợi ý; không gửi sang cloud hoặc trả “đã tối ưu” giả. Trước khi tuyên bố chức năng gợi ý hoàn tất, phải có kết quả model thật rút ngắn hữu ích ở một số câu Việt từ video và công bố giới hạn.

Sau duyệt, chỉ tạo lại TTS cho đoạn/nhóm bị ảnh hưởng rồi đo lại thời lượng. Duyệt văn bản không tự xác nhận audio đã vừa khung. Take thủ công được lưu lịch sử, yêu cầu chọn/xác nhận lại khi lời đọc thay đổi; không tự tạo TTS đè take.

## Receipt, checkpoint và hiệu năng

`timing_quality` lưu số đo và findings theo key gồm policy version, voice/audio key, dấu vân tay file, lời đọc đã chuẩn bị, mốc hiện tại/hàng xóm, cuối video và tùy chọn. `audio_duration_frames` được ghi khi validate WAV/TTS/import; lưu trong journal theo cùng lifecycle với WAV. File nhóm có khóa từ toàn bộ thành viên theo thứ tự. Bất kỳ thành viên đổi làm vô hiệu đúng nhóm đó.

Không bổ sung đọc hàng trăm WAV khi chỉ list/search. Tại thao tác căn/kiểm tra explicit, đo header một lần mỗi file/identity, dùng lại trong planner; xác minh file và receipt trước render/xuất. Kiểm tra nội dung và timing chạy theo phụ thuộc riêng: mốc đổi không làm model dịch/TTS chạy lại nếu lời đọc không đổi; giọng/lời đọc đổi làm timing cũ hết hạn. Không gọi normalizer hay language detector lại cho những đầu vào không đổi.

List/detail chỉ công bố số đo lần kiểm tra trước còn khớp metadata manifest; không cam kết tệp chưa bị sửa bên ngoài sau đó. Thao tác render/xuất phải kiểm tra lại dấu vân tay/header và mọi file thực sự sẽ dùng. Hành vi xác minh take thủ công đã có được giữ, không bổ sung quét audio timing vào listing.

Mỗi điều chỉnh/đề xuất được checkpoint sau khi ghi file/receipt hợp lệ; resume tái sử dụng kết quả cùng key. File `.part` không được coi là hoàn chỉnh. Không ghi đè WAV nguồn, artifact trước hoặc output cũ; tất cả publish cuối cùng dùng replace nguyên tử sau xác minh. Pause/cancel giữ dữ liệu đã hoàn tất và không đánh dấu `ready` cho phần chưa xác minh.

## Tạm dừng, xuất và tương thích

Nếu còn timing error, lưu báo cáo đủ đoạn, đánh dấu bước align `paused` với lý do `timing_review_required` và job `paused`, giữ `error=null`; không biến một tình huống cần biên tập thành lỗi hệ thống. Không có dubbed mới hợp lệ thì không gán align `ready`. UI phân biệt pause tự chờ duyệt và pause do người dùng; tiếp tục sau khi chỉnh chỉ xử lý phần hết hạn.

`valid_stage(align/mux)`, đường export tự động, `stage_mux` trực tiếp và preview “bản hiện tại” đều phải kiểm tra receipt thời gian hiện hành và điều kiện không mất audio; không chỉ tin vào status/key cũ. Chỉ xem bản cũ/preview lịch sử được phép với nhãn rõ đây là bản trước điều chỉnh, không xác nhận nó hợp lệ theo chính sách mới. Audio từng câu luôn có thể nghe đủ trước khi khắc phục. Không xuất mới từ dubbed đã bị cắt; bản MP4 cũ vẫn giữ để người dùng xem.

Mở dự án cũ không ghi dữ liệu. Thêm version căn mới khiến lần align/export tiếp theo kiểm tra lại/đánh dấu cần cập nhật, không tự dịch hoặc tạo lại toàn bộ giọng. Các string warning cũ và output cũ được giữ để đối chiếu. Không làm schema migration phá manifest hoặc xóa take.

## Giao diện đề xuất

Giữ phong cách giao diện hiện tại, không dựng một trang thiết lập mới. Theo yêu cầu bổ sung của người dùng, **Giọng đọc** có lựa chọn **Tự căn lời đọc, giữ đủ nội dung** trước nút tạo giọng và mô tả giới hạn; dự án mới bật mặc định, dự án cũ giữ lựa chọn. Khi bật và có WAV hiện hành, lưu tùy chọn rồi tự chạy lượt căn toàn bộ bằng thao tác có tiến độ/hủy/pause; khi chưa có WAV, lưu và áp dụng ở bước đồng bộ sau TTS. Luồng tự động chạy đồng bộ trước xuất; chế độ từng bước vẫn giữ nút đồng bộ riêng. Không chạy lại chỉ vì mở trang hoặc HMR. Lỗi lượt căn không tự đổi lại tùy chọn đã lưu. Giá trị tắt phải được lưu rõ để không bị mất khi chuẩn hóa/lưu lại; flag bị bỏ trống trong dự án lịch sử giữ nghĩa tắt trước đây.

Ví dụ tóm tắt:

```text
Căn lời đọc
Đã tự điều chỉnh: 24 đoạn · Cần xử lý: 8 · Cần rà soát: 2
[Xem đoạn cần xử lý]  [Chi tiết điều chỉnh]

Đoạn 46 — Lời đọc chưa vừa khung
Audio 2,80 s · Khung 1,30 s · Tăng tối đa 1,30× vẫn thiếu 0,85 s
[Nghe đủ câu] [Gợi ý lời đọc ngắn hơn] [Sửa lời đọc]

Đoạn 85 — Mốc nguồn chồng nhau
Mốc ghi 5,10 s, còn 0,45 s trước đoạn kế tiếp
[Nghe nguồn và kiểm tra mốc]
```

Các con số tóm tắt trong ví dụ UI là minh họa, không phải kết quả dự án đã sửa. Số đo cue 46/85 lấy từ audit thực.

Banner/toast chỉ nêu số lượng và hành động; danh sách chi tiết có lọc và phân trang. Không đổ toàn bộ vài chục đoạn cảnh báo vào một khối đỏ hoặc toast kéo dài. Khi thay lời đọc/voice/mốc, hiển thị kết quả thời gian cũ là cần kiểm tra lại, không tiếp tục đếm nó như lỗi đã đo của bản mới.

Màn duyệt lời đọc đặt bản dịch, lời đọc hiện tại và ứng viên cạnh nhau; có trạng thái chờ duyệt/đã duyệt/hết hạn. Không dùng “Sửa các đoạn lỗi” của bản dịch để tự sửa lỗi thời gian. Danh sách video, ba cột và màn rà soát cùng đếm những findings đang hiện hành; info không làm badge “Cần kiểm tra” tăng lên.

## Xác minh và điều kiện nghiệm thu

1. Một planner/fixture chung cho validator/render/UI-summary; đoán trước TTS không giữ lại như warning lỗi khi WAV mới đã vừa khung.
2. Tests về gap, overlap/containment/tie, cuối video, zero slot, thay mốc hàng xóm, file hỏng, retime rounding, pause/cancel và đầy đủ nội dung.
3. Artifact PCM đầu ra không bị cắt để ép timeline; trường hợp chưa vừa cho báo cáo trước khi publish, chặn mọi đường xuất mới, giữ output cũ.
4. Đề xuất chưa duyệt không đổi translation, spoken input, audio key, take hoặc xuất; đề xuất hết hạn không áp dụng được. Duyệt chỉ vô hiệu phần liên quan và kiểm tra thời lượng lại sau TTS.
5. Mở/list/search không gọi model/TTS/FFmpeg hoặc quét WAV mới; benchmark fixture 2.696 cue để phát hiện hồi quy.
6. Chạy thử trên clone dự án 162 đoạn, so sánh trước/sau: số đoạn thiếu thời gian, overlap chưa rõ, audio bị cắt (phải 0 với bản publish mới), tốc độ từng câu và số model/TTS calls. Không có tiêu chí “warning phải bằng 0”.
7. Nghe/đối chiếu mẫu trước-sau gồm nhóm, câu rút gọn đã duyệt, overlap và câu ngắn. Nếu không nghiệm thu bằng nghe thì báo rõ giới hạn; không suy độ tự nhiên/đúng nghĩa từ test kỹ thuật.

## Ngoài phạm vi

Không đổi model ASR, làm OCR phụ đề, tự deduplicate giả thuyết nhận dạng, kéo dài video hoặc thêm dịch vụ/cloud/dependency mới. Việc xác định đúng mọi ý nghĩa, nhãn người nói và sửa transcript sai không được coi là bài toán đã giải bằng căn thời gian.

## Kết quả triển khai

Python 497 bài (492 đạt, 5 bỏ qua); UI 235/235, TypeScript/Vite build và Rust 22/22 đạt. Review độc lập không còn phát hiện quan trọng. Clone dự án hiện có `4c988310` đủ 162 cue: planner từng cue còn 59 đoạn bị chặn, phương án nhóm còn 29; 133 có phương án vừa khung và 5 cần rà soát mốc. Toàn bộ lượt căn tạm dừng trước publish, không có bản phối/MP4 mới được coi là hoàn tất. Hash dự án nguồn và video giữ nguyên.

Ba câu thử helper thật: hai ứng viên ngắn hơn, một không hữu ích; lời ngắn hơn không bảo đảm đúng nghĩa hay vừa khung. Chỉ mô phỏng duyệt một câu trên clone và xác minh đổi đúng WAV cue/nhóm liên quan. Chưa nghe nghiệm thu. Số liệu, giới hạn và bằng chứng đầy đủ ở báo cáo được liên kết đầu tài liệu.
