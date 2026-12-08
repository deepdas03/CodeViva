import { Loader2, Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";

interface VoiceRecorderProps {
  disabled?: boolean;
  isProcessing?: boolean;
  onAudioCaptured: (blob: Blob) => void;
}

export function VoiceRecorder({
  disabled = false,
  isProcessing = false,
  onAudioCaptured,
}: VoiceRecorderProps) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [micError, setMicError] = useState<string | null>(null);
  const [levels, setLevels] = useState<number[]>(new Array(18).fill(0.15));

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const rafRef = useRef<number | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);

  useEffect(() => {
    if (!recording) return;
    const id = window.setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [recording]);

  useEffect(() => {
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      streamRef.current?.getTracks().forEach((t) => t.stop());
      audioCtxRef.current?.close().catch(() => {});
    };
  }, []);

  async function startRecording() {
    setMicError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";
      const recorder = new MediaRecorder(stream, { mimeType });
      chunksRef.current = [];

      recorder.ondataavailable = (ev) => {
        if (ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: mimeType });
        stream.getTracks().forEach((t) => t.stop());
        if (rafRef.current) cancelAnimationFrame(rafRef.current);
        audioCtxRef.current?.close().catch(() => {});
        setLevels(new Array(18).fill(0.15));
        if (blob.size > 0) {
          onAudioCaptured(blob);
        }
      };

      // Live audio waveform visualization
      const audioCtx = new AudioContext();
      audioCtxRef.current = audioCtx;
      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 64;
      source.connect(analyser);
      const dataArray = new Uint8Array(analyser.frequencyBinCount);

      const tick = () => {
        analyser.getByteFrequencyData(dataArray);
        const bars = Array.from({ length: 18 }, (_, i) => {
          const val = dataArray[i % dataArray.length] ?? 0;
          return Math.max(0.15, Math.min(1, val / 180));
        });
        setLevels(bars);
        rafRef.current = requestAnimationFrame(tick);
      };
      tick();

      mediaRecorderRef.current = recorder;
      setSeconds(0);
      setRecording(true);
      recorder.start();
    } catch {
      setMicError("Microphone access denied or unavailable. Switch to Text Mode below.");
    }
  }

  function stopRecording() {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
    setRecording(false);
  }

  return (
    <div className="flex flex-col items-center gap-3">
      {/* Waveform Bars + Glowing Mic Trigger */}
      <div className="flex items-center gap-3">
        <div className="hidden items-center gap-1 sm:flex">
          {levels.slice(0, 9).map((lvl, idx) => (
            <span
              key={idx}
              style={{ height: `${Math.round(lvl * 36)}px` }}
              className={`w-1 rounded-full transition-all duration-75 ${
                recording ? "bg-cyan-400" : "bg-slate-700"
              }`}
            />
          ))}
        </div>

        <button
          type="button"
          disabled={disabled || isProcessing}
          onClick={recording ? stopRecording : startRecording}
          className={`relative flex h-16 w-16 items-center justify-center rounded-full transition-all disabled:opacity-50 ${
            recording
              ? "bg-rose-500 text-white shadow-[0_0_30px_rgba(244,63,94,0.6)] ring-4 ring-rose-500/30"
              : "bg-gradient-to-br from-emerald-400 to-cyan-400 text-slate-950 shadow-[0_0_25px_rgba(16,185,129,0.35)] hover:scale-105"
          }`}
        >
          {isProcessing ? (
            <Loader2 className="h-6 w-6 animate-spin" />
          ) : recording ? (
            <Square className="h-5 w-5 fill-current" />
          ) : (
            <Mic className="h-6 w-6" />
          )}
        </button>

        <div className="hidden items-center gap-1 sm:flex">
          {levels.slice(9).map((lvl, idx) => (
            <span
              key={idx}
              style={{ height: `${Math.round(lvl * 36)}px` }}
              className={`w-1 rounded-full transition-all duration-75 ${
                recording ? "bg-emerald-400" : "bg-slate-700"
              }`}
            />
          ))}
        </div>
      </div>

      <p className="text-xs text-slate-400">
        {isProcessing
          ? "Transcribing with AST vocabulary & grading..."
          : recording
            ? `Listening (${seconds}s) — Click stop to submit`
            : "Click microphone to speak your answer"}
      </p>

      {micError && (
        <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-300">
          {micError}
        </p>
      )}
    </div>
  );
}
