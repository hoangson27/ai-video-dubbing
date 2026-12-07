# Kiến trúc đích cho luồng lồng tiếng

## F. Recommended Architecture — TO-BE

Phương án B theo [ADR đã chọn](OPTIMIZATION_DECISIONS.md#e-architecture-decision-records). Luồng bắt đầu sau khi nguồn đã sẵn sàng. Tauri giữ quyền truy cập media và quản lý tiến trình. Python tiếp tục chạy một request trong một tiến trình ngắn hạn. Ollama tiếp tục là daemon local độc lập. Một tác vụ ghi dự án tại một thời điểm.

```mermaid
flowchart LR
  UI["Vue / WebView2<br/>snapshot, delta có seq, draft riêng"] <-->|"commands và events"| R["Tauri<br/>lease, cancel marker, Job Object"]
  R <-->|"JSON request và JSON Lines"| E["Engine theo request<br/>stage key và kiểm tra receipt"]
  E --> A["Phiên ASR / sửa nguồn<br/>lazy Whisper"]
  E --> L["Phiên dịch / đề xuất<br/>identity cố định theo đợt"]
  L --> O["Ollama loopback"]
  E --> T["Phiên TTS và WAV thử<br/>ONNX trước, CUDA sau khi đạt A/B"]
  E --> P["Planner thời gian<br/>kiểm tra và tái sử dụng measurement"]
  E --> F["FFmpeg<br/>copy hoặc encode theo nhu cầu"]
  E --> S["Manifest + journal dịch và voice<br/>JSON/SRT materialize theo đợt"]
  S --> E
  F --> S
```

```mermaid
flowchart TD
  X["Nguồn sẵn sàng"] --> A["Probe / extract / ASR từng khối"]
  A --> B["Sửa vùng nguồn cần thiết trong một phiên"]
  B --> C["Đóng phiên Whisper trước khi chạy Ollama"]
  C --> D["Dịch các ID thiếu, commit từng reply"]
  D --> E["Xác minh lời đọc và chuẩn bị WAV còn thiếu"]
  E --> F["Căn toàn timeline, giữ các WAV còn đúng"]
  F --> G{"Còn lỗi chặn?"}
  G -->|"Không"| K["Xác minh receipt hiện tại"]
  G -->|"Có, đủ điều kiện"| H["Gom đề xuất theo đợt có giới hạn"]
  H --> I["Sinh và đo đúng các WAV thử"]
  I -->|"Có WAV đạt, commit"| F
  I -->|"Thử hết hoặc còn lỗi"| J{"Đã bật co giãn và lỗi phù hợp?"}
  J -->|"Có"| Y["Tạo một time map chung cho hình, audio, phụ đề"]
  Y --> K
  J -->|"Không"| Z["Lưu trạng thái, trả quyền rà soát"]
  K --> M{"Có thay đổi hình hoặc thời gian hình?"}
  M -->|"Không"| N["Sao chép video, trộn và ghép audio"]
  M -->|"Có"| Q["Mã hóa libx264 hoặc NVENC đã nghiệm thu"]
  N --> R["Xác minh và công bố bản xuất"]
  Q --> R
```

### Ranh giới thay đổi

| Hành động | Thành phần |
|---|---|
| **Giữ** | GUI, IPC request/response, native file approval, kho dự án theo thư mục, stage cache, atomic manifest, voice journal, model/codec hiện tại, cơ chế step/manual, Job Object, kiểm tra artifact và lịch sử bản xuất. Bước nhập và xử lý phụ đề nguồn giữ theo phạm vi người dùng yêu cầu. |
| **Đổi** | Ownership của phiên Whisper/VieNeu và TTL theo đợt Ollama, thông tin progress theo bước con, thứ tự gom sửa cảnh báo, số lần dựng snapshot, cổng lựa chọn encoder lúc xuất. |
| **Bổ sung** | Journal dịch có generation/sequence, delta event có phiên bản, provenance cho artifact mới khi chạy backend thay thế, đo latency và mức dùng tài nguyên theo phase. |
| **Bỏ sau khi kiểm chứng tương đương** | Các lần materialize JSON/SRT sau từng reply, rebuild toàn bộ snapshot trên mỗi reply, unload giữa các cue trong một đợt sửa đã gom và quét TTS lần nữa khi không có cue bẩn. |

### Hợp đồng tài nguyên

1. Phiên Whisper mở khi có ASR cache miss đầu tiên hoặc cần repair. Tái sử dụng cho các cửa sổ cùng model/device/language policy trong request. Ngôn ngữ nhận dạng vẫn là đối số từng lời gọi. Nếu request chỉ chạy `transcribe` rồi dừng, đóng ở cuối request. Khi resume với transcript đã lưu, mở phiên repair riêng nếu cần. CTranslate2 4.8.5 expose `unload_model`; gọi khi iterator cuối đã đóng và đo tài nguyên thực trước khi khởi động Ollama. [providers.py:210](../../engine/dubbing/providers.py#L210) · [CTranslate2 Whisper binding v4.8.5](https://github.com/OpenNMT/CTranslate2/blob/v4.8.5/python/cpp/whisper.cc)
2. Ollama giữ đúng model/digest trong đợt. Mỗi prompt giữ một cue, thứ tự context không đổi. Một đợt gồm nhiều request, có thể pause sau phản hồi đã lưu. Yêu cầu unload khi xong đợt hoặc trước khi pipeline chuyển sang việc cần VRAM. Trên 6 GB, chỉ thử preload khi có headroom đã đo. Khi CPU TTS cùng tồn tại với Ollama, phải đo RSS và mức tranh CPU trước khi cho phép overlap inference. [providers.py:559](../../engine/dubbing/providers.py#L559) · [Ollama API trạng thái model](https://docs.ollama.com/api/ps)
3. VieNeu mở lazy ở WAV thiếu đầu tiên. Phiên ONNX có thể dùng lại cho candidate, group và synth trong cùng request. Với CUDA, gom đề xuất LLM rồi giải phóng hoặc xác nhận residency phù hợp trước pha TTS, tránh để hai model nặng đồng thời chiếm VRAM. Nếu cần giữ ngữ cảnh từng cue sửa, ưu tiên cùng phiên tuần tự. Những candidate có thể gom phải chứng minh không phụ thuộc bản vừa được duyệt. [warning_resolution.py:226](../../engine/dubbing/warning_resolution.py#L226)
4. Giữ lỗi GPU bắt buộc là lỗi rõ ràng. Khi A/B xác nhận adaptive batch, thu nhỏ batch CUDA sau OOM có giới hạn. Chỉ chạy lại cue chưa commit. Xác nhận phiên lỗi được dọn trước lần thử lại. AUTO mới được fallback CPU theo policy đã phê duyệt. Cancel hoặc crash bỏ tài nguyên thuộc request, phần daemon do app sở hữu giữ quy tắc cleanup riêng. [providers.py:193](../../engine/dubbing/providers.py#L193) · [process.rs:32](../../src-tauri/src/process.rs#L32)

### Hợp đồng state và cập nhật UI

- Manifest đã gộp cộng các journal hợp lệ của cùng generation là dữ liệu để khôi phục project. ID, model identity, translation signature, `job_id`, generation, revision, sequence và trạng thái response đi cùng mỗi record dịch. Ghi atomically theo reply, gồm mapping ID → text và cảnh báo. Journal giới hạn record và xác thực ID/revision. Replay chỉ đọc, bỏ tail chưa hoàn tất, báo sai khác khi gặp record đầy đủ nhưng không hợp lệ. Bấm tiếp tục mới được sửa tail dưới lock.
- `fsync` theo reply hoặc batch provider để giữ ranh giới pause hiện tại. Nếu dùng chỉ số last durable seq, không báo cue thành công cho UI trước ranh giới này. Khi gộp, ghi snapshot với journal sequence đã áp dụng, sau đó mới xoay journal. Replay lặp tại bất kỳ điểm crash nào phải ra đúng cùng kết quả.
- JSON/SRT, log response và cửa sổ bộ nhớ dài cần tách vai trò. Lưu response lớn dạng phân đoạn có giới hạn, trỏ bằng ID/digest. Materialize bản dịch khi kết thúc step/repair, khi pause sạch, trước khi artifact được mở hoặc dùng bởi bước cần file, hoặc theo cadence đo được. Giữ metadata và checkpoint giọng hiện có. Trước rollback writer phải flush snapshot tương thích và xác minh file được publish.
- Event snapshot đầy đủ cho load, đổi cấu trúc ID, hoặc khi mất chuỗi. Delta mang `job_id`, revision/seq duy nhất tăng, identity của đợt, thay đổi cue, tiến độ và summary đã xác nhận. UI bỏ bản trùng/lỗi thứ tự, xin snapshot khi có gap, giữ draft dirty của đoạn khác và selection/follow đang dùng. Batch UI có thể gộp nhiều delta mỗi lần vẽ. Race giữa chuyển dự án, pause và event cuối là test bắt buộc. [App.vue:538](../../src/App.vue#L538) · [jobs.py:302](../../engine/dubbing/jobs.py#L302)

### Invariant của căn và sửa cảnh báo

1. Mọi cue được bao phủ đúng một lần trong aligned receipt, hoặc trong một nhóm đủ điều kiện, giữ thứ tự lời. Không tự cắt audio để vừa. Bảo toàn mốc nguồn, giữ manual take đã xác nhận và mapping phụ đề. Chỉ phần hình render được dùng time map mới khi tùy chọn co giãn đã bật.
2. Planner dùng frame 48 kHz và audio thực đo, giới hạn hiện có gồm tăng tốc tối đa 1,30×, khoảng nghỉ đến 0,75 s, shift 0,35/0,75 s khi đủ điều kiện. Nhóm cùng preset, cue không chồng, không qua manual take hoặc dấu kết thúc câu theo logic hiện tại. Quy tắc cùng preset không phải bảo đảm có cùng người nói. Giữ thêm ranh giới speaker nếu có metadata đáng tin hoặc đã xác nhận, tránh suy diễn từ nhãn nam/nữ.
3. Candidate rút gọn giữ ý, số, tên, phủ định, đại từ/xưng hô và term đã xác nhận. Giữ các kiểm tra hiện có và review lỗi còn chặn. Tự sửa giữ lời gốc, bản dịch và take đã chỉnh tay. Đưa điểm mâu thuẫn vào rà soát để người dùng quyết định. Cho phép tối đa hai đề xuất/cue/input, tối đa ba vòng căn trước elastic fallback. Checkpoint trạng thái đang thử để khi crash biết attempt nào chưa hoàn tất. Đo trial đầy đủ, chỉ commit nếu không thêm blockers. Giữ chính WAV đã đo, không synth lại sau commit.
4. Tối ưu lần đầu là reuse measurement và tránh rerun synth sạch. Vẫn tính plan toàn video khi input key đổi. Nếu benchmark cần incremental planning, bắt đầu tại cue đổi, cue trước, cue sau và nhóm liền kề. Mở rộng tới anchor ổn định khi giới hạn khoảng nghỉ/shift lan tiếp. Với elastic, cập nhật toàn suffix chịu đổi mốc, rồi so với full plan. Khi cluster phức tạp hoặc khác kết quả tham chiếu, dùng full plan. [speech_timing.py:187](../../engine/dubbing/speech_timing.py#L187) · [speech_groups.py:22](../../engine/dubbing/speech_groups.py#L22) · [alignment.py:78](../../engine/dubbing/alignment.py#L78) · [timing_workflow.py:116](../../engine/dubbing/timing_workflow.py#L116)

### Ma trận xử lý gia tăng

`invalidate()` hiện đánh dấu stage và các bước sau cần cập nhật, xóa đường dẫn bản xuất hiện hành và giữ lịch sử bản xuất. Key và receipt theo cue cho phép dùng lại artifact ngay cả khi stage bị stale. Dùng các quy tắc này làm nền. Cột phạm vi đích là hợp đồng cho lần chạy tiếp, cần regression cho patch đổi nhiều trường cùng lúc. [stages.py:20](../../engine/dubbing/stages.py#L20) · [stages.py:96](../../engine/dubbing/stages.py#L96) · [project_edits.py:89](../../engine/dubbing/project_edits.py#L89) · [project_edits.py:136](../../engine/dubbing/project_edits.py#L136)

| Thay đổi | Stage phải kiểm tra hoặc chạy lại | Cue/cache chịu ảnh hưởng | Artifact có thể dùng lại và rủi ro |
|---|---|---|---|
| Sửa lời gốc | Update transcript → translate → TTS → align → export | Cue sửa và ngữ cảnh câu trước/sau theo `sentence_context`. Repair tái phân đoạn có thể thay tập ID. Bản dịch tay giữ và có cờ rà soát. | Giữ nguồn/WAV nguồn, transcript ngoài nhóm, bản dịch và audio có receipt còn đúng. Khi resegment, snapshot UI cần nhận ID mới và đối chiếu draft. |
| Sửa bản dịch, kể cả sửa hàng loạt | Lưu bản dịch → TTS cho đoạn đổi → align → export | Spoken text/override và manual take revision được đối chiếu, cue nhóm thời gian liên quan được tính lại. Xác nhận bản dịch không đổi không cần inference nếu cache hợp lệ. | Giữ ASR và WAV còn đúng, giữ lịch sử take. Bản thu chưa xác nhận cần kiểm tra lại. |
| Đổi giọng một cue | Kiểm tra voice assignment → TTS → align → export | Voice override, preset thực dùng và nhóm chung giọng quanh cue. | Giữ dịch và WAV ngoài phạm vi, giữ manual take nếu còn phù hợp policy xác nhận. |
| Đổi preset nhiều cue, mode hoặc tốc độ | TTS và downstream | Cache theo preset thực dùng và speed. Nhóm theo mode có thể cần phân loại lại nếu nguồn/mốc/receipt thay đổi. | Giữ transcript/dịch và WAV toàn bộ cue có key khớp. Không suy từ stage stale rằng phải sinh lại mọi file. |
| Sửa timestamp | Update transcript → align. Chế độ gender auto có thể cần cập nhật classifier và TTS | Cue sửa, anchor trước/sau, cue không lời có WAV im lặng phụ thuộc độ dài. Với elastic, thời gian xuất đoạn sau có thể đổi. | Giữ bản dịch, WAV lời đọc nếu voice/spoken/speed giữ nguyên, xác nhận lại take khi revision yêu cầu. |
| Đổi model dịch hoặc style/glossary | Dịch các cue tự động bị stale → TTS nơi lời đọc đổi → align → export | Translation identity, prompt version, profile/bản dịch thủ công. Term xác nhận có thể chỉ ảnh hưởng cue chứa term. | Giữ ASR, bản dịch tay, WAV cùng spoken text/preset và input quality. Khi digest mới được xác minh, cache cũ tự động mất hiệu lực phù hợp. |
| Đổi model/backend TTS | TTS → align → export | Toàn bộ cue TTS tự động thuộc identity cũ nếu người dùng yêu cầu regenerate. Receipt ghi backend thực tế cho phiên sinh mới. | Giữ transcript, dịch và take thủ công đã xác nhận. Áp dụng chính sách rõ ràng để cache AUTO CPU cũ không vô tình làm sai bài đo CUDA. |
| Đổi tùy chọn alignment/co giãn | Align → export | Timing plan, group context nếu lựa chọn ảnh hưởng, receipt time map, preview và mọi phụ đề đổi mốc nếu co giãn. | Giữ WAV TTS gốc nếu key đúng, tái sử dụng audio nhóm theo context đủ điều kiện. |
| Đổi âm lượng | Export | Chỉ mix audio. Nhánh cache mix tương lai có key source audio, aligned receipt, tracks, gain, limiter và output rate. | Giữ ASR, dịch, TTS và align. Video đã render chỉ dùng lại nếu key hình/timeline/style khớp và packet timing hợp lệ. |
| Đổi kiểu phụ đề | Export | ASS và video render khi bật hard sub. SRT giữ mốc từ time map nếu timeline như cũ. | Giữ aligned WAV, có thể giữ audio mix hợp lệ theo key nếu đã triển khai và có nhu cầu. |
| Xuất lại không sửa nội dung | Export và kiểm tra receipt | Kiểm tra nguồn, WAV và time map, tạo version mới như hiện tại. | Giữ toàn bộ inference và aligned audio hợp lệ. Giữ con đường encode hoặc copy phù hợp với tùy chọn và container. |
| Đổi audio track hoặc model/ngôn ngữ ASR | Track đổi từ extract, model/ngôn ngữ từ transcribe | Audio revision, ASR cache/checkpoint, source repair receipt và cue mapping. | Chỉ dùng lại phần chứng minh tương đương, cần xem lại nếu không ánh xạ được các sửa tay. |

### Chính sách xuất sau nghiệm thu

Chọn nhánh theo **phép biến đổi thực tế**, nên chỉ bật elastic mà không có span vẫn đủ điều kiện copy. Tách cờ phụ đề dính, phụ đề rời và soft track nếu bổ sung. Với soft track, xác minh hỗ trợ codec/container và player trước. Với hard sub hoặc time map khác, dùng bộ lọc hiện tại. NVENC chỉ thay phần encode khi capability probe và quality gate đạt. Tách fallback encoder và fallback container. Với lỗi thiếu GPU/driver được nhận diện, thử libx264 trong cùng container trong giới hạn một lần. Tiếp đó dùng MP4→MKV theo chính sách hiện tại nếu lỗi ghép và định dạng tự động. Cancel, lỗi ghi đĩa hoặc source thay đổi phải dừng thay vì retry. [presentation_media.py:136](../../engine/dubbing/presentation_media.py#L136) · [stages.py:682](../../engine/dubbing/stages.py#L682) · [FFmpeg streamcopy](https://ffmpeg.org/ffmpeg.html#Streamcopy) · [NVIDIA codec support](https://developer.nvidia.com/video-encode-decode-support-matrix)

Cache reuse sau khi đổi style/volume chỉ nên bổ sung khi có bằng chứng từ benchmark re-export. Cần tách key của hình và audio, include time map, encoder/container, stream index, filter, màu, gain, limiter và fingerprint của đầu vào. Không thêm DAG riêng ở lần này. Stage ledger, các input key và receipt đã biểu diễn đủ phần lớn dependency hiện tại.
