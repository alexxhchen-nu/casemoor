// Clinician-facing copy fixed by ADR 0023. The offline and save-failure strings are
// byte-exact with tech-design.md section 7 (Q5, 2026-11-24). The service-not-running
// string is the R1-AC3 sentence the ADR fixed. Visible text uses no API, JSON or token wording.
export const OFFLINE_MESSAGE =
  "You're offline. Your saved work is safe on this computer. Sending to the AI assistant will work again when you're back online."
export const SAVE_FAILURE_MESSAGE =
  "We couldn't save this section. Your text is still here. Copy it somewhere safe, then try Save again."
export const SERVICE_NOT_RUNNING_MESSAGE =
  "The writing workspace isn't running on this computer. Double-click Start Psychtool, then reload this page. If that doesn't help, ask the person who installed it."

/** When the workspace cannot be reached at startup, prefer the offline copy if the browser is offline. */
export function initialLoadErrorMessage(online: boolean): string {
  return online ? SERVICE_NOT_RUNNING_MESSAGE : OFFLINE_MESSAGE
}

/**
 * A 4xx that carries an allowlisted server message (for example a draft-filter refusal)
 * keeps that message. Network failures, 5xx and every other save error use the fixed copy.
 */
export function saveFailureMessage(
  error: { status?: number; serverMessage?: string | null } | null | undefined,
): string {
  if (
    error &&
    typeof error.status === 'number' &&
    error.status >= 400 &&
    error.status < 500 &&
    error.serverMessage
  ) {
    return error.serverMessage
  }
  return SAVE_FAILURE_MESSAGE
}
