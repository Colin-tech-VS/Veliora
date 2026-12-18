"""Voix off : chaque phrase est générée 3 fois, relue par transcription, et la meilleure prise est gardée."""
import json, re, difflib, unicodedata, torch, torchaudio
torch.set_num_threads(4)
from chatterbox.mtl_tts import ChatterboxMultilingualTTS
from faster_whisper import WhisperModel
nar = json.load(open('../demo/narration.json'))
nar.append({"id": "assistant2", "text": "En quelques secondes, il lui donne ses priorités du jour, et la prochaine étape."})
tts = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
asr = WhisperModel("small", device="cpu", compute_type="int8")
def norm(s):
    s = unicodedata.normalize("NFD", s.lower()); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", s).split()
def trim(w, sr):  # retire le silence de début et de fin
    e = w.abs().squeeze(); idx = (e > 0.01).nonzero()
    if len(idx) == 0: return w
    a = max(0, int(idx[0]) - int(0.05 * sr)); b = min(w.shape[-1], int(idx[-1]) + int(0.12 * sr))
    return w[..., a:b]
report = {}
for n in nar:
    sents = [s.strip() for s in re.split(r"(?<=[.?])\s+", n["text"]) if s.strip()]
    parts = []; report[n["id"]] = []
    for si, s in enumerate(sents):
        best = None
        for take in range(3):
            torch.manual_seed(1000 + take * 17 + si)
            w = tts.generate(s, language_id="fr", audio_prompt_path="ref/voix.wav", exaggeration=0.45, cfg_weight=0.45, temperature=0.7)
            w = trim(w, tts.sr); p = f"takes/{n['id']}_{si}_{take}.wav"; torchaudio.save(p, w, tts.sr)
            a16 = torchaudio.functional.resample(w, tts.sr, 16000).squeeze().numpy()
            heard = " ".join(x.text for x in asr.transcribe(a16, language="fr", beam_size=3)[0])
            ratio = difflib.SequenceMatcher(None, norm(s), norm(heard)).ratio()
            dur = w.shape[-1] / tts.sr; rate = len(s) / dur  # caractères par seconde
            ok_rate = 11 <= rate <= 19
            score = ratio - (0 if ok_rate else 0.15)
            print(n["id"], si, take, round(ratio, 2), round(dur, 2), round(rate, 1), "|", heard.strip(), flush=True)
            if best is None or score > best[0]: best = (score, w, ratio, dur, heard.strip())
            if ratio >= 0.97 and ok_rate: break
        parts.append(best[1]); report[n["id"]].append({"text": s, "heard": best[4], "match": round(best[2], 2), "dur": round(best[3], 2)})
        parts.append(torch.zeros(1, int(0.32 * tts.sr)))
    out = torch.cat(parts[:-1], dim=-1); torchaudio.save(f"out/{n['id']}.wav", out, tts.sr)
    report[n["id"]].append(round(out.shape[-1] / tts.sr, 2)); json.dump(report, open("report.json", "w"), ensure_ascii=False, indent=1)
print("FINI")
