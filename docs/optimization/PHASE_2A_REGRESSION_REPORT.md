# Phase 2A — Hồi quy và durability

## Phạm vi

Fixture test dùng project tạm và WAV thật. Provider giả trong test cache miss kiểm số lời gọi inference và cho phép kiểm deterministic state. Suite có sẵn tiếp tục kiểm F13, Whisper, Hy-MT, VieNeu, FFmpeg và UI. Benchmark D0 dùng một snapshot dự án cũ được sao chép vào scratch. [Fixture và cache](../../engine/tests/test_voice_journal_noop.py#L20) · [Benchmark](PHASE_2A_BENCHMARK_RESULTS.md)

Đối chiếu lại 40 file Python trong snapshot Phase 1C có bản sửa FFmpeg. Chỉ `dubbing/jobs.py` và `dubbing/stages.py` khác ở runtime Phase 2A. SHA-256 hai manifest project thật được theo dõi đều khớp trước và sau. [Snapshot Python](../../.verification/phase2a-baseline-engine/snapshot.json) · [Kiểm source](../../.verification/phase2a-source-verification.log)

| Suite | Kết quả |
|---|---|
| Python toàn bộ với selector `1` | **PASS** · 587 PASS trên 592, 5 SKIPPED, 0 lỗi. Gồm 11 test Phase 2A mới, F13, Phase 1A/1B/1C và FFmpeg. [Python log](../../.verification/phase2a-python.log) |
| Skip của suite mặc định | **SKIPPED** · Hai live E2E thiếu fixture EN/ZH, ba ca link bị giới hạn theo host Windows. [Python log](../../.verification/phase2a-python.log) |
| Giao diện | **PASS** · 241/241, 0 lỗi. [UI log](../../.verification/phase2a-ui.log) |
| Controlled VieNeu ONNX CPU | **PASS** · Cùng trial rejected và accepted, giữ output SHA-256, reopen 0 inference. [Trial parity](../../.verification/phase2a-trial-parity.log) |

## Correctness gate

| Phạm vi | Bằng chứng |
|---|---|
| Warm full hit, hai lượt liên tiếp, reopen read-only, rollback | Đủ lượt kiểm WAV và progress theo cue. Sau reset selector, append theo cue và reopen cùng voice state. [Warm test](../../engine/tests/test_voice_journal_noop.py#L56) |
| Measurement, receipt, WAV cùng bytes nhưng take khác | Event được phát sau khi độc lập reopen thấy đúng selected path, measurement và counter. [Commit trước event](../../engine/tests/test_voice_journal_noop.py#L76) |
| Revision và checkpoint dở | Snapshot revision lệch hoặc thiếu tiến độ bắt buộc append. [Revision](../../engine/tests/test_voice_journal_noop.py#L103) |
| Missing, corrupt, tampered WAV | Chỉ cue hỏng cần sinh lại. Khi đã có delta đầu tiên, giữ append cho checkpoint. [Cache invalidation](../../engine/tests/test_voice_journal_noop.py#L114) |
| Voice, speed, spoken input, wrong receipt/key | Shared WAV sai identity bị loại, output key và spoken receipt mới khớp. [Cache identity](../../engine/tests/test_voice_journal_noop.py#L153) |
| Manual source, manual translation, confirmed take, history | Check F13 và compare voice journal. WAV và snapshot của confirmed manual giữ đúng bytes. [F13](../../engine/tests/test_phase0_integrity.py#L34) · [Manual take](../../engine/tests/test_voice_journal_noop.py#L137) |
| Accepted và rejected trial | Test VieNeu qua cả trial, kiểm lại đúng WAV đã đo của accepted take và reopen. ONNX CPU chạy lại cho cùng hai trial WAV và đầu ra theo SHA-256. Rejected WAV được dọn, accepted WAV giữ cùng đường dẫn khi mở lại. [Trial regression](../../engine/tests/test_vieneu_session.py#L120) · [Trial ONNX](../../.verification/phase2a-trial-selection.log) |
| D0 parity | 5/5 cặp A/B kiểm đủ 128 WAV, 0 inference, cùng byte WAV, key, receipt, progress cuối. Cue 93 có assessment key phụ thuộc receipt path được kiểm lại ở mỗi scratch. [Kết quả đối chiếu](../../.verification/phase2a-d0-parity.log) |

## Durability gate

| Tình huống | Kiểm thử và điều kiện kiểm |
|---|---|
| Crash trước append, sau write trước flush, sau fsync | Python worker riêng chạy dưới `exclusive()`, thoát bằng `os._exit()` ở các điểm đã chỉ định. Reopen kiểm snapshot cũ hoặc record đã commit theo cutpoint. [Worker exit](../../engine/tests/test_voice_journal_noop.py#L263) |
| Crash trong append, tail thiếu newline, disk full | Ghi nửa dòng rồi ném `ENOSPC`, replay giữ record trước và bỏ tail. Read-only reopen giữ bytes journal. Retry cắt tail trước khi ghi. Fsync failure giữ default append. [Tail và Windows lock](../../engine/tests/test_voice_journal_noop.py#L172) · [Fsync failure](../../engine/tests/test_voice_journal_noop.py#L223) |
| Duplicate, crash trước và sau atomic replace | Worker thật thoát trước/sau replace, reopen chỉ áp dụng generation phù hợp; journal cũ bị khóa không lấn snapshot mới. [Duplicate và worker](../../engine/tests/test_voice_journal_noop.py#L311) · [Generation lock](../../engine/tests/test_voice_journal.py#L53) |
| Snapshot write/retry failure, manifest permissions | Fault injection khi save, retry Windows và reader lock thật. Committed record còn đọc được khi save trước compaction thất bại. [Snapshot failure](../../engine/tests/test_voice_journal.py#L66) · [Persistence suite](../../engine/tests/test_persistence.py#L32) |
| Corrupt, foreign, path mismatch | Giữ từ chối record sai job/fields hoặc vượt project directory. [Malformed record](../../engine/tests/test_voice_journal.py#L78) |
| Pause/resume/cancel | Cùng tiến độ khi gracefully stop sau một cue. Resume từ checkpoint dở dùng append cũ. Cancel sau một cue skip vẫn có `completed=1` và đủ voice state khi reopen. [Pause/resume A/B/C](PHASE_2A_BENCHMARK_RESULTS.md) · [Cancel](../../engine/tests/test_voice_journal_noop.py#L238) |
| Rollback | B → C trên cùng scratch D0, giữ artifact và 128 selected cache hits. [Rollback trace](../../.verification/phase2a-voice-journal/compare/d0-128-1-B/summary.json) |

Một process exit khi đang kiểm các cue no-op có thể mở lại snapshot hoàn chỉnh của lượt đã lưu trước đó. Nếu đã có commit mới, replay dùng tiến độ của lượt đang chạy và mỗi cue tiếp theo vẫn cập nhật journal. Với mọi lượt pause/cancel được xử lý bình thường, snapshot cuối lưu chính tiến độ của lượt đó. Snapshot tiếp tục sử dụng atomic replace. Độ bền khi mất điện **NOT_RUN**. [Engine request](../../engine/dubbing/pipeline.py#L201) · [Checkpoint](../../engine/dubbing/stages.py#L703) · [Atomic replace](../../engine/dubbing/jobs.py#L34)
