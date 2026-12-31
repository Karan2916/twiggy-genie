export type VoiceLanguageCode = 'en'

export type VoiceLanguageConfig = {
  code: VoiceLanguageCode
  label: string
  recognitionLocale: string
  speechLocale: string
}

export const VOICE_LANGUAGE: VoiceLanguageConfig = {
  code: 'en',
  label: 'English',
  recognitionLocale: 'en-IN',
  speechLocale: 'en-IN',
}

type RecognitionResultEventLike = Event & {
  resultIndex: number
  results: ArrayLike<{
    isFinal: boolean
    0: { transcript: string }
  }>
}

type RecognitionErrorEventLike = Event & { error: string }

export type SpeechRecognitionLike = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult: ((event: RecognitionResultEventLike) => void) | null
  onerror: ((event: RecognitionErrorEventLike) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

type RecognitionConstructor = new () => SpeechRecognitionLike

export function getSpeechRecognitionConstructor(): RecognitionConstructor | null {
  const browser = window as typeof window & {
    SpeechRecognition?: RecognitionConstructor
    webkitSpeechRecognition?: RecognitionConstructor
  }
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition ?? null
}
