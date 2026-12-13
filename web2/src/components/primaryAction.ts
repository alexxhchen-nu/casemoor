// Flow state -> the single enabled primary action (DESIGN.md section 1:
// Approve request -> Send once -> Save section -> Approve section).
export type FlowState =
  | 'idle'
  | 'request_prepared'
  | 'request_approved'
  | 'sent_unsaved_draft'
  | 'saved_unapproved'
  | 'approved'

export type FlowAction =
  | 'prepare_request'
  | 'approve_request'
  | 'send_once'
  | 'save_section'
  | 'approve_section'

export const FLOW_STATES: readonly FlowState[] = [
  'idle',
  'request_prepared',
  'request_approved',
  'sent_unsaved_draft',
  'saved_unapproved',
  'approved',
]

export const FLOW_ACTIONS: readonly FlowAction[] = [
  'prepare_request',
  'approve_request',
  'send_once',
  'save_section',
  'approve_section',
]

export const ACTION_LABEL: Readonly<Record<FlowAction, string>> = {
  prepare_request: 'Prepare request',
  approve_request: 'Approve request',
  send_once: 'Send once',
  save_section: 'Save section',
  approve_section: 'Approve section',
}

// idle and approved have no pending step, so the next primary action starts a
// new request. Every state therefore has exactly one primary action.
const PRIMARY: Readonly<Record<FlowState, FlowAction>> = {
  idle: 'prepare_request',
  request_prepared: 'approve_request',
  request_approved: 'send_once',
  sent_unsaved_draft: 'save_section',
  saved_unapproved: 'approve_section',
  approved: 'prepare_request',
}

export function primaryAction(state: FlowState): FlowAction {
  return PRIMARY[state]
}
