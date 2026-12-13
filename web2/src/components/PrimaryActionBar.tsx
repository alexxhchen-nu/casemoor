import type { ReactNode } from 'react'
import { ACTION_LABEL, FLOW_ACTIONS, primaryAction } from './primaryAction'
import type { FlowAction, FlowState } from './primaryAction'

const HINT: Readonly<Record<FlowState, string>> = {
  idle: 'Prepare a request to review exactly what would be sent.',
  request_prepared: 'Approving this request only allows sending it. It is not clinical approval.',
  request_approved: 'The approved request can be sent once. The result arrives as an unsaved draft.',
  sent_unsaved_draft: 'Review the draft, then save it as a section. Saving is not approval.',
  saved_unapproved: 'Approve the section after checking each statement against its source.',
  approved: 'This section is approved. Prepare a new request to draft it again.',
}

interface PrimaryActionBarProps {
  state: FlowState
  onAction: (action: FlowAction) => void
  // Optional extra row (reviewer field, outcome text). Never holds another primary button.
  children?: ReactNode
}

// Exactly one action is enabled and styled primary; the rest are disabled secondary.
export function PrimaryActionBar({ state, onAction, children }: PrimaryActionBarProps) {
  const primary = primaryAction(state)
  return (
    <section className="primary-action-bar" aria-label="Next step" data-testid="primary-action-bar" data-flow-state={state}>
      <div className="primary-action-buttons">
        {FLOW_ACTIONS.map((action) => {
          const isPrimary = action === primary
          return (
            <button
              key={action}
              type="button"
              className={isPrimary ? 'primary-button' : 'secondary-button'}
              data-action={action}
              disabled={!isPrimary}
              onClick={() => {
                onAction(action)
              }}
            >
              {ACTION_LABEL[action]}
            </button>
          )
        })}
      </div>
      <p className="primary-action-hint">{HINT[state]}</p>
      {children}
    </section>
  )
}
