# Hy-MT Phase 1B.1 — Phạm vi nguyên nhân của sai khác bản dịch

## Kết luận và điều kiện tái hiện

**CONFIRMED** · Trên Ollama 0.40.16 với Hy-MT3 1.8B Q8_0, request của cue 9 trả “Bác sĩ Lin” khi runner nguội và “Bác sĩ Lý” khi chạy sau đúng chuỗi tám request của fixture. Bỏ qua app và gửi lại cùng JSON tới daemon cô lập vẫn tái hiện **2/2** lần. Runner nạp sẵn nhưng chưa infer dịch đúng ở **2/2** lần. Đảo chuỗi tám request cũng dịch đúng ở **2/2** lần. Điều kiện quan sát được là lịch sử inference của runner đang resident. [Ảnh chụp A](../../.verification/phase1b1-hy-mt/reproduce/reproduce-A/summary.json) · [Ảnh chụp B](../../.verification/phase1b1-hy-mt/reproduce/reproduce-B/summary.json) · [Replay B](../../.verification/phase1b1-hy-mt/reproduce/direct-B-1.json)

| Bằng chứng | Giá trị |
|---|---|
| Input digest | `c4c471c3fe644cc38fbc5836f286e655ba56666d7be02e764e711cb20dd867bd` |
| SHA-256 request UTF-8 của cue 9 ở A/B | `e36fbb5108738320b712a07f7251b51b8055c4bf34b1f864204e6ec2a0de896e` |
| SHA-256 prompt của cue 9 | `48ec969ff789bd1be1699ad93c3b38e2643005f345f600d73e5eea8c95bd56af` |
| Model manifest SHA-256 | `558d324a36cb2cf73a1e5740bd2cb2a63eed935b15562f1159b368bff55ea8d6` |
| Template SHA-256 | `b7491ec0e9c869dfce20f2176758099bf248d979dd05530ede99deb21698acee`. `/api/show` trả template Jinja Hy-MT, không có system/parameters đặt thêm. Request có một message `user` |
| Runner | `llamacpp` Windows AMD64 build `6c01da627`, GPU offload, `-np 1`, `-c 2048`, batch/ubatch `512/512`, FP16 KV |
| Tham số cue 9 | `temperature=0.7`, `top_p=0.6`, `top_k=20`, `repeat_penalty=1.05`, `num_ctx=2048`, `num_predict=512`, `seed=20261204`, `keep_alive=45s` |

Các biến thể direct giữ payload đích đúng byte, trừ G/H cố ý đổi cùng seed thành `717171`. `direct-*.json` lưu chuỗi request, nội dung synthetic, residency trước/sau, toàn bộ response và offset log. `direct-*.log` có runner port, load, tiến trình slot, số token và cache. `identity.json` lưu `/api/version`, `/api/tags` và `/api/show`. [Capture HTTP của app](../../scripts/benchmark-phase1b.py#L120) · [Replay](../../scripts/benchmark-phase1b1.py#L59) · [Model identity](../../.verification/phase1b1-hy-mt/reproduce/identity.json)

| Biến thể | Kết quả cue đích | Token prompt lấy từ cache trong lượt 1 |
|---|---|---:|
| A · nguội trước mỗi cue, direct target nguội và app cold-per-cue | Lin | 0 |
| B · cùng runner sau tám request theo thứ tự gốc | Lý 2/2 direct, Lý ở app | 56 |
| C · preload bằng chat rỗng, cue đích là inference đầu tiên | Lin 2/2 | 0 |
| D · chạy liên tiếp đúng payload | Lin 8/8, bốn lượt trên mỗi runner | 0, 166, 166, 166 |
| E · đảo thứ tự tám request trước target | Lin 2/2 | 53 |
| F · một request không liên quan trước target | Lin 2/2 | 2 |
| G · warm sau tám request, toàn chuỗi dùng seed 717171 | Lin 2/2 | 56 |
| H · cold, seed 717171 | Lý 2/2 | 0 |
| I · selector `0`, model vẫn resident theo TTL | Lý trong đợt 10 cue | Xem trace Z |
| J · chia sẻ scope theo chính sách daemon dùng chung | Lý trong đợt 10 cue | Xem trace J |
| K · chia sẻ scope theo lease độc quyền, model ban đầu nguội | Lý trong đợt 10 cue | 56 ở lượt B |

Một đối chứng chỉ lấy request ngay trước target cho Lin cả hai lần và có 53 token tái sử dụng. Route trực tiếp chứa đúng prompt từ app, do đó tái hiện nằm dưới ranh giới app. Cue 10 thực sự đổi prompt vì app lấy bản dịch cue 9 làm ngữ cảnh. Hai hash cue 10 lần lượt bắt đầu `61b029075794` và `d761c81865bd`. [Đối chứng một request](../../.verification/phase1b1-hy-mt/reproduce/direct-I-prefix-1.json) · [Selector 0](../../.verification/phase1b1-hy-mt/policy/policy-Z/summary.json) · [Shared opt-in](../../.verification/phase1b1-hy-mt/policy/policy-J/summary.json)

## Phân loại giả thuyết

| Giả thuyết | Phân loại | Bằng chứng |
|---|---|---|
| Lịch sử inference và thứ tự request | **CONFIRMED** | Direct B/E gửi cùng payload và cùng cỡ context, chạy hai thứ tự thì có hai kết quả. C đối chứng chỉ nạp sẵn và chưa infer. |
| Prefix cache/KV cache được dùng | **CONFIRMED** | Cùng 167 prompt token. B tái sử dụng 56 và eval 111, log ghi chọn một prompt cache tương đồng hơn rồi `memory_seq_rm [56, end)`. E tái sử dụng 53. D dùng tới 166 token mà vẫn giữ Lin. |
| Cache làm thay đổi logits và gây lỗi tên cụ thể | **LIKELY** là đường cần cô lập | B khác C/E tại trạng thái cache. Chưa có A/B giữ nguyên runner và chỉ tắt cache qua API Ollama công khai, cũng chưa đối chiếu logits từng token. Cache hit tự nó chưa dự đoán được lỗi. |
| KV corruption, leakage giữa cue, sampler giữ state và numerical nondeterminism GPU | **INCONCLUSIVE** | Không có dump KV, logits hoặc trace sampling state đủ để phân biệt. Log thực tế có `conv_id` rỗng và tail KV bị cắt từ điểm kết thúc prefix. Hành vi lặp theo chuỗi quan sát được, kể cả với seed cố định. |
| Thiếu seed, thay prompt/template hoặc context allocation gây lỗi cue 9 | **NOT_SUPPORTED** | Cùng request, seed, template, digest và context 2048. Nhánh app gửi cùng serialized bytes. Direct runs có cùng 167 prompt token. |
| Model có thể tự chọn sai tên ngay ở cold | **CONFIRMED** | H cho “Lý” khi lạnh với seed thử nghiệm. Đây là điểm yếu dịch tên của model/cấu hình. Chưa có đủ bằng chứng để quy lỗi triển khai cụ thể cho runner hoặc model. |

Code Ollama đúng phiên bản chuyển `seed` và đặt `cache_prompt=true` trong request native tới llama-server. `ChatRequest` công khai không có trường reset cache/inference state, còn unload cần quản lý ownership và xóa residency. Không chọn reset bằng endpoint nội bộ. Giữ production sampling, prompt và model hiện có. [Ollama native chat v0.40.16](https://github.com/ollama/ollama/blob/v0.40.16/llm/llama_server.go#L2138-L2185) · [Ollama API types v0.40.16](https://github.com/ollama/ollama/blob/v0.40.16/api/types.go) · [Ollama Chat API](https://docs.ollama.com/api/chat) · [Runner log B](../../.verification/phase1b1-hy-mt/reproduce/direct-B-1.log)

## Corpus đối chiếu 100 cue

50 tình huống tổng hợp có bản nguồn Anh và Trung, tổng cộng **100 cue** chạy thành **200 phản hồi**. Fixture bao phủ tên người, địa danh, tổ chức, sản phẩm, tiền, ngày, số lượng, phủ định, đại từ/xưng hô, thuật ngữ và độ dài. Sáu cue có background tiếng Việt cố định để cô lập tác động runner. Trong 10 nhóm 10 cue, đảo thứ tự chạy cold/warm theo block. Cold giải phóng runner giữa từng cue. Warm bắt đầu nguội ở mỗi nhóm rồi giữ runner theo TTL cho 9 cue còn lại. Từng cặp có cùng SHA-256 payload. [Nguồn và bản tham chiếu](../../scripts/hymt_quality_corpus.tsv) · [Cách chạy và chấm lexical](../../scripts/hymt_quality_corpus.py#L45) · [Kết quả từng cặp](../../.verification/phase1b1-hy-mt/summary.json)

| Metric | Cold | Warm |
|---|---:|---:|
| Cue có ít nhất một cờ lexical | 20/100 | 19/100 |
| Cờ tên người / địa danh / tổ chức / sản phẩm | 0 / 3 / 1 / 0 | 0 / 3 / 1 / 0 |
| Cờ số, tiền, ngày, phủ định và đại từ | 0 | 0 |
| Cờ từ khóa nghĩa / thuật ngữ | 11 / 7 | 10 / 7 |
| Phản hồi rỗng, dừng do length hoặc lặp nguyên câu theo bộ dò | 0 | 0 |
| Prompt cache hit theo API | 0/100 | 90/100 |

Có **11/100** cặp khác nội dung, **0 cờ lexical mới**, 19 cue cùng có cờ và một cờ cold được gỡ ở warm. Đối chiếu toàn bộ 11 cặp khác văn bản, các cue có cờ và sáu cue có background cho các nhận định sau.

- Cả hai nhánh bỏ cổng phía tây và thêm người ở `02-zh`, dịch sai Huế và Cần Thơ ở `04-zh` và `06-zh`, dịch sai thiết bị ở `20-en`, `20-zh`, `46-en`, `46-zh`, và xuất hiện lỗi nghĩa hoặc vai người nói ở `16-zh`/`23-zh`. Hai nhánh có thể cho hai lỗi khác nhau cùng một loại. `04-zh` đổi địa danh sai “Từ Hóa” thành một địa danh sai khác “Thâm Cửu”.
- `41-zh` cold “chưa được sạc” giữ trạng thái. Warm “không được sạc” có thể đọc thành cấm sạc. Bộ dò phủ định đơn giản chấp nhận cả hai. Đây là một trường hợp cần review nghĩa, dù số hợp lệ và cờ phủ định đều giữ nguyên.
- Sáu cue có background giữ cùng bản dịch giữa hai nhánh. `22-en` gỡ cờ vì warm có từ “xong”, còn cold “đã làm rồi” truyền đạt cùng ý. “Can Tho”, “nạp điện” và “Hội Hồng cầu” là ví dụ cờ lexical do tập alias còn hẹp. Không dùng số cờ làm số lỗi chính xác.

Corpus 100 cue dùng prompt trực tiếp với một số context tĩnh. Reproduction 10 cue đi qua repair và giữ context có phụ thuộc theo thứ tự, vì thế lỗi Lin/Lý của repair là bằng chứng riêng. Corpus tổng hợp có số lượng hữu hạn, chưa qua đánh giá mù độc lập và không bao phủ các ngôn ngữ khác. Gate vẫn FAIL. [Kết quả corpus](../../.verification/phase1b1-hy-mt/corpus/corpus.jsonl) · [Bằng chứng repair](../../.verification/phase1b1-hy-mt/reproduce/reproduce-B/summary.json)

## Policy giảm thiểu

Giữ `AIVD_HYMT_SESSION_REUSE=1` cho benchmark và kiểm tra opt-in có review. Selector tắt chỉ trả scope warning về từng cue. Đối chiếu cold-per-cue cần daemon riêng đã xác minh exclusivity, kiểm tra `/api/ps` tại từng ranh giới và giữ bản dịch đã commit. Cue nghi ngờ cần đi qua review hiện có, với bảo vệ F13. Không thêm tên riêng hardcode, lần gọi lại cho mọi cue hoặc tự ghi đè bản dịch đã duyệt. [Selector và phạm vi](../../engine/dubbing/pipeline.py#L124) · [Điều kiện release](../../engine/dubbing/ollama_session.py#L191) · [Hồi quy F13](F13_FIX_REPORT.md)
