import { useRef, useState } from 'react'
import type { FocusEvent, KeyboardEvent } from 'react'
import { StatusTag } from './StatusTag'
import type { Status } from './StatusTag'

export interface RailSection {
  id: string
  title: string
  status: Status
}

interface SectionRailProps {
  sections: readonly RailSection[]
  activeId: string
  onSelect: (id: string) => void
}

// Roving tabindex: one tab stop. Arrow keys / Home / End move focus only;
// Enter or Space (button click) selects the section.
export function SectionRail({ sections, activeId, onSelect }: SectionRailProps) {
  const [focusId, setFocusId] = useState<string | null>(null)
  const buttons = useRef<Record<string, HTMLButtonElement | null>>({})
  const approved = sections.filter((s) => s.status === 'approved').length
  const tabStop =
    sections.find((s) => s.id === focusId)?.id ??
    sections.find((s) => s.id === activeId)?.id ??
    sections[0]?.id

  const moveTo = (index: number) => {
    const target = sections[(index + sections.length) % sections.length]
    if (!target) return
    setFocusId(target.id)
    buttons.current[target.id]?.focus()
  }

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    switch (event.key) {
      case 'ArrowDown':
      case 'ArrowRight':
        event.preventDefault()
        moveTo(index + 1)
        break
      case 'ArrowUp':
      case 'ArrowLeft':
        event.preventDefault()
        moveTo(index - 1)
        break
      case 'Home':
        event.preventDefault()
        moveTo(0)
        break
      case 'End':
        event.preventDefault()
        moveTo(sections.length - 1)
        break
      default:
    }
  }

  const onBlur = (event: FocusEvent<HTMLOListElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget)) setFocusId(null)
  }

  return (
    <nav className="section-rail" aria-label="Report sections" data-region="rail">
      <h2 className="rail-heading">Sections</h2>
      <p className="rail-count" data-testid="approval-count">
        {approved} of {sections.length} approved
      </p>
      <ol className="rail-list" onBlur={onBlur}>
        {sections.map((section, index) => (
          <li key={section.id} className="rail-entry">
            <button
              ref={(node) => {
                buttons.current[section.id] = node
              }}
              type="button"
              className="rail-button"
              data-section-id={section.id}
              aria-current={section.id === activeId ? 'true' : undefined}
              tabIndex={section.id === tabStop ? 0 : -1}
              onFocus={() => {
                setFocusId(section.id)
              }}
              onClick={() => {
                onSelect(section.id)
              }}
              onKeyDown={(event) => {
                onKeyDown(event, index)
              }}
            >
              <span className="rail-title">{section.title}</span>
              <StatusTag status={section.status} />
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}
