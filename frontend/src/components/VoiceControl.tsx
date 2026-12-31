import { Mic, Pause, Play, Square, VolumeX } from 'lucide-react'
import type { VoiceState } from '../hooks/useVoiceAssistant'

type Props = {
  active: boolean
  paused: boolean
  state: VoiceState
  interimTranscript: string
  error: string
  onStart: () => void
  onStop: () => void
  onPause: () => void
  onResume: () => void
  onRetry: () => void
  onStopSpeaking: () => void
}

export default function VoiceControl(props: Props) {
  const status = {
    IDLE: 'Voice mode',
    LISTENING: 'Listening...',
    PROCESSING: 'Thinking...',
    SPEAKING: 'Speaking...',
    PAUSED: 'Voice paused',
    ERROR: 'Voice unavailable',
  }[props.state]

  return (
    <div className={`voice-panel ${props.active ? 'active' : ''}`} aria-label="Voice controls">
      <button
        type="button"
        className={`voice-mic ${props.state === 'LISTENING' ? 'listening' : ''}`}
        aria-label={props.active ? 'Stop voice mode' : 'Start voice mode'}
        onClick={props.active ? props.onStop : props.onStart}
      >
        {props.active ? <Square size={16} /> : <Mic size={17} />}
      </button>
      {props.active && (
        <>
          <div className={`voice-status ${props.state.toLowerCase()}`}>
            {props.state === 'LISTENING' && <span className="voice-wave" aria-hidden="true"><i /><i /><i /></span>}
            <span>{status}</span>
          </div>
          {props.interimTranscript && <div className="voice-transcript">{props.interimTranscript}</div>}
          {props.state === 'SPEAKING' && (
            <button type="button" className="voice-action" onClick={props.onStopSpeaking} aria-label="Stop speaking">
              <VolumeX size={14} /> Stop
            </button>
          )}
          {props.paused
            ? <button type="button" className="voice-action" onClick={props.onResume}><Play size={14} /> Resume</button>
            : <button type="button" className="voice-action" onClick={props.onPause}><Pause size={14} /> Pause</button>}
        </>
      )}
      {props.error && (
        <div className="voice-error" role="alert">
          <span>{props.error}</span>
          <button type="button" onClick={props.onRetry}>Retry</button>
        </div>
      )}
    </div>
  )
}
