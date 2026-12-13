import { useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'

// Right inspector with Source | Case tabs. Placeholder panels only (task 9.1).
// Keyboard: Left/Right/Home/End move and activate; roving tabindex.
const TABS = [
  { id: 'source', label: 'Source', hint: 'Select a claim or citation to see its source passage here.' },
  { id: 'case', label: 'Case', hint: 'Case details and materials will appear here.' },
] as const

export type InspectorTabId = (typeof TABS)[number]['id']
type TabId = InspectorTabId

// Panels default to the 9.1 placeholder hints. ctive + onActiveChange
// make the tab controlled (source-first selection switches to Source).
interface InspectorTabsProps {
  sourcePanel?: ReactNode
  casePanel?: ReactNode
  active?: TabId | undefined
  onActiveChange?: ((id: TabId) => void) | undefined
}

export function InspectorTabs({ sourcePanel, casePanel, active: controlled, onActiveChange }: InspectorTabsProps = {}) {
  const [inner, setInner] = useState<TabId>('source')
  const active = controlled ?? inner
  const setActive = (id: TabId) => {
    setInner(id)
    onActiveChange?.(id)
  }
  const buttons = useRef<Partial<Record<TabId, HTMLButtonElement | null>>>({})

  const panelFor = (id: TabId): ReactNode => (id === 'source' ? sourcePanel : casePanel)
  const move = (index: number) => {
    const next = TABS[(index + TABS.length) % TABS.length]
    if (!next) return
    setActive(next.id)
    buttons.current[next.id]?.focus()
  }

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    switch (event.key) {
      case 'ArrowRight':
        event.preventDefault()
        move(index + 1)
        break
      case 'ArrowLeft':
        event.preventDefault()
        move(index - 1)
        break
      case 'Home':
        event.preventDefault()
        move(0)
        break
      case 'End':
        event.preventDefault()
        move(TABS.length - 1)
        break
      default:
    }
  }

  return (
    <>
      <div className="tablist" role="tablist" aria-label="Inspector">
        {TABS.map((tab, index) => (
          <button
            key={tab.id}
            ref={(node) => {
              buttons.current[tab.id] = node
            }}
            type="button"
            role="tab"
            id={`tab-${tab.id}`}
            className="tab"
            aria-selected={active === tab.id}
            aria-controls={`panel-${tab.id}`}
            tabIndex={active === tab.id ? 0 : -1}
            onClick={() => {
              setActive(tab.id)
            }}
            onKeyDown={(event) => {
              onKeyDown(event, index)
            }}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {TABS.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`panel-${tab.id}`}
          className="tabpanel"
          aria-labelledby={`tab-${tab.id}`}
          hidden={active !== tab.id}
        >
          {panelFor(tab.id) ?? <p className="empty-hint">{tab.hint}</p>}
        </div>
      ))}
    </>
  )
}
