# Schema đo hiệu năng Phase 0 đến Phase 2B

## Bật và phân lập

`AIVD_PERF_TRACE` là biến môi trường **chỉ dành cho benchmark CLI**. Giá trị là đường dẫn tuyệt đối đến tệp JSON mới trong `data_dir` của request. Harness tạo scratch root riêng. Không có thiết lập UI hoặc thay đổi JSONL contract. Tệp trace được mở độc quyền, không ghi đè. Lỗi ghi trace không thay đổi kết quả engine. Trace ghi cuối request, vì vậy hard kill có thể mất trace; không ảnh hưởng đến checkpoint của project.

Trace chỉ chứa tên metric cố định và số. Không ghi cue text, prompt, reference audio, payload event, đường dẫn nguồn hoặc thông báo lỗi nội dung vào trace. Harness đọc stdout CLI ở RAM, ghi bytes/count/wall time và tệp đo, không lưu JSONL sản xuất vào trace. `summary.json` bổ sung metadata và digest để đối chiếu benchmark riêng. [perf_trace.py](../../engine/dubbing/perf_trace.py) · [__main__.py](../../engine/dubbing/__main__.py) · [Harness](../../scripts/benchmark-phase0.py)

## Cấu trúc

```json
{
  "version": 1,
  "spans": {
    "stage.translate": {"count": 1, "total_ns": 20, "max_ns": 20}
  },
  "counters": {
    "cli.events.project": 1,
    "cli.bytes.project": 320
  },
  "markers_ns": {"cli.module_entered": 100, "cli.request_finished": 140}
}
```

Các số trên chỉ minh họa cấu trúc. Span là thời gian monotonic, inclusive và có thể lồng. Không cộng span con với span cha để lấy E2E. Count của span gồm lần gọi báo lỗi. Counter đầu ra như `tts.generated_wav` chỉ tăng sau khi sinh WAV thành công. Một metric không xuất hiện có nghĩa đường đó không chạy hoặc không có phép đo. Marker là mốc monotonic của cùng Windows host, dùng đối chiếu sampler và process launch. Marker ASR sau trả về chỉ cho biết đã rời lời gọi, không chứng minh đã trả VRAM.

| Nhóm | Metric ghi thực tế | Cách đọc hoặc giới hạn |
|---|---|---|
| CLI và resource | `cli.dispatch`, `cli.json_encode`, `cli.stdout_write`, `cli.events.*`, `cli.bytes.*`, `cli.python_peak_working_set_bytes`. Harness đo launch đến module, wall/parse và mẫu GPU toàn thiết bị | Số UTF-8 gồm newline và chính byte gửi từ Python. Parse là harness parse, không phải Tauri/WebView. Working set là Python con, không cộng RSS của Ollama/FFmpeg. Lấy mẫu GPU mỗi giây có thể bỏ qua đỉnh ngắn và bao gồm tải nền. |
| Nguồn và stage | `source.prepare`, `stage.probe/extract/transcribe/translate/synthesize/align/mux` | Stage span đo thân step đã chạy, không gồm toàn bộ orchestration, preflight hoặc check cache ở ranh giới. Source span đo hàm chuẩn bị nguồn hiện có, có thể gồm lần gọi no-op khi nguồn đã sẵn sàng. E2E lấy từ harness hoặc từ UI sau này. |
| ASR | `asr.weights_check`, `asr.model_load`, `asr.prepare_and_decode`, `asr.inference_and_segments`, `asr.temp_audio_io`, `asr.source_repair`, `asr.backend.*`, marker load/end | SDK call chuẩn bị gồm decode, VAD và có thể language detect. Vòng iterator gồm inference lazy và dựng cue. Đây là ranh giới đo được với adapter hiện tại. Decode thuần và inference CUDA kernel thuần chưa tách. Mẫu GPU gần marker chỉ là quan sát thiết bị. |
| Dịch | `translation.chat_http`, `translation.metadata`, `translation.residency`, `translation.generate_http`, encode/decode JSON HTTP, validate/apply, commit callback, persist artifacts/responses, `ollama.*` | Server metrics lấy từ reply hợp lệ, ns cho `*_duration`, token cho `*_count`. Tok/s là tổng `eval_count × 10^9 / eval_duration`. `/api/ps` chỉ đo nếu code gọi theo policy đang dùng. Wall HTTP còn gồm I/O, nên không đồng nghĩa tổng server timing. |
| TTS | `tts.initialize`, `tts.load_cpu`, `tts.provider_request`, `tts.text_preprocess`, `tts.inference`, `tts.wav_write`, `tts.preflight`, `tts.cache_validation`, WAV mới/reuse và frames của các pass | Thời gian `load_cpu` có thể lồng `initialize`. RTF inference chia cho giây WAV mới theo 48 kHz. RTF pass chia thời gian pass cho tổng giây WAV mỗi cue trong pass; một lượt fit có thể có nhiều pass và đếm lại audio dùng lại. |
| Alignment | `align.warning_collection`, `align.full_plan`, `align.pass`, `align.trial_wav_reused`, `warnings.attempt.*`, `warnings.translation_retry`, `audio.measurement`, hit/miss, chuẩn bị elastic graph/captions | Một execution `build_plan` có thể gồm nhiều candidate schedule. Attempt đã lưu trước inference có thể chỉ phản ánh bắt đầu, không phải kết quả. Frame mapping graph/captions là chi phí dựng, còn filter runtime nằm trong FFmpeg. |
| Lưu và xuất | `store.manifest_save`, `store.json_encode`, `store.json_write`, bytes attempted, voice journal append, project view, `export.ffmpeg.copy/libx264`, `export.encoder.*`, `export.validate`, `export.container_fallback` | Bytes attempted không phải đĩa vật lý và có thể đếm lần ghi lỗi. FFmpeg xử lý filter audio/hình, encode/copy và mux trong một tiến trình. Span combined có số thực, thời gian từng filter và mux độc lập cần benchmark khác. |

Truyền trace ra file riêng giữ stdout hiện tại. Một trace nhỏ tích lũy count, total và max thay vì ghi từng cue. Các fence về ổn định đầu ra được xác minh trong [report hồi quy](REGRESSION_TEST_REPORT.md).

## Metric Whisper bổ sung ở Phase 1A

Các metric bên dưới mở rộng bộ tên trong tài liệu trace `version: 1`. `asr.model_load` giữ duration và count constructor, kể cả lần thất bại. Các count thành công cũ `asr.backend.*` tiếp tục đếm model đã nạp theo device và compute type.

| Metric | Kiểu | Semantics |
|---|---|---|
| `asr.model_constructor`, `asr.model_load_failed` | Counter | Tăng trước constructor và khi constructor phát sinh exception tương ứng. Cache hit và cancel trước constructor tạo 0 load. [`WhisperSession.model_for:274`](../../engine/dubbing/providers.py#L274) |
| `asr.effective.<device>.<compute_type>` | Counter | Một lượt provider nhận model cho `recognize`. Một lượt có thể xử lý nhiều chunk. `asr.prepare_and_decode.count` đếm các lời gọi SDK theo chunk hoặc window. [`providers._transcribe:312`](../../engine/dubbing/providers.py#L312) |
| `asr.session_reuse`, `asr.session_close`, `asr.cuda_fallback` | Counter | Tái sử dụng model tương thích qua lời gọi provider. Close được đếm một lần cho phiên đã từng có model. Fallback được đếm tại quyết định dùng CPU, các cửa sổ giữ CPU cùng phiên dùng lại quyết định đó. [`WhisperSession:214`](../../engine/dubbing/providers.py#L214) · [`providers._transcribe:392`](../../engine/dubbing/providers.py#L392) |
| `asr.model_release`, `asr.last_model_release_end`, `asr.model_release_error`, `asr.iterator_close_error` | Span, marker, counter lỗi | Một lần model được tách ra khỏi phiên, mốc kết thúc cố gắng release và lỗi trong cleanup. Đối chiếu VRAM qua sampler độc lập. [`WhisperSession.release_model:255`](../../engine/dubbing/providers.py#L255) · [`closing_segments:21`](../../engine/dubbing/asr_chunks.py#L21) |
| `asr.stage_cache_hit`, `asr.transcript_cache_hit`, `asr.transcript_cache_miss`, `asr.checkpoint_hit`, `asr.checkpoint_resume`, `asr.repair_receipt_hit`, `asr.repair_receipt_miss` | Counter | Cache stage hợp lệ, cache transcript, checkpoint đầy đủ/dở, receipt nhận dạng chi tiết. Miss ở tầng transcript vẫn có thể dùng checkpoint đầy đủ và có 0 load. [`StageRunner.run_one:251`](../../engine/dubbing/stages.py#L251) · [`StageRunner.stage_transcribe:361`](../../engine/dubbing/stages.py#L361) · [`providers._transcribe:312`](../../engine/dubbing/providers.py#L312) · [`repair_source_warnings:321`](../../engine/dubbing/source_repair.py#L321) |

`benchmark.request_start`, `benchmark.request_end` và `benchmark.translation_boundary` do harness Phase 1A ghi để phân loại mẫu GPU và đối chiếu handoff. [Benchmark `worker:33`](../../scripts/benchmark-phase1a.py#L33)

## Metric phiên Hy-MT Phase 1B

Khung JSON giữ `version: 1`. `translation.metadata` tiếp tục đếm `/api/tags`, `translation.residency` đếm `/api/ps`, `translation.other_http` bao gồm `/api/version`. `ollama.load_duration` do API trả về gồm chi phí scheduler/lookup. Số lượt model load thật trong benchmark lấy từ nhật ký runner trên daemon riêng. [`ollama_request:491`](../../engine/dubbing/providers.py#L491) · [`benchmark-phase1b.worker:72`](../../scripts/benchmark-phase1b.py#L72)

| Metric | Cách đọc |
|---|---|
| `translation.cached_cues`, `translation.pending_cues` | Số cue trong tập yêu cầu đã có kết quả và chưa có kết quả trước vòng chat. [`OllamaTranslator.translate`](../../engine/dubbing/providers.py#L708) |
| `translation.session_metadata_hit`, `translation.session_reuse` | Metadata đã xác minh được dùng lại trong scope. Reuse đếm lượt chat sau lượt đầu của phiên; runner có thể nạp lại nếu option hoặc residency thay đổi. [`TranslationSession.identity:120`](../../engine/dubbing/ollama_session.py#L120) · [`before_chat:140`](../../engine/dubbing/ollama_session.py#L140) |
| `translation.session_effective.gpu/cpu`, `translation.session_invalidated` | Lượt response qua kiểm tra runtime thực theo `size_vram`; `.gpu` gồm offload một phần. Invalidated đếm phát hiện thay đổi binding hoặc không chứng minh được model mong đợi. [`TranslationSession.verify_response`](../../engine/dubbing/ollama_session.py#L169) |
| `translation.session_unload`, `translation.session_close`, `translation.session_release_error`, `translation.last_session_close` | Lượt yêu cầu unload có quyền, lượt close phiên đã chat, lỗi cleanup, và mốc hoàn tất cleanup cục bộ. Đối chiếu từng HTTP với trạng thái model và mẫu VRAM khi cần kết luận trạng thái tài nguyên. [`TranslationSession.close`](../../engine/dubbing/ollama_session.py#L190) |

Harness Phase 1B đo serialization event và byte UTF-8 trong tiến trình benchmark, ghi độ trễ chat, mốc commit đầu/cuối, hash payload tổng hợp, trạng thái model trước/sau và VRAM toàn thiết bị. Working set là Python worker; VRAM có tải nền. [Benchmark Phase 1B](PHASE_1B_BENCHMARK_RESULTS.md)

## Metric phiên VieNeu CPU Phase 1C

Trace JSON giữ `version: 1`. Ba counter và một marker thêm dưới prefix `tts` khi scope CPU bật. Chúng chỉ mô tả vòng đời cục bộ. Số nạp SDK, actual infer, cache và WAV đã chọn vẫn đọc từ các span/counter hiện có. [Session](../../engine/dubbing/vieneu_session.py#L58)

| Metric | Cách đọc |
|---|---|
| `tts.session_reuse` | Lượt synthesize qua một provider tương thích đã có trong scope. Đếm lúc bắt đầu gọi provider, kể cả nếu lần gọi lỗi. |
| `tts.session_release` | Một provider thực tế được tách khỏi scope khi kết thúc, đổi binding hoặc lỗi. |
| `tts.session_release_error` | Lỗi từ provider close. Lỗi xử lý ban đầu vẫn được bảo toàn. |
| `tts.last_session_release` | Mốc monotonic khi cleanup gần nhất kết thúc, đối chiếu với working set và sampler tài nguyên. |

## Metric Voice Journal Phase 2A

Giữ `version: 1`. Trace lưu aggregate count, total và max cho các span, cùng counter số. Ký hiệu phân loại theo ordinal và tên field được lưu riêng trong summary benchmark khi bật `--classify`. [Trace JSON](../../engine/dubbing/perf_trace.py) · [Benchmark](../../scripts/benchmark-phase2a.py#L110)

| Metric | Ý nghĩa |
|---|---|
| `store.voice_journal_append` | Span inclusive của `Jobs.save_segment_progress()`, gồm convert path, encode, open, tail/write, flush, fsync, close và compaction khi có. `count` gồm lần gọi lỗi. [`save_segment_progress:315`](../../engine/dubbing/jobs.py#L315) |
| `store.voice_journal_encode`, `store.voice_journal_open`, `store.voice_journal_write` | Mã hóa record, mở tệp, xử lý tail và gọi write. Đây là các phần của append. [`jobs.py:327`](../../engine/dubbing/jobs.py#L327) |
| `store.voice_journal_bytes_attempted`, `store.voice_journal_bytes_written`, `store.voice_journal_committed` | Logical bytes chuẩn bị ghi trước open, byte count do buffered `write()` trả về, và số record hoàn thành cả flush/fsync/close. Một write có thể báo byte trước lỗi flush. Partial write ném exception có thể làm số bytes thực tế ghi dở lớn hơn `bytes_written`. [`jobs.py:334`](../../engine/dubbing/jobs.py#L334) |
| `store.voice_journal_flush`, `store.voice_journal_fsync` | Span count/time cho các lần gọi flush/fsync tường minh. Count bao gồm lần lỗi. Flush khi đóng stream không nằm trong span flush tường minh. [`jobs.py:354`](../../engine/dubbing/jobs.py#L354) |
| `store.voice_journal_compact`, `store.voice_journal_replay` | Compaction ở ngưỡng cũ, lồng manifest save và append. Replay gồm kiểm sự tồn tại của journal và xử lý record nếu có. [`jobs.py:362`](../../engine/dubbing/jobs.py#L362) · [`_replay_voice:413`](../../engine/dubbing/jobs.py#L413) |
| `store.manifest_sharing_denial`, `store.manifest_sharing_wait` | Số lần atomic replace gặp Windows denial thuộc nhóm retry, gồm lỗi cuối. Span wait chỉ bao gồm thời gian ngủ của lượt thật sự retry. [`write_json:54`](../../engine/dubbing/jobs.py#L54) |
| `store.voice_validation_snapshot`, `store.voice_checkpoint_compare`, `store.voice_journal_noop` | Thời gian đọc/kiểm chứng cứ snapshot, thời gian so từng cue và số append được bỏ. Bước so chỉ chạy ở nhánh selected WAV đã hợp lệ và có chứng cứ. [`voice_validation_snapshot:366`](../../engine/dubbing/jobs.py#L366) · [`voice_checkpoint_matches:400`](../../engine/dubbing/jobs.py#L400) · [Skip](../../engine/dubbing/stages.py#L703) |

Các byte trên là logical bytes ở lớp Python. Span `store.voice_journal_compact` và `store.manifest_save` có phần thời gian chồng với `store.voice_journal_append`. Không cộng các span lồng khi báo thời gian request.

## Metric preview Phase 2B

Trace vẫn là `version: 1`. `align.full_plan` đo actual planner execution của mọi caller. `align.preview_plan_request` chỉ đếm đường chiếu receipt dùng cho preview, gồm cả rollback và ngoài scope. Projection/cache spans nằm trong `store.project_view` hoặc warning collection khi gọi ở trong warning. [Planner](../../engine/dubbing/speech_timing.py#L240) · [Preview](../../engine/dubbing/speech_timing.py#L350)

| Metric | Semantics |
|---|---|
| `align.preview_plan_hit/miss` | Lượt tra preview memo cho project/cue count đủ điều kiện. Miss xảy ra trước lời gọi reference nên gồm lần lỗi. |
| `align.preview_plan_key/copy` | Xây identity và codec bản sao riêng, gồm serialize/kiểm round-trip khi tạo entry. |
| `align.preview_plan_entries_peak/cues_peak/chars_peak` | Số entry, số cue và số ký tự snapshot cache lớn nhất quan sát được trong trace. Ký tự là kích cỡ logic. |
| `view.speech_cache_hit/miss/bypass` | Cue assessment trả từ cache, cần tính lại hoặc dùng reference ngay khi خارج điều kiện. |
| `view.speech_cache_key/copy`, `view.speech_cache_entries_peak` | Key và copy assessment, cùng số entry theo cue lớn nhất. [Speech memo](../../engine/dubbing/projection_reuse.py#L45) |

Harness có lớp đo bổ sung `view.speech_projection` và `profile.*`. Trace chi tiết planner trong scratch gồm call site, digest của input/output, số cue, duration, revision và ordinal candidate. Chỉ lưu digest và metadata phép đo của fixture. Tên nhóm measurement trong profiler phân biệt hit, lần đi vào nhánh scan và lỗi stat. [Profiler](../../scripts/benchmark-phase2b.py#L25)

## Số đo riêng của harness Phase 3A

Production giữ schema trace v1. JSON benchmark lưu `config`, argv FFmpeg chạy thật, hash graph/ASS, `wall_s`, `ffmpeg_s`, `progress`, `exit_code`, peak working set FFmpeg và CPU time của child. Cột GPU mẫu là VRAM used/free, GPU utilization, encoder utilization và decoder utilization của thiết bị. Python peak và span validate vẫn lấy trace v1. GPU/RAM sampled peak có thể bỏ lỡ đỉnh ngắn. [Sampler](../../scripts/benchmark-phase3a.py#L115) · [Process timing](../../scripts/benchmark-phase3a.py#L136)

Harness thay argv ở process boundary. Với NVENC, tên span production có thể vẫn mang `libx264`, là nhánh encoder của code production trước hook. Phân nhóm kết quả A/B theo `config` và argv đã thực thi. `ffmpeg_s` đo toàn child process dài, gồm decode, graph, audio, encode và mux. Graph-null và raw-frame throughput là các lượt chẩn đoán độc lập. [Benchmark và phương pháp](PHASE_3A_BENCHMARK_RESULTS.md)
