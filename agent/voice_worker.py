"""Turn one voice note into text. voice.py runs this in its own short-lived process, so the model's memory is freed after.

stdin: {"audio": path, "model": name, "folder": where models live, "names": words to expect, "fetch": may download}
stdout: {"text": ..., "language": ..., "seconds": length of the note}
"""
import json
import sys


def main() -> None:
    job = json.load(sys.stdin)
    from faster_whisper import WhisperModel
    model = WhisperModel(job["model"], device="cpu", compute_type="int8", download_root=job["folder"],
                         local_files_only=not job.get("fetch"))
    if not job.get("audio"):
        print(json.dumps({"text": "", "language": "", "seconds": 0}))
        return
    import av
    import numpy as np
    audio, pieces = av.open(job["audio"]), []
    to_mono = av.AudioResampler(format="s16", layout="mono", rate=16000)
    for frame in [*audio.decode(audio=0), None]:
        pieces += [f.to_ndarray().flatten() for f in to_mono.resample(frame)]
    sound = np.concatenate(pieces).astype(np.float32) / 32768.0
    parts, info = model.transcribe(sound, beam_size=5, hotwords=job.get("names") or None, vad_filter=True,
                                   condition_on_previous_text=False)
    print(json.dumps({"text": " ".join(p.text.strip() for p in parts), "language": info.language,
                      "seconds": round(len(sound) / 16000)}))


main()
