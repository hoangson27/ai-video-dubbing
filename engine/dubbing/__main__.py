import json
import os
import sys
import traceback
from pathlib import Path
from time import perf_counter_ns

_module_entered_ns = perf_counter_ns()

from . import perf_trace
from .jobs import exclusive
from .pipeline import Cancelled, Engine, describe


def main():
    # Reserve stdout for JSON Lines even if an ML library writes native diagnostics.
    stream = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    def emit(event):
        trace = perf_trace.current()
        if trace is None:
            stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            return
        with perf_trace.span("cli.json_encode"):
            line = json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n"
        kind = event["type"]
        trace.counters[f"cli.events.{kind}"] += 1
        trace.counters[f"cli.bytes.{kind}"] += len(line.encode("utf-8")) + len(os.linesep) - 1
        with perf_trace.span("cli.stdout_write"):
            stream.write(line)

    cancel_path = None
    pause_path = None
    trace_session = None
    trace = None
    trace_path = None
    try:
        request = json.load(sys.stdin)
        data_dir = Path(request["data_dir"])
        if not data_dir.is_absolute():
            raise ValueError("Thiếu đường dẫn tuyệt đối tới dữ liệu ứng dụng.")
        data_dir = data_dir.resolve()
        requested_trace = os.environ.get("AIVD_PERF_TRACE")
        if requested_trace:
            try:
                trace_path = perf_trace.destination(requested_trace, data_dir)
            except (OSError, RuntimeError, ValueError):
                trace_path = None
            if trace_path is not None:
                trace = perf_trace.Trace()
                trace.markers["cli.module_entered"] = _module_entered_ns
                trace_session = perf_trace.capture(trace)
                trace_session.__enter__()
                perf_trace.mark("cli.request_read")
        if request.get("cancel_path"):
            marker = Path(request["cancel_path"])
            if marker.is_absolute() and marker.parent.resolve() == data_dir / "cancel":
                cancel_path = marker
        if request.get("pause_path"):
            marker = Path(request["pause_path"])
            if marker.is_absolute() and marker.parent.resolve() == data_dir / "cancel" and marker.suffix == ".pause":
                pause_path = marker
            else:
                raise ValueError("Đường dẫn yêu cầu tạm dừng không hợp lệ.")
        request["pause_path"] = str(pause_path) if pause_path else None
        with exclusive(data_dir):
            engine = Engine(data_dir, request.get("settings") or {}, cancel_path, emit)
            engine.pause_path = pause_path
            with perf_trace.span("cli.dispatch"):
                result = engine.dispatch(request)
            emit({"type": "result", "data": result})
        return 0
    except Exception as error:
        if not isinstance(error, Cancelled):
            traceback.print_exc(file=sys.stderr)
        emit({"type": "error", "message": describe(error)})
        return 130 if isinstance(error, Cancelled) else 1
    finally:
        try:
            if cancel_path:
                cancel_path.unlink(missing_ok=True)
            if pause_path:
                pause_path.unlink(missing_ok=True)
            stream.close()
        finally:
            if trace_session is not None:
                perf_trace.mark("cli.request_finished")
                try:
                    try:
                        perf_trace.sample_process_peak()
                    except OSError:
                        pass
                    perf_trace.write(trace, trace_path)
                except OSError:
                    print("Performance trace could not be written.", file=sys.stderr)
                finally:
                    trace_session.__exit__(None, None, None)


if __name__ == "__main__":
    raise SystemExit(main())
