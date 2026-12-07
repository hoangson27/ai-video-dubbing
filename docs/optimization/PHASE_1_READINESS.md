# Điều kiện mở Phase 1 theo provider

| Provider | Readiness | Bằng chứng và phần cần xác minh |
|---|---|---|
| Whisper | **GO rollout Phase 1A trên cấu hình đã đo** | Ba cửa sổ CUDA nạp 3 → 1, giữ 45 word timestamps. ASR ba chunk + hai repair giảm 3 → 1, release trước dịch. [Gate và rollout](PHASE_1A_IMPLEMENTATION_REPORT.md) |
| Hy-MT | **NO GO cho mặc định. CONDITIONAL GO cho opt-in có review** | Phase 1B.1 tái hiện lỗi tên bằng replay Ollama trực tiếp. Tắt scope warning không reset runner trên daemon dùng chung. Giữ context dynamic. [Báo cáo Phase 1B.1](PHASE_1B_1_REPORT.md) |
| VieNeu | **CONDITIONAL GO, opt-in Phase 1C** | ONNX CPU controlled overflow giảm 3 → 1 init và 34,6% wall. Fixture live xác minh cả trial được chọn và bị loại qua hai tình huống. Mặc định để lifecycle theo pass. [Phase 1C](PHASE_1C_IMPLEMENTATION_REPORT.md) |

Quyết định kiến trúc vẫn là B. Trạng thái trên đánh giá khả năng triển khai từng hạng mục sau khi được duyệt. [Baseline Phase 0.1](BASELINE_RESULTS.md#baseline-bổ-sung-phase-01) · [Kết quả Phase 0.1](PHASE_0_1_REPORT.md)

## Whisper — Phase 1A

- Owner, identity, cache, release và fallback của phiên đã hiện thực ở [thiết kế Whisper](WHISPER_SESSION_DESIGN.md). Rollback bằng `AIVD_WHISPER_SESSION_REUSE=0`, với đường tương thích cache/checkpoint đã có test. [Hồi quy](PHASE_1A_REGRESSION_REPORT.md)
- Median giảm 47,2% cho repair-only ba cửa sổ và 33,9% cho ASR kết hợp hai repair trên fixture D1. CPU/AUTO, cache hit, pause/resume và mức RAM/VRAM được báo riêng. [Benchmark](PHASE_1A_BENCHMARK_RESULTS.md)

## Hy-MT — điều kiện mở Phase 1B

Phase 1B đã qua gate chạy live và được triển khai opt-in. Dịch cảnh báo bốn cue giảm từ 4 xuống 1 load trên input cùng context capacity. A/B giữ prompt, thứ tự, settings và receipt theo cue. Daemon mặc định dùng TTL, còn lệnh unload chỉ dùng trong lease độc quyền. Kết quả Phase 1B để ngỏ chất lượng tên riêng và lợi ích của workload có `num_ctx` thay đổi. [Benchmark Q8_0 Phase 1B](PHASE_1B_BENCHMARK_RESULTS.md) · [Ownership](HYMT_SESSION_DESIGN.md)

Phase 1B.1 chốt giữ nguyên selector và dynamic context. Chỉ mở lại rollout khi có biện pháp giữ chất lượng tên, số, phủ định và nghĩa ở cả cold/warm với đúng model và prompt. Trên daemon chung, unset/`0` đưa warning về scope từng cue nhưng model vẫn có thể còn resident. Review riêng các cue nhạy cảm và đánh giá mọi candidate trong scratch. [Giới hạn rollback](PHASE_1B_1_REPORT.md#giới-hạn-rollback) · [Các phương án context](HYMT_CONTEXT_STRATEGY.md)

- **Files affected** gồm `providers.py`, `warning_resolution.py`, `project_edits.py`, `text_workflow.py`, `stages.py` và cụm test dịch. Một đợt dịch hoặc sửa theo request sở hữu scope model; một session bắt đầu khi có cue thiếu. Có thể tái sử dụng lookup trong scope nếu cùng model và digest. Release sớm trước bước cần VRAM, với ownership được xác minh trên daemon có thể còn phục vụ tác vụ khác.
- Identity gồm daemon endpoint/ownership, model/digest, prompt version, policy context, repeat penalty và GPU/CPU mode. Giữ Q8_0, từng prompt một cue và thứ tự ngữ cảnh hiện hành. Scope giữ model phải giữ nguyên từng commit và receipt. Không unload model dùng chung nếu không chứng minh quyền release.
- Cancel/exception đóng scope trong `finally` ở ranh giới response, giữ checkpoint đã commit và ngân sách retry theo cue. AUTO vẫn chọn backend theo provider. GPU ép buộc cần bằng chứng GPU từ `/api/ps`. CPU dùng policy hiện có và được đo riêng.
- Acceptance gồm một lần load tối đa cho đợt nhiều cue cùng identity khi model ban đầu lạnh, giảm lookup, metadata digest và prompt/context của từng request đúng, giữ invariant F13, output và tiến độ trước/sau pause/cancel. So median, p95 đủ mẫu, throughput, tok/s và GPU residency. Rollback về lookup và release theo lời gọi với cùng format receipt, kiểm tra phiên xử lý dở trước khi tắt cờ reuse.

## VieNeu

### Điều kiện mở Phase 1C

Đã đo ONNX CPU nhiều pass, trial thật được chọn và trial thật bị từ chối trên fixture khung chặt. Hai policy live giữ checkpoint và WAV. Bật thử `AIVD_VIENEU_SESSION_REUSE=1` với TTS đặt CPU. Bỏ biến hoặc đặt `0` quay về provider theo pass. D0 xác minh 128 WAV có sẵn, còn cold trên project dài và nghe độc lập cần thêm trước khi cân nhắc bật mặc định. [Benchmark](PHASE_1C_BENCHMARK_RESULTS.md) · [Thiết kế phiên](VIENEU_SESSION_DESIGN.md)

- Engine sở hữu một phiên tổng hợp giọng trong request khi cùng identity. Miss WAV mới kích hoạt init. Các pass kiểm tra WAV đã có giữ 0 init và 0 infer. [File thay đổi và phạm vi](PHASE_1C_IMPLEMENTATION_REPORT.md#file-thay-đổi)
- Identity gồm backend ONNX CPU thực, weight/version, voice catalog, voice và speed trong khóa WAV, normalization version và spoken-input receipt. Giữ khâu đo, kiểm tra trial và áp dụng outcome theo warning hiện có.
- Scope được đóng giữa các pha cần bộ nhớ và khi cancel/lỗi. Dọn WAV tạm của trial chưa commit, giữ WAV được áp dụng và history. Acceptance trên ONNX CPU với cùng quality gate, duration/WAV và hit/miss; giữ fallback AUTO hiện tại. CUDA TTS thuộc Phase 3.
- Phase 2 cần duyệt riêng. Trace D0 gợi ý xem xét lượt ghi voice journal khi cả 128 selected WAV đều hợp lệ, với test recovery và đầy đủ validation. [Backlog Phase 2](PHASE_1C_IMPLEMENTATION_REPORT.md#giới-hạn-và-đề-xuất-phase-2)
