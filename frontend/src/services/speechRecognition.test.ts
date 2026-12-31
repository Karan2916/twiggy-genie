import { describe, expect, it } from 'vitest'
import { VOICE_LANGUAGE } from './speechRecognition'

describe('voice language configuration', () => {
  it('uses Indian English for recognition and speech output', () => {
    expect(VOICE_LANGUAGE.recognitionLocale).toBe('en-IN')
    expect(VOICE_LANGUAGE.speechLocale).toBe('en-IN')
  })
})
