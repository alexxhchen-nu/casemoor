// State and actions for the wired workbench (task 9.3). One hook, one server.
// Every server call goes through api.ts; text shown for failures comes from
// viewModel.ts (fixed, type-only wording).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import * as api from './api'
import type {
  Claim,
  ClaimSuggestion,
  ClaimVerification,
  EgressRequest,
  EvidenceItem,
  Material,
  PasteInput,
  ProviderRole,
  SectionRecord,
  TemplateManifest,
  UploadFields,
  WorkspaceInfo,
} from './api'
import type { ClaimRowData } from './components/SectionEditor'
import type { FlowAction, FlowState } from './components/primaryAction'
import type { InspectorTabId } from './components/InspectorTabs'
import type { RailSection } from './components/SectionRail'
import type { SourceCardData } from './components/SourceInspector'
import {
  APPROVAL_WORDING,
  DEFAULT_TEMPLATE_ID,
  approvedCount,
  deriveFlow,
  displayStatus,
  errorText,
  isSectionDirty,
  requestPhase,
  sendOutcome,
  sourceCardFor,
  startupErrorText,
  validateCaseId,
  validateMaterialId,
} from './viewModel'

export interface Note {
  kind: 'info' | 'error'
  text: string
}
export type NoteKey = 'case' | 'material' | 'claims' | 'section' | 'request'
type Notes = Partial<Record<NoteKey, Note | null>>

const STORAGE_KEY = 'psychtool.case'

function readStoredCase(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}
function storeCase(caseId: string): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, caseId)
  } catch {
    // Remembering the last case is a convenience only.
  }
}

function browserOnline(): boolean {
  return typeof navigator === 'undefined' || navigator.onLine
}

export interface CaseData {
  info: WorkspaceInfo | null
  materials: Material[]
  claims: Claim[]
  evidence: EvidenceItem[]
  sections: SectionRecord[]
}
const EMPTY_CASE: CaseData = { info: null, materials: [], claims: [], evidence: [], sections: [] }

export function useWorkbench() {
  const [loading, setLoading] = useState(true)
  const [caseIds, setCaseIds] = useState<string[]>([])
  const [caseId, setCaseId] = useState<string | null>(null)
  const [template, setTemplate] = useState<TemplateManifest | null>(null)
  const [data, setData] = useState<CaseData>(EMPTY_CASE)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [selection, setSelection] = useState<Record<string, string[]>>({})
  const [requests, setRequests] = useState<Record<string, EgressRequest | null>>({})
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null)
  const [tab, setTab] = useState<InspectorTabId>('source')
  const [notes, setNotes] = useState<Notes>({})
  const [candidates, setCandidates] = useState<ClaimSuggestion[]>([])
  const [reviewer, setReviewer] = useState('')
  const [reviewerMissing, setReviewerMissing] = useState(false)
  const [reviewerAsk, setReviewerAsk] = useState(0)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const loadSeq = useRef(0)
  const [online, setOnline] = useState(browserOnline)

  // Show the offline copy while the browser reports no network; typed text is untouched.
  useEffect(() => {
    const update = () => {
      setOnline(browserOnline())
    }
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])

  const note = useCallback((key: NoteKey, value: Note | null) => {
    setNotes((current) => ({ ...current, [key]: value }))
  }, [])

  // Run one server action at a time; a second click while busy is ignored.
  const exclusive = useCallback(async (work: () => Promise<void>) => {
    if (busyRef.current) return
    busyRef.current = true
    setBusy(true)
    try {
      await work()
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }, [])

  const templateId = template?.template_id ?? DEFAULT_TEMPLATE_ID

  const loadCase = useCallback(
    async (id: string, tplId: string, fresh: boolean) => {
      const seq = ++loadSeq.current
      try {
        const [info, materials, claims, evidence, sections] = await Promise.all([
          api.getCase(id),
          api.listMaterials(id),
          api.listClaims(id),
          api.getEvidence(id),
          api.listSections(id, tplId),
        ])
        if (seq !== loadSeq.current) return
        setData({ info, materials, claims, evidence: evidence.items, sections })
        if (fresh) {
          setDrafts({})
          setRequests({})
          setCandidates([])
          setSelectedClaimId(null)
          setSelection(Object.fromEntries(sections.map((s) => [s.section_id, s.claim_ids])))
          setNotes({})
        }
      } catch (error) {
        if (seq !== loadSeq.current) return
        note('case', { kind: 'error', text: errorText(error) })
      }
    },
    [note],
  )

  // Make a case the current one and load its data.
  const openCase = useCallback(
    async (id: string, tplId: string) => {
      setCaseId(id)
      storeCase(id)
      await loadCase(id, tplId, true)
    },
    [loadCase],
  )

  // First load: templates and the case list.
  useEffect(() => {
    const live = { cancelled: false }
    void (async () => {
      try {
        const [templates, cases] = await Promise.all([api.listTemplates(), api.listCases()])
        if (live.cancelled) return
        const found = templates.find((t) => t.template_id === DEFAULT_TEMPLATE_ID) ?? templates[0] ?? null
        setTemplate(found)
        const ids = cases.map((c) => c.case_id)
        setCaseIds(ids)
        const stored = readStoredCase()
        const first = stored !== null && ids.includes(stored) ? stored : (ids[0] ?? null)
        setActiveId(found?.sections[0]?.id ?? null)
        if (first !== null && found !== null) await openCase(first, found.template_id)
      } catch (error) {
        if (!live.cancelled) note('case', { kind: 'error', text: startupErrorText(error, browserOnline()) })
      } finally {
        if (!live.cancelled) setLoading(false)
      }
    })()
    return () => {
      live.cancelled = true
    }
  }, [note, openCase])

  const saved = useMemo(() => new Map(data.sections.map((s) => [s.section_id, s])), [data.sections])
  const active = activeId === null ? undefined : saved.get(activeId)
  const activeDef = template?.sections.find((s) => s.id === activeId)
  const activeTitle = activeDef?.title ?? active?.title ?? ''
  const dirty = activeId !== null && isSectionDirty(drafts, activeId)
  const text = activeId === null ? '' : (drafts[activeId] ?? active?.text ?? '')
  const request = activeId === null ? null : (requests[activeId] ?? null)
  const phase = requestPhase(request)
  const status = displayStatus(active, dirty, text)
  const flow: FlowState = deriveFlow({ dirty, phase, status })
  const included = useMemo(
    () => (activeId === null ? [] : (selection[activeId] ?? active?.claim_ids ?? [])),
    [activeId, selection, active],
  )
  const licensedGate = (active?.review_gate ?? activeDef?.review_gate) === 'licensed_clinician'

  const rail: RailSection[] = (template?.sections ?? []).map((s) => ({
    id: s.id,
    title: s.title,
    status: displayStatus(saved.get(s.id), isSectionDirty(drafts, s.id), drafts[s.id] ?? saved.get(s.id)?.text ?? ''),
  }))
  const approved = approvedCount(rail.map((r) => r.status))

  const claimRows: ClaimRowData[] = data.claims.map((c) => ({
    id: c.id,
    text: c.text,
    status: c.verification_status === 'verified' ? 'approved' : 'needs_review',
    checked: included.includes(c.id),
    verification: c.verification_status,
  }))

  const source: SourceCardData | null = useMemo(() => {
    const claim = data.claims.find((c) => c.id === selectedClaimId)
    return claim ? sourceCardFor(claim, data.materials, data.evidence) : null
  }, [data.claims, data.materials, data.evidence, selectedClaimId])
  const sourceUnavailable = selectedClaimId !== null && source === null

  // ---- case ---------------------------------------------------------------
  const selectCase = (id: string) => {
    void openCase(id, templateId)
  }

  const createCase = async (rawId: string): Promise<boolean> => {
    const id = rawId.trim()
    const problem = validateCaseId(id)
    if (problem) {
      note('case', { kind: 'error', text: problem })
      return false
    }
    let created = false
    await exclusive(async () => {
      try {
        await api.createCase(id)
        const cases = await api.listCases()
        setCaseIds(cases.map((c) => c.case_id))
        await openCase(id, templateId)
        note('case', { kind: 'info', text: `Case ${id} created.` })
        created = true
      } catch (error) {
        note('case', {
          kind: 'error',
          text:
            error instanceof api.ApiError && error.status === 409
              ? 'A case with this ID already exists.'
              : errorText(error),
        })
      }
    })
    return created
  }

  // ---- materials ----------------------------------------------------------
  const needsConfirmation = data.info !== null && !data.info.synthetic_confirmed

  const afterMaterial = async (result: api.UploadResult) => {
    if (caseId !== null) await loadCase(caseId, templateId, false)
    const held = result.blocked_paragraphs
    const base = `Material ${result.material.id} saved with ${String(result.material.passages.length)} paragraphs.`
    note('material', {
      kind: 'info',
      text: held > 0 ? `${base} ${String(held)} paragraphs were held back.` : base,
    })
  }

  const addPaste = async (
    fields: Omit<PasteInput, 'synthetic_confirmed'>,
    confirmed: boolean,
  ): Promise<boolean> => {
    if (caseId === null) return false
    const idProblem = validateMaterialId(fields.material_id)
    if (idProblem) {
      note('material', { kind: 'error', text: idProblem })
      return false
    }
    if (needsConfirmation && !confirmed) {
      note('material', { kind: 'error', text: 'Confirm that this case contains synthetic material only.' })
      return false
    }
    let ok = false
    await exclusive(async () => {
      try {
        await afterMaterial(await api.pasteMaterial(caseId, { ...fields, synthetic_confirmed: true }))
        ok = true
      } catch (error) {
        note('material', { kind: 'error', text: errorText(error, 'upload') })
      }
    })
    return ok
  }

  const addUpload = async (file: File, fields: UploadFields, confirmed: boolean): Promise<boolean> => {
    if (caseId === null) return false
    const idProblem = validateMaterialId(fields.material_id)
    if (idProblem) {
      note('material', { kind: 'error', text: idProblem })
      return false
    }
    if (needsConfirmation && !confirmed) {
      note('material', { kind: 'error', text: 'Confirm that this case contains synthetic material only.' })
      return false
    }
    let ok = false
    await exclusive(async () => {
      try {
        if (needsConfirmation) await api.confirmSynthetic(caseId)
        await afterMaterial(await api.uploadMaterial(caseId, file, fields))
        ok = true
      } catch (error) {
        note('material', { kind: 'error', text: errorText(error, 'upload') })
        await loadCase(caseId, templateId, false)
      }
    })
    return ok
  }

  // ---- claims -------------------------------------------------------------
  const findCandidates = async (materialId: string, role: ProviderRole) => {
    if (caseId === null) return
    await exclusive(async () => {
      try {
        const found = await api.suggestClaims(caseId, materialId, role)
        const taken = new Set(data.claims.map((c) => c.id))
        setCandidates(found.filter((c) => !taken.has(c.id)))
        note('claims', {
          kind: 'info',
          text: found.length === 0 ? 'No candidate claims were found in this material.' : `${String(found.length)} candidate claims found.`,
        })
      } catch (error) {
        note('claims', { kind: 'error', text: errorText(error) })
      }
    })
  }

  const acceptCandidate = async (suggestion: ClaimSuggestion) => {
    if (caseId === null) return
    await exclusive(async () => {
      try {
        const claim = await api.acceptClaim(caseId, suggestion)
        setData((current) => ({ ...current, claims: [...current.claims, claim] }))
        setCandidates((current) => current.filter((c) => c.id !== suggestion.id))
        if (activeId !== null) {
          setSelection((current) => ({ ...current, [activeId]: [...(current[activeId] ?? included), claim.id] }))
        }
        note('claims', { kind: 'info', text: `Claim ${claim.id} accepted.` })
      } catch (error) {
        note('claims', { kind: 'error', text: errorText(error) })
      }
    })
  }

  const setVerification = async (claimId: string, value: ClaimVerification) => {
    if (caseId === null) return
    await exclusive(async () => {
      try {
        const claim = await api.setClaimStatus(caseId, claimId, value)
        setData((current) => ({
          ...current,
          claims: current.claims.map((c) => (c.id === claim.id ? claim : c)),
        }))
      } catch (error) {
        note('claims', { kind: 'error', text: errorText(error) })
      }
    })
  }

  const toggleClaim = (claimId: string, checked: boolean) => {
    if (activeId === null) return
    setSelection((current) => {
      const now = current[activeId] ?? included
      const next = checked ? [...new Set([...now, claimId])] : now.filter((id) => id !== claimId)
      return { ...current, [activeId]: next }
    })
  }

  const selectSource = (claimId: string) => {
    setSelectedClaimId(claimId)
    setTab('source')
  }

  // ---- sections -----------------------------------------------------------
  const selectSection = (id: string) => {
    setActiveId(id)
    setSelectedClaimId(null)
    note('section', null)
  }

  const edit = (value: string) => {
    if (activeId === null) return
    setDrafts((current) => ({ ...current, [activeId]: value }))
  }

  const refreshSections = async (id: string) => {
    const sections = await api.listSections(id, templateId)
    setData((current) => ({ ...current, sections }))
  }

  const saveActive = async () => {
    if (caseId === null || activeId === null || template === null || !dirty) return
    const sectionId = activeId
    await exclusive(async () => {
      try {
        await api.saveSection(caseId, sectionId, {
          template_id: template.template_id,
          template_version: template.version,
          text,
          claim_ids: included,
          status: 'draft',
        })
        await refreshSections(caseId)
        setDrafts((current) => Object.fromEntries(Object.entries(current).filter(([k]) => k !== sectionId)))
        note('request', null)
        note('section', { kind: 'info', text: 'Section saved. It is not approved yet.' })
      } catch (error) {
        note('section', { kind: 'error', text: errorText(error, 'save') })
      }
    })
  }

  const approveActive = async () => {
    if (caseId === null || activeId === null || template === null || dirty || active === undefined) return
    if (licensedGate && reviewer.trim() === '') {
      setReviewerMissing(true)
      setReviewerAsk((n) => n + 1)
      note('section', { kind: 'error', text: 'Enter the reviewer name before approving this section.' })
      return
    }
    const sectionId = activeId
    await exclusive(async () => {
      try {
        await api.saveSection(caseId, sectionId, {
          template_id: template.template_id,
          template_version: template.version,
          text: active.text,
          claim_ids: included,
          status: 'approved',
          reviewer: reviewer.trim() === '' ? null : reviewer.trim(),
        })
        await refreshSections(caseId)
        setReviewerMissing(false)
        note('request', null)
        note('section', { kind: 'info', text: 'Section approved.' })
      } catch (error) {
        note('section', { kind: 'error', text: errorText(error, 'save') })
      }
    })
  }

  // ---- request: prepare, approve, send are three separate actions ---------
  const setRequestFor = (sectionId: string, value: EgressRequest | null) => {
    setRequests((current) => ({ ...current, [sectionId]: value }))
  }

  const prepare = async () => {
    if (caseId === null || activeId === null || template === null) return
    const sectionId = activeId
    const ids = included.filter((id) => data.claims.some((c) => c.id === id))
    if (ids.length === 0) {
      note('request', { kind: 'error', text: 'Include at least one accepted claim before preparing a request.' })
      return
    }
    note('section', null)
    await exclusive(async () => {
      try {
        const prepared = await api.prepareEgress(caseId, {
          template_id: template.template_id,
          template_version: template.version,
          section_id: sectionId,
          claim_ids: ids,
          instructions: '',
        })
        setRequestFor(sectionId, prepared)
        setTab('case')
        note('request', null)
      } catch (error) {
        note('request', { kind: 'error', text: errorText(error, 'prepare') })
      }
    })
  }

  const approveRequest = async () => {
    if (caseId === null || activeId === null || request === null) return
    if (reviewer.trim() === '') {
      setReviewerMissing(true)
      setReviewerAsk((n) => n + 1)
      note('request', { kind: 'error', text: 'Enter the reviewer name before approving this request.' })
      return
    }
    const sectionId = activeId
    note('section', null)
    await exclusive(async () => {
      try {
        const approvedRequest = await api.approveEgress(
          caseId,
          request.request_id,
          request.content_hash,
          reviewer.trim(),
        )
        setRequestFor(sectionId, approvedRequest)
        setReviewerMissing(false)
        note('request', { kind: 'info', text: APPROVAL_WORDING })
      } catch (error) {
        note('request', { kind: 'error', text: errorText(error, 'approve') })
      }
    })
  }

  const sendRequest = async () => {
    if (caseId === null || activeId === null || request === null) return
    const sectionId = activeId
    note('section', null)
    await exclusive(async () => {
      let uncertain = false
      let sent = false
      try {
        const result = await api.sendEgress(caseId, request.request_id)
        // Generated text is only ever an unsaved draft.
        sent = true
        setDrafts((current) => ({ ...current, [sectionId]: result.text }))
        note('request', {
          kind: 'info',
          text: 'Generated text is in the editor as an unsaved draft. Review it, then save it.',
        })
        setTab('source')
      } catch (error) {
        const outcome = sendOutcome(error)
        uncertain = outcome.kind === 'uncertain'
        note('request', { kind: 'error', text: outcome.message })
      }
      // An uncertain send is final for this request even when the server still lists it as
      // approved (the call may have been lost on the way): the page never offers a resend.
      const final = (view: EgressRequest): EgressRequest =>
        sent && view.status === 'approved'
          ? { ...view, status: 'sent' }
          : uncertain && (view.status === 'approved' || view.status === 'prepared')
          ? { ...view, status: 'send_interrupted' }
          : view
      try {
        setRequestFor(sectionId, final(await api.getEgress(caseId, request.request_id)))
      } catch {
        setRequestFor(sectionId, final(request))
      }
    })
  }

  const run = (action: FlowAction) => {
    switch (action) {
      case 'prepare_request':
        void prepare()
        break
      case 'approve_request':
        void approveRequest()
        break
      case 'send_once':
        void sendRequest()
        break
      case 'save_section':
        void saveActive()
        break
      case 'approve_section':
        void approveActive()
        break
    }
  }

  return {
    loading,
    online,
    busy,
    caseIds,
    caseId,
    selectCase,
    createCase,
    template,
    info: data.info,
    needsConfirmation,
    materials: data.materials,
    claims: data.claims,
    candidates,
    rail,
    approved,
    activeId,
    activeTitle,
    selectSection,
    text,
    edit,
    dirty,
    status,
    flow,
    claimRows,
    toggleClaim,
    setVerification,
    selectSource,
    selectedClaimId,
    source,
    sourceUnavailable,
    request,
    phase,
    tab,
    setTab,
    notes,
    reviewer,
    setReviewer,
    reviewerMissing,
    reviewerAsk,
    licensedGate,
    addPaste,
    addUpload,
    findCandidates,
    acceptCandidate,
    saveActive,
    approveActive,
    run,
    hasCase: caseId !== null,
  }
}

export type Workbench = ReturnType<typeof useWorkbench>
