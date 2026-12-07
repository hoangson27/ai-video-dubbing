# Phase 0.1 — Sửa F13 và hoàn thiện baseline

Ngày 06/12/2026. Base commit `20b95c84659e60bc65bb4890e35e3f47828e882a`. Bản sửa giữ hướng B — Targeted Optimization. Mọi phép đo mới sử dụng `.verification`; code chuẩn bị nguồn và xóa phụ đề đầu vào giữ nguyên.

| Hạng mục | Kết quả |
|---|---|
| Correctness | Hai test F13 đã PASS dưới dạng test thường. Warning, bulk và source window có guard trước inference và trước commit. Take và lịch sử được giữ khi automatic gặp xung đột. |
| Whisper | Ba cửa sổ nhận dạng thật, ba lần khởi tạo model, ba kết quả sửa giữ ID và receipt từ vựng/mốc từ. |
| Hy-MT | Đo thành công cold, warm, main và warning multi-cue với Q8_0 thật sau khi lệnh benchmark được cấp quyền loopback riêng. Daemon và weight store của lượt đo được cô lập. |
| VieNeu | Đo một pass ba cue, trial thật, reuse WAV đã chọn, hit cache dùng chung và thêm một cue mới. Nội dung rút gọn được cố định để đo ONNX trực tiếp. |
| NVENC | Case và lệnh đã chuẩn bị theo binary FFmpeg hiện có. A/B encoder và output validation riêng NVENC thuộc Phase 3. |

## Thay đổi và kiểm tra

- **Production** gồm `project_edits.py`, `warning_resolution.py`, `text_workflow.py`, `source_repair.py`, `stages.py`. F13-A đến từ việc auto warning dùng cùng hành động thay bản dịch với thao tác người dùng. F13-B đến từ mapping 1:1 bỏ qua bảo vệ source manual đã có ở resegment. [Nguyên nhân, before/after và phạm vi ghi](F13_FIX_REPORT.md)
- **Tests** gồm `test_phase0_integrity.py`, `test_source_repair.py`, `test_warning_resolution.py`. Python 533 PASS trên 538 test, 5 SKIPPED, 0 FAIL và 0 expected failures. Suite bao gồm trace parity, cache/receipt, edit, recovery và các test kiểm tra output. Frontend Node đạt 241/241. Lượt D1 sau bản sửa cho 3.600 packet hình khớp giữa nguồn và hai lần xuất. SHA-256 manifest dự án thật khớp trước/sau. [Kết quả hồi quy](REGRESSION_TEST_REPORT.md) · [Packet validation](../../.verification/p0-d1-cffhmrf6/packet-validation.json)
- **Đo đạc** mở rộng [benchmark-phase0.py](../../scripts/benchmark-phase0.py) và dùng trace Phase 0. Các marker/bộ đếm riêng của harness chỉ nằm trong kết quả benchmark. Model provider, prompt, quantization, chuẩn bị nguồn, IPC, dependency, đường export và cấu hình production dùng logic hiện hành. [Số liệu raw và lệnh tái lập](BASELINE_RESULTS.md#baseline-bổ-sung-phase-01)

## Hạn chế và readiness

- Hy-MT có 8 chat main và 4 chat repair, đủ báo median mô tả; p95, corpus dịch dài và A/B chưa đo. Daemon benchmark dừng sau khi thu kết quả; sandbox thông thường vẫn chặn socket loopback bằng `WinError 10013`.
- Ba phép đo model đầu chạy gần nhau, có giai đoạn chồng tải máy. Thời gian load và VRAM toàn thiết bị đại diện cho điều kiện lúc lấy mẫu; số lần khởi tạo, lượt cache và số request dựa trên trace/log riêng. Các quyết định rollout cần lượt lặp tuần tự với fixture dài và tách tải nền.
- **GO Whisper** cho phiên giới hạn theo request sau khi được duyệt. **CONDITIONAL GO Hy-MT** và **CONDITIONAL GO VieNeu** với các điều kiện riêng. Dừng ở Phase 0.1. [Readiness theo provider](PHASE_1_READINESS.md)
