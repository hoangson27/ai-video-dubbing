import type { ProcessingTiming } from './workflow'

const milliseconds = (value: unknown) => typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.min(value, Number.MAX_SAFE_INTEGER) : 0

export function formatProcessingDuration(value: number) {
  const seconds = Math.floor(milliseconds(value) / 1000)
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map((part) => String(part).padStart(2, '0')).join(':')
}

export function processingTime(timing: ProcessingTiming | undefined, active: boolean, nowMs = Date.now()) {
  const anchor = timing?.active_since
  const running = !!timing && active && timing.status === 'running' && typeof anchor === 'number' && Number.isFinite(anchor) && anchor > 0
  const delta = running ? milliseconds(nowMs - anchor * 1000) : 0
  return {
    totalMs: milliseconds(timing?.elapsed_ms) + delta,
    runMs: milliseconds(timing?.run_elapsed_ms) + delta,
    running,
    interrupted: !!timing?.interrupted || (!!timing && timing.status === 'running' && !active),
  }
}
