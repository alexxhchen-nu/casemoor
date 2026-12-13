import { useId, useState } from 'react'
import type { SyntheticEvent } from 'react'
import type { ProviderRole } from '../api'
import type { Note, Workbench } from '../useWorkbench'
import { RequestPanel } from './RequestPanel'

export function NoteLine({ note }: { note: Note | null | undefined }) {
  if (!note) return null
  const isError = note.kind === 'error'
  return (
    <p className={`note note--${note.kind}`} role={isError ? 'alert' : 'status'}>
      <span className="note-glyph" aria-hidden="true">
        {isError ? '!' : 'i'}
      </span>
      {note.text}
    </p>
  )
}

function CreateCaseForm({ wb }: { wb: Workbench }) {
  const [value, setValue] = useState('')
  const id = useId()
  const submit = (event: SyntheticEvent) => {
    event.preventDefault()
    void wb.createCase(value).then((created) => {
      if (created) setValue('')
    })
  }
  return (
    <form className="panel-form" onSubmit={submit} aria-label="Create case">
      <h3 className="panel-heading">Create case</h3>
      <label htmlFor={id}>New case ID</label>
      <input id={id} value={value} onChange={(event) => { setValue(event.target.value) }} autoComplete="off" />
      <p className="field-help">Use an anonymous ID. No names.</p>
      <button type="submit" className="secondary-button">
        Create case
      </button>
      <NoteLine note={wb.notes.case} />
    </form>
  )
}

type MaterialMode = 'paste' | 'upload'

function MaterialForm({ wb }: { wb: Workbench }) {
  const [mode, setMode] = useState<MaterialMode>('paste')
  const [materialId, setMaterialId] = useState('')
  const [title, setTitle] = useState('')
  const [provider, setProvider] = useState('')
  const [date, setDate] = useState('')
  const [body, setBody] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [confirmed, setConfirmed] = useState(false)
  const [fileKey, setFileKey] = useState(0)
  const ids = useId()
  const reset = () => {
    setMaterialId('')
    setTitle('')
    setProvider('')
    setDate('')
    setBody('')
    setFile(null)
    setFileKey((k) => k + 1)
  }
  const submit = (event: SyntheticEvent) => {
    event.preventDefault()
    const fields = { material_id: materialId.trim(), title: title.trim(), provider: provider.trim(), date }
    const done = (ok: boolean) => {
      if (ok) reset()
    }
    if (mode === 'paste') {
      void wb.addPaste({ ...fields, text: body }, confirmed).then(done)
    } else if (file) {
      void wb.addUpload(file, fields, confirmed).then(done)
    }
  }
  return (
    <form className="panel-form" onSubmit={submit} aria-label="Add material">
      <h3 className="panel-heading">Add material</h3>
      <div className="mode-switch" role="group" aria-label="Material source">
        <button type="button" className="secondary-button" aria-pressed={mode === 'paste'} onClick={() => { setMode('paste') }}>
          Paste text
        </button>
        <button type="button" className="secondary-button" aria-pressed={mode === 'upload'} onClick={() => { setMode('upload') }}>
          Upload .txt or .md
        </button>
      </div>
      <label htmlFor={`${ids}-id`}>Material ID (anonymous slug)</label>
      <input id={`${ids}-id`} value={materialId} onChange={(e) => { setMaterialId(e.target.value) }} autoComplete="off" required />
      <label htmlFor={`${ids}-title`}>Title</label>
      <input id={`${ids}-title`} value={title} onChange={(e) => { setTitle(e.target.value) }} autoComplete="off" required />
      <label htmlFor={`${ids}-provider`}>Provider</label>
      <input id={`${ids}-provider`} value={provider} onChange={(e) => { setProvider(e.target.value) }} autoComplete="off" required />
      <label htmlFor={`${ids}-date`}>Date</label>
      <input id={`${ids}-date`} type="date" value={date} onChange={(e) => { setDate(e.target.value) }} required />
      {mode === 'paste' ? (
        <>
          <label htmlFor={`${ids}-text`}>Synthetic text</label>
          <textarea id={`${ids}-text`} className="material-text" rows={6} value={body} onChange={(e) => { setBody(e.target.value) }} required />
        </>
      ) : (
        <>
          <label htmlFor={`${ids}-file`}>File (.txt or .md, up to 10 MiB)</label>
          <input
            key={fileKey}
            id={`${ids}-file`}
            type="file"
            accept=".txt,.md,text/plain,text/markdown"
            onChange={(e) => { setFile(e.target.files?.[0] ?? null) }}
            required
          />
        </>
      )}
      {wb.needsConfirmation ? (
        <label className="check-line">
          <input type="checkbox" checked={confirmed} onChange={(e) => { setConfirmed(e.target.checked) }} />
          This case contains only synthetic or public material
        </label>
      ) : (
        <p className="field-help">Synthetic-only confirmation recorded for this case.</p>
      )}
      <button type="submit" className="secondary-button" disabled={!wb.hasCase}>
        {mode === 'paste' ? 'Save pasted material' : 'Upload material'}
      </button>
      <NoteLine note={wb.notes.material} />
    </form>
  )
}

const ROLE_OPTIONS: readonly { value: ProviderRole; label: string }[] = [
  { value: 'other_report', label: 'Other report' },
  { value: 'self_report', label: 'Self report' },
  { value: 'clinician_interpretation', label: 'Clinician interpretation' },
]

function ClaimReview({ wb }: { wb: Workbench }) {
  const [materialId, setMaterialId] = useState('')
  const [role, setRole] = useState<ProviderRole>('other_report')
  const ids = useId()
  const chosen = wb.materials.some((m) => m.id === materialId) ? materialId : (wb.materials[0]?.id ?? '')
  return (
    <section className="panel-form" aria-label="Claim review">
      <h3 className="panel-heading">Claim review</h3>
      {wb.materials.length === 0 ? (
        <p className="field-help">Add a material first. Candidate claims come from its paragraphs.</p>
      ) : (
        <>
          <label htmlFor={`${ids}-m`}>Material</label>
          <select id={`${ids}-m`} value={chosen} onChange={(e) => { setMaterialId(e.target.value) }}>
            {wb.materials.map((m) => (
              <option key={m.id} value={m.id}>
                {m.id} ({m.title})
              </option>
            ))}
          </select>
          <label htmlFor={`${ids}-r`}>Who reported it</label>
          <select id={`${ids}-r`} value={role} onChange={(e) => { setRole(e.target.value as ProviderRole) }}>
            {ROLE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
          <button type="button" className="secondary-button" onClick={() => { void wb.findCandidates(chosen, role) }}>
            Find candidate claims
          </button>
        </>
      )}
      <NoteLine note={wb.notes.claims} />
      {wb.candidates.length > 0 && (
        <ul className="candidate-list" aria-label="Candidate claims">
          {wb.candidates.map((c) => (
            <li key={c.id} className="candidate">
              <p className="candidate-text">{c.text}</p>
              <button type="button" className="secondary-button" onClick={() => { void wb.acceptCandidate(c) }}>
                Accept claim
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="field-help">Accepted claims appear under the section editor, where each can be marked pending, verified or conflict viewed.</p>
    </section>
  )
}

// The Case tab: request panel, create case, add material, claim review.
export function CasePanel({ wb }: { wb: Workbench }) {
  return (
    <div className="case-panel">
      <h2 className="inspector-heading">Case details</h2>
      {wb.hasCase ? (
        <RequestPanel request={wb.request} sectionTitle={wb.activeTitle} final={wb.phase === 'ended'} />
      ) : null}
      <CreateCaseForm wb={wb} />
      {wb.hasCase ? (
        <>
          <MaterialForm wb={wb} />
          <ClaimReview wb={wb} />
        </>
      ) : (
        <p className="empty-hint">Create a case to add materials and review claims.</p>
      )}
    </div>
  )
}
