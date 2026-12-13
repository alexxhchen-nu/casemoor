import { describe, expect, test } from 'bun:test'
import { ApiError } from './api'
import {
  OFFLINE_MESSAGE,
  SAVE_FAILURE_MESSAGE,
  SERVICE_NOT_RUNNING_MESSAGE,
  initialLoadErrorMessage,
  saveFailureMessage,
} from './copy'
import { errorText, startupErrorText } from './viewModel'

// ADR 0023: three fixed strings, byte-exact.
describe('ADR 0023 copy is byte-exact', () => {
  test('offline message', () => {
    expect(OFFLINE_MESSAGE).toBe(
      "You're offline. Your saved work is safe on this computer. Sending to the AI assistant will work again when you're back online.",
    )
  })
  test('save-failure message', () => {
    expect(SAVE_FAILURE_MESSAGE).toBe(
      "We couldn't save this section. Your text is still here. Copy it somewhere safe, then try Save again.",
    )
  })
  test('service-not-running message', () => {
    expect(SERVICE_NOT_RUNNING_MESSAGE).toBe(
      "The writing workspace isn't running on this computer. Double-click Start Psychtool, then reload this page. If that doesn't help, ask the person who installed it.",
    )
  })
  test('visible copy has no API, JSON or token wording', () => {
    const visible = [OFFLINE_MESSAGE, SAVE_FAILURE_MESSAGE, SERVICE_NOT_RUNNING_MESSAGE].join('\n')
    expect(visible).not.toMatch(/\bAPI\b/)
    expect(visible).not.toMatch(/\bJSON\b/)
    expect(visible).not.toMatch(/\btoken\b/i)
  })
})

describe('where the copy is chosen', () => {
  test('startup: not running when online, offline copy when the browser is offline', () => {
    expect(initialLoadErrorMessage(true)).toBe(SERVICE_NOT_RUNNING_MESSAGE)
    expect(initialLoadErrorMessage(false)).toBe(OFFLINE_MESSAGE)
    expect(startupErrorText(new ApiError(0), true)).toBe(SERVICE_NOT_RUNNING_MESSAGE)
    expect(startupErrorText(new ApiError(0), false)).toBe(OFFLINE_MESSAGE)
  })
  test('save failure: network failure, 5xx and a missing error use the fixed copy', () => {
    expect(saveFailureMessage(undefined)).toBe(SAVE_FAILURE_MESSAGE)
    expect(saveFailureMessage({ status: 500, serverMessage: null })).toBe(SAVE_FAILURE_MESSAGE)
    expect(errorText(new ApiError(0), 'save')).toBe(SAVE_FAILURE_MESSAGE)
    expect(errorText(new ApiError(500), 'save')).toBe(SAVE_FAILURE_MESSAGE)
    expect(errorText(new ApiError(400), 'save')).toBe(SAVE_FAILURE_MESSAGE)
  })
  test('save failure: a 4xx with an allowlisted server message keeps it', () => {
    const detail = 'This content cannot be saved or sent because it matches protected material.'
    expect(errorText(new ApiError(400, 'protected_content', detail), 'save')).toBe(detail)
  })
  test('a lost connection outside saving shows the offline copy', () => {
    expect(errorText(new ApiError(0), 'prepare')).toBe(OFFLINE_MESSAGE)
  })
})
