import type { VoiceLanguageConfig } from './speechRecognition'

export function findSpeechVoice(language: VoiceLanguageConfig): SpeechSynthesisVoice | null {
  if (!('speechSynthesis' in window)) return null
  const voices = window.speechSynthesis.getVoices()
  if (!voices.length) return null

  const exact = voices.find((voice) => voice.lang.toLowerCase() === language.speechLocale.toLowerCase())
  if (exact) return exact

  const languagePrefix = language.speechLocale.slice(0, 2).toLowerCase()
  const family = voices.find((voice) => voice.lang.toLowerCase().startsWith(languagePrefix))
  if (family) return family

  return null
}

export function splitForSpeech(text: string): string[] {
  const trimmed = text.trim()
  if (!trimmed) return []
  const parts = trimmed.match(/[^.!?\n]+(?:[.!?]+|\n|$)/g)
  return (parts ?? [trimmed]).map((part) => part.trim()).filter(Boolean)
}
