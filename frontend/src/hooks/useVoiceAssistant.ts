import { useCallback, useEffect, useRef, useState } from 'react'
import {
  getSpeechRecognitionConstructor,
  VOICE_LANGUAGE,
  type SpeechRecognitionLike,
} from '../services/speechRecognition'
import { findSpeechVoice, splitForSpeech } from '../services/speechSynthesis'

export type VoiceState = 'IDLE' | 'LISTENING' | 'PROCESSING' | 'SPEAKING' | 'PAUSED' | 'ERROR'

export function useVoiceAssistant(
  onSubmit: (text: string, onComplete: (response: string) => void) => void,
) {
  const [active, setActive] = useState(false)
  const [paused, setPaused] = useState(false)
  const [state, setState] = useState<VoiceState>('IDLE')
  const [interimTranscript, setInterimTranscript] = useState('')
  const [error, setError] = useState('')
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null)
  const shouldListenRef = useRef(false)
  const pausedRef = useRef(false)
  const submittedRef = useRef(false)
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null)
  const onSubmitRef = useRef(onSubmit)

  useEffect(() => {
    onSubmitRef.current = onSubmit
  }, [onSubmit])

  const stopSpeaking = useCallback(() => {
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    utteranceRef.current = null
  }, [])

  const stopRecognition = useCallback(() => {
    try {
      recognitionRef.current?.stop()
    } catch {
      recognitionRef.current?.abort()
    }
  }, [])

  const startRecognition = useCallback(() => {
    if (!shouldListenRef.current || pausedRef.current || !recognitionRef.current) return
    if ('speechSynthesis' in window) window.speechSynthesis.cancel()
    setError('')
    try {
      recognitionRef.current.start()
      setState('LISTENING')
    } catch {
      // Recognition may already be starting.
    }
  }, [])

  useEffect(() => {
    const Constructor = getSpeechRecognitionConstructor()
    if (!Constructor) return
    const recognition = new Constructor()
    recognition.lang = VOICE_LANGUAGE.recognitionLocale
    recognition.continuous = false
    recognition.interimResults = true
    recognitionRef.current = recognition

    recognition.onresult = (event) => {
      let interim = ''
      let finalText = ''
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index]
        const transcript = result[0]?.transcript?.trim() ?? ''
        if (result.isFinal) finalText += transcript
        else interim += transcript
      }
      setInterimTranscript(`${interim}${finalText ? ` ${finalText}` : ''}`.trim())
      if (finalText.trim() && !submittedRef.current) {
        submittedRef.current = true
        stopRecognition()
        setInterimTranscript(finalText.trim())
        setState('PROCESSING')
        onSubmitRef.current(finalText.trim(), (response) => speakResponse(response))
      }
    }

    recognition.onerror = (event) => {
      const messages: Record<string, string> = {
        'not-allowed': 'Microphone permission was denied. Allow microphone access and retry.',
        'service-not-allowed': 'The browser blocked the speech recognition service.',
        'audio-capture': 'No microphone was detected. Check your device and retry.',
        'no-speech': 'I did not hear anything. Try speaking again.',
        'language-not-supported': 'This browser may not support the selected recognition language.',
        network: 'Speech recognition lost its network connection. Use text chat or retry.',
      }
      setError(messages[event.error] ?? 'Speech recognition failed. Try again.')
      setState('ERROR')
    }

    recognition.onend = () => {
      if (submittedRef.current) return
      if (shouldListenRef.current && !pausedRef.current) {
        window.setTimeout(startRecognition, 250)
      }
    }

    return () => {
      shouldListenRef.current = false
      recognition.abort()
      recognitionRef.current = null
    }
  }, [startRecognition, stopRecognition])

  const speakResponse = useCallback((text: string) => {
    if (!('speechSynthesis' in window)) {
      setError('This browser does not support speech playback. The assistant response remains visible.')
      setState(shouldListenRef.current ? 'LISTENING' : 'ERROR')
      if (shouldListenRef.current) startRecognition()
      return
    }
    const voice = findSpeechVoice(VOICE_LANGUAGE)
    if (!voice) {
      setError('No suitable English voice is available. The assistant response remains visible.')
      setState(shouldListenRef.current ? 'LISTENING' : 'ERROR')
      if (shouldListenRef.current) startRecognition()
      return
    }

    stopRecognition()
    window.speechSynthesis.cancel()
    const parts = splitForSpeech(text)
    setState('SPEAKING')
    let index = 0

    const speakNext = () => {
      if (index >= parts.length) {
        submittedRef.current = false
        if (shouldListenRef.current && !pausedRef.current) {
          window.setTimeout(startRecognition, 350)
        } else {
          setState(pausedRef.current ? 'PAUSED' : 'IDLE')
        }
        return
      }
      const utterance = new SpeechSynthesisUtterance(parts[index])
      utteranceRef.current = utterance
      utterance.lang = voice.lang
      utterance.voice = voice
      utterance.rate = 0.95
      utterance.pitch = 1
      utterance.onend = () => {
        index += 1
        speakNext()
      }
      utterance.onerror = (event) => {
        if (event.error === 'interrupted' || event.error === 'canceled') return
        setError('Speech playback failed. The assistant response remains visible.')
        setState('ERROR')
      }
      window.speechSynthesis.speak(utterance)
    }
    speakNext()
  }, [startRecognition, stopRecognition])

  const start = useCallback(() => {
    const Constructor = getSpeechRecognitionConstructor()
    if (!Constructor) {
      setError('Speech recognition is not supported in this browser. Text chat remains available.')
      setState('ERROR')
      return
    }
    shouldListenRef.current = true
    pausedRef.current = false
    setPaused(false)
    setActive(true)
    submittedRef.current = false
    if (recognitionRef.current) recognitionRef.current.lang = VOICE_LANGUAGE.recognitionLocale
    startRecognition()
  }, [startRecognition])

  const stop = useCallback(() => {
    shouldListenRef.current = false
    pausedRef.current = false
    setPaused(false)
    setActive(false)
    submittedRef.current = false
    stopRecognition()
    stopSpeaking()
    setInterimTranscript('')
    setState('IDLE')
  }, [stopRecognition, stopSpeaking])

  const pause = useCallback(() => {
    pausedRef.current = true
    setPaused(true)
    stopRecognition()
    stopSpeaking()
    setState('PAUSED')
  }, [stopRecognition, stopSpeaking])

  const resume = useCallback(() => {
    pausedRef.current = false
    setPaused(false)
    shouldListenRef.current = true
    submittedRef.current = false
    startRecognition()
  }, [startRecognition])

  const retry = useCallback(() => {
    setError('')
    shouldListenRef.current = true
    pausedRef.current = false
    setPaused(false)
    setActive(true)
    submittedRef.current = false
    startRecognition()
  }, [startRecognition])

  useEffect(() => () => {
    shouldListenRef.current = false
    stopRecognition()
    stopSpeaking()
  }, [stopRecognition, stopSpeaking])

  return {
    active, paused, state, interimTranscript, error,
    start, stop, pause, resume, retry, stopSpeaking,
  }
}
