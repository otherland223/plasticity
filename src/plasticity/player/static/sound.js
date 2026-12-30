// @relation(R-ASK-6, scope=file)
// Answers read aloud, one sentence after the other, and the recording of a spoken question.

let context = null, next = 0, playing = new Set(), onChange = () => {};

export function onReading(callback) { onChange = callback; }

/** Call this while handling a click or a key: browsers allow sound only then. */
export function prepareSound() {
  context ??= new AudioContext();
  context.resume();
}

export async function playNext(base64) {
  const mine = context, bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const run = playNext.run ??= {};
  const sound = await mine.decodeAudioData(bytes.buffer);
  if (run !== playNext.run) return; // stopped in the meantime
  const source = mine.createBufferSource();
  source.buffer = sound;
  source.connect(mine.destination);
  next = Math.max(next, mine.currentTime + 0.02);
  source.start(next);
  next += sound.duration + 0.12;
  playing.add(source);
  source.onended = () => { playing.delete(source); onChange(playing.size > 0); };
  onChange(true);
}

export function stopReading() {
  playNext.run = {};
  for (const source of playing) { source.onended = null; source.stop(); }
  playing.clear();
  next = 0;
  onChange(false);
}

const TYPES = ["audio/webm", "audio/ogg", "audio/mp4"];

export function canRecord() { // browsers offer the microphone only on localhost and over https
  return Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && TYPES.some((t) => MediaRecorder.isTypeSupported(t)));
}

/** Starts to record. Returns a function that stops and gives the recording. */
export async function record() {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const type = TYPES.find((t) => MediaRecorder.isTypeSupported(t));
  const recorder = new MediaRecorder(stream, { mimeType: type }), parts = [];
  recorder.ondataavailable = (e) => parts.push(e.data);
  const done = new Promise((resolve) => { recorder.onstop = () => resolve(new Blob(parts, { type })); });
  recorder.start();
  return () => {
    if (recorder.state !== "inactive") recorder.stop();
    for (const track of stream.getTracks()) track.stop();
    return done;
  };
}
