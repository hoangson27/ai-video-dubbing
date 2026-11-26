/** Feedback for the one active command; media previews have separate request IDs. */
export interface OperationFeedback {
  action: string
  target?: string
  label: string
}
