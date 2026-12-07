# Hy-MT Phase 1B.1 — Context của runner

## Luồng hiện tại và tín hiệu reload

`OllamaTranslator.translate()` xây context của từng cue repair từ tối đa hai cue mỗi phía. Nó ưu tiên bản dịch lân cận đủ điều kiện, dùng quy tắc chọn ngữ cảnh khác ngôn ngữ và cập nhật bản dịch đã biết theo thứ tự commit. `hy_mt.payload()` dành 512–2.048 token sinh, lấy số byte UTF-8 của prompt cộng mức dự trữ và 128 cho template, rồi chọn mức đủ chứa đầu tiên trong 2.048/4.096/8.192. Khi vượt mức trên, app báo lỗi trước HTTP. [Chọn context và thứ tự](../../engine/dubbing/providers.py#L768) · [Production payload](../../engine/dubbing/hy_mt.py#L61)

`Scheduler.getRunner` tra runner GGUF theo đường dẫn model và kiểm tra `needsReload`. Trên Ollama 0.40.16, `Runner` gồm `num_ctx`, `num_batch`, `num_gpu`, `main_gpu`, mmap, threads và draft predict. Điều kiện reload còn xét context shift, adapter, projector, ping và chuẩn hóa một số default auto. Vì vậy hai request có cùng digest và cùng session app vẫn có thể dùng hai launcher khác nhau. `num_predict` và seed của generation thuộc cấu hình sampling. Đổi các giá trị này qua app không phải giải pháp đã được duyệt. [Ollama scheduler v0.40.16](https://github.com/ollama/ollama/blob/v0.40.16/server/sched.go#L1323-L1372) · [Runner options v0.40.16](https://github.com/ollama/ollama/blob/v0.40.16/api/types.go#L548-L557)

Log mixed-20 cho thấy các lần chạy `-c 2048` và `-c 4096` theo lần đổi option. Phase 1B đã đo **20 → 17** lần load A/B. Ba lần được giữ lại đến từ ba request cùng cấu hình với tiền nhiệm. `size_vram`/`context_length` trong `/api/ps` đi cùng log `starting llama-server`, port, `n_ctx_slot`, `llama_kv_cache` và `server_run_i: model loaded`. Đếm `load_duration` theo API để báo chi phí, dùng log để đếm runner mới. [Mixed-20 A/B và log](../../.verification/phase1b1-hy-mt/policy/mixed-1-B/summary.json) · [Tổng hợp log](../../scripts/summarize-phase1b1.py#L25)

Canary giữ `num_ctx=2048`, cùng prompt và tham số sinh, thay `num_batch` qua năm request theo chuỗi mặc định/mặc định/128/128/mặc định. Log ghi **ba lần load** ở ba runner port, với `-b 512 → 128 → 512`. Điều này xác nhận trực tiếp `num_batch` cũng có thể đổi runner. [Canary và tùy chọn từng request](../../.verification/phase1b1-hy-mt/runner/runner-option-canary.json) · [Lệnh khởi chạy runner](../../.verification/phase1b1-hy-mt/runner/runner-option-canary.log)

## Các phương án đã đối chiếu

| Phương án | Cách thử | Quyết định |
|---|---|---|
| A · dynamic theo cue | Giữ production builder, đo A cold per cue, B opt-in và D mặc định | **Giữ**. Tôn trọng context, glossary, budget và thứ tự. Reload vẫn xảy ra khi cấu hình đổi. |
| B · cố định 2.048 | Full workflow trên 4 cue có bound ≤ 2.048. Với mixed-20, chỉ replay prompt đóng băng có đủ headroom đã xác minh | **Không rollout**. Số token quan sát được sau khi đã render không bảo đảm toàn bộ các prompt tương lai. |
| C · cố định 4.096 | Chỉ override `num_ctx` trong harness, reject nếu thấp hơn cỡ builder yêu cầu | **FAIL chất lượng**. Trong lượt đầu, cue 9 chèn thêm câu về máy bơm và Van A từ context. A của lượt này không chèn vào cue 9. |
| D · cố định 8.192 | Cùng ràng buộc với C và đo VRAM | **FAIL chất lượng**. Lỗi chèn câu tương tự C. KV allocation cao hơn thử nghiệm 4.096. |
| E · adaptive theo đợt | Bắt đầu 2.048, tăng đến cỡ builder của cue hiện tại khi cần và giữ cỡ lớn nhất trong đợt | **FAIL chất lượng**. Cũng chèn nội dung ngoài nguồn tại cue 9. Qua builder cho từng cue nên luôn giữ ngân sách mà builder yêu cầu. |
| F · chỉ reuse giữa cấu hình runner tương thích | Đường dynamic B đã để scheduler giữ runner giữa hai request tương thích và reload khi đổi cấu hình. Không đổi nhóm hay thứ tự cue | **Giữ hành vi scheduler hiện tại**. Tách app scope riêng tại biên không tăng thêm số lần reuse và không reset cache trên shared daemon. |

Các lỗi đã có trong A của mixed-20 gồm “Bác sĩ Lý” ở cue 9/17 và chèn câu lân cận ở cue 17. C/CE có thêm lỗi chèn nội dung tại **cue 9**. C4/C8 có lượt sửa được tên và phần thừa tại cue 17, nhưng lỗi ở cue 9 vẫn chặn adoption. Candidate thay đúng `num_ctx` tại call boundary và giữ thứ tự. Output từ cue trước tiếp tục đi vào context của cue sau, vì vậy benchmark đánh giá hiệu ứng toàn đợt. [A](../../.verification/phase1b1-hy-mt/policy/mixed-1-A/summary.json) · [C4](../../.verification/phase1b1-hy-mt/policy/mixed-1-C4/summary.json) · [C8](../../.verification/phase1b1-hy-mt/policy/mixed-1-C8/summary.json) · [CE](../../.verification/phase1b1-hy-mt/policy/mixed-1-CE/summary.json)

Một lượt replay chỉ dùng 20 prompt đã capture ở A, giữ nguyên từng message, generation budget và thứ tự, chỉ đặt cỡ 2.048. Prompt cộng budget lớn nhất **860 token**, còn dư sau template reserve 128. Log ghi một load, không truncate prompt hoặc dừng do length. Cue 9 vẫn chèn câu về máy bơm và Van A, kể cả khi output các cue trước không được đưa vào prompt mới. Wall **47,697 s** cho các HTTP call của replay, bỏ qua chi phí và commit của app. Bài này cô lập phần prompt động, không suy rộng khả năng fit cho dự án thật. [Replay 2.048](../../.verification/phase1b1-hy-mt/runner/fixed-2048-frozen-replay.json) · [Guard fit](../../scripts/benchmark-phase1b1.py#L140)

## Quyết định và điều kiện mở lại

**Giữ dynamic theo cue trong production.** Bản dịch trước có thể thay đổi phần context của cue sau. Một cỡ session cố định trong tương lai cần tính trên prompt đã tạo ở từng cue, cộng template và budget thực tế, cùng bước kiểm tra trên profile/glossary dài. Cần thử OOM và headroom với nhiều mức tải nền, và xác minh chất lượng khi giữ runner. Bất kỳ phương án dự báo nào từ cue dài nhất hoặc số byte trước khi có bản dịch lân cận chỉ là ước tính. Nếu không xác minh được cỡ chứa, giữ mức builder yêu cầu và để scheduler đổi runner đúng thứ tự. [Giới hạn hiện tại](../../engine/dubbing/hy_mt.py#L61) · [Kết quả Phase 1B.1](PHASE_1B_1_BENCHMARK_RESULTS.md)
