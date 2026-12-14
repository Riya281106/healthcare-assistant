import { useEffect, useRef, useState } from "react";
import { transcribeAudio, askAboutPhoto } from "./api.js";

const MAX_SECONDS = 60;
const VOICE_LANGUAGES = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };

export function MicButton({ language, disabled, onText, onError }) {
  const [state, setState] = useState("idle");
  const recorder = useRef(null);
  const timer = useRef(null);
  const alive = useRef(true);

  const stop = () => {
    clearTimeout(timer.current);
    if (recorder.current?.state === "recording") recorder.current.stop();
  };

  // Release the microphone if the person leaves the chat while recording.
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      stop();
    };
  }, []);

  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      const rec = new MediaRecorder(stream);
      recorder.current = rec;
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        if (!alive.current) return;
        setState("working");
        try {
          const data = await transcribeAudio(new Blob(chunks, { type: rec.mimeType }), language);
          onText(data.text);
        } catch (err) {
          onError(err.message || "Could not understand the recording.");
        } finally {
          setState("idle");
        }
      };
      rec.start();
      setState("recording");
      timer.current = setTimeout(stop, MAX_SECONDS * 1000);
    } catch {
      onError("Microphone is not available. Allow microphone access in your browser.");
    }
  };

  return (
    <button
      type="button"
      onClick={state === "recording" ? stop : start}
      disabled={state === "working" || (disabled && state === "idle")}
      aria-label={state === "recording" ? "Stop recording" : "Speak your message"}
    >
      {state === "recording" ? "Stop" : state === "working" ? "..." : "Mic"}
    </button>
  );
}

export function PhotoButton({ question, disabled, onStart, onDone }) {
  const input = useRef(null);

  const send = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    const text = question.trim();
    onStart(`[Photo] ${text || "What can you tell me about this photo?"}`);
    try {
      const data = await askAboutPhoto(file, text);
      onDone(
        [data.answer, data.disclaimer].filter(Boolean).join("\n\n"),
        data.emergency ? "emergency" : "general"
      );
    } catch (err) {
      onDone(err.message || "Could not read the photo.", "general");
    }
  };

  return (
    <>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={send} />
      <button
        type="button"
        disabled={disabled}
        onClick={() => input.current.click()}
        title="The photo is sent to the AI provider (Groq) and is not saved"
      >
        Photo
      </button>
    </>
  );
}

export function SpeakControls({ text, language }) {
  const [state, setState] = useState("idle");
  const mine = useRef(false);
  const synth = window.speechSynthesis;

  useEffect(() => () => mine.current && window.speechSynthesis.cancel(), []);

  if (!synth) return null;

  const play = () => {
    synth.cancel();
    mine.current = true;
    // Short pieces: some browsers cut off long utterances.
    const parts = text.match(/[^.!?।\n]+[.!?।]?/g) || [text];
    parts.forEach((part, index) => {
      const utterance = new SpeechSynthesisUtterance(part);
      utterance.lang = VOICE_LANGUAGES[language] || "en-IN";
      const finished = () => {
        mine.current = false;
        setState("idle");
      };
      utterance.onerror = finished;
      if (index === parts.length - 1) utterance.onend = finished;
      synth.speak(utterance);
    });
    setState("playing");
  };

  return (
    <div className="record-actions">
      {state === "idle" && <button type="button" onClick={play}>Listen</button>}
      {state === "playing" && (
        <button type="button" onClick={() => { synth.pause(); setState("paused"); }}>Pause</button>
      )}
      {state === "paused" && (
        <button type="button" onClick={() => { synth.resume(); setState("playing"); }}>Resume</button>
      )}
      {state !== "idle" && (
        <button type="button" onClick={() => { synth.cancel(); setState("idle"); }}>Stop</button>
      )}
    </div>
  );
}
