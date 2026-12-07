import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dubbing import perf_trace


class PerfTraceTests(unittest.TestCase):
    def test_timed_preserves_return_and_exception_and_records_both_calls(self):
        @perf_trace.timed("operation")
        def operation(error=None):
            if error:
                raise error
            return 42

        error = ValueError("sentinel")
        with perf_trace.capture(perf_trace.Trace()) as trace:
            self.assertEqual(operation(), 42)
            with self.assertRaises(ValueError) as raised:
                operation(error)
            self.assertIs(raised.exception, error)
        self.assertEqual(trace.spans["operation"]["count"], 2)
        self.assertIsNone(perf_trace.current())

    def test_cli_trace_has_no_payload_and_does_not_change_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory).resolve()
            trace = data / "metrics.json"
            payload = json.dumps({"action": "list_jobs", "data_dir": str(data), "sentinel": "private-data"})
            env = dict(os.environ)
            env.pop("AIVD_PERF_TRACE", None)
            command = [sys.executable, "-B", "-m", "dubbing"]
            bare = subprocess.run(command, input=payload, text=True, capture_output=True, env=env, check=True)
            env["AIVD_PERF_TRACE"] = str(trace)
            traced = subprocess.run(command, input=payload, text=True, capture_output=True, env=env, check=True)
            self.assertEqual(traced.stdout, bare.stdout)
            saved = trace.read_text(encoding="utf-8")
            metrics = json.loads(saved)
            self.assertNotIn("private-data", saved)
            self.assertNotIn(str(data), saved)
            self.assertEqual(metrics["counters"]["cli.events.result"], 1)
            self.assertEqual(metrics["counters"]["cli.bytes.result"],
                             len(traced.stdout.replace("\n", os.linesep).encode("utf-8")))

    def test_trace_destination_is_contained_and_cannot_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory).resolve()
            self.assertIsNone(perf_trace.destination(str(data / ".." / "outside.json"), data))
            self.assertIsNone(perf_trace.destination("relative.json", data))
            existing = data / "existing.json"
            existing.write_bytes(b"preserve")
            with self.assertRaises(FileExistsError):
                perf_trace.write(perf_trace.Trace(), existing)
            self.assertEqual(existing.read_bytes(), b"preserve")
