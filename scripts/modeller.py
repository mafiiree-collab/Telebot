"""Ses tanıma modelleri: hepsi aynı arayüzle çalışır (model.transcribe → segmentler).

Anahtar          Ne                                   Nasıl çalışır
large-v3 vb.     OpenAI Whisper (genel)               faster-whisper
large-v3-tr      Whisper large-v3 Türkçe (oguzhangokboru)  faster-whisper (hazır CTranslate2)
buzz-tr/buzz-uz  BuzzASR (large-v3'ün dile özel hali) ilk kullanımda CTranslate2'ye çevrilir, önbelleğe yazılır
omni-*           Meta Omnilingual ASR (1600+ dil)     ses sessizliklerden ≤30 sn parçalara bölünür
oto              Dile göre en iyisi                   TR → buzz-tr, UZ → buzz-uz
"""
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ORNEK = 16000
KLASOR = Path(os.environ.get("MODEL_KLASOR") or Path.home() / ".cache" / "sm")

TANIM = {
    "large-v3":       {"tur": "whisper", "ad": "large-v3"},
    "large-v3-turbo": {"tur": "whisper", "ad": "large-v3-turbo"},
    "large-v2":       {"tur": "whisper", "ad": "large-v2"},
    "medium":         {"tur": "whisper", "ad": "medium"},
    "small":          {"tur": "whisper", "ad": "small"},
    "large-v3-tr":    {"tur": "whisper", "ad": "oguzhangokboru/whisper-large-v3-tr", "tek_dil": "tr"},
    "buzz-tr":        {"tur": "donustur", "hf": "BuzzASR/turkish", "tek_dil": "tr",
                       "ek": {"no_repeat_ngram_size": 3, "repetition_penalty": 1.2}},
    "buzz-uz":        {"tur": "donustur", "hf": "BuzzASR/uzbek", "tek_dil": "uz",
                       "ek": {"no_repeat_ngram_size": 3, "repetition_penalty": 1.2}},
    "omni-ctc-1b":    {"tur": "omni", "kart": "omniASR_CTC_1B_v2"},
    "omni-llm-1b":    {"tur": "omni", "kart": "omniASR_LLM_1B_v2", "dil_kosullu": True},
}
OTO = {"tr": "buzz-tr", "uz": "buzz-uz"}
GENEL_WHISPER = {"large-v3", "large-v3-turbo", "large-v2", "medium", "small"}  # Arapça/dil tespiti iyi olanlar


def gecerli(anahtar):
    return anahtar == "oto" or anahtar in TANIM


def _pip(*paketler, ek=()):
    print("Kuruluyor:", " ".join(paketler))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *ek, *paketler], check=True)


def _donustur(hf, hedef: Path):
    """Hugging Face'teki Whisper ince ayarını faster-whisper'ın formatına (CTranslate2, int8) çevirir."""
    if (hedef / "model.bin").exists():
        return
    print(f"{hf} ilk kez hazırlanıyor (indir + çevir, bir kere yapılır)…")
    _pip("torch", ek=("--index-url", "https://download.pytorch.org/whl/cpu"))
    _pip("transformers>=4.40", "accelerate")
    from huggingface_hub import snapshot_download
    import ctranslate2
    kaynak = snapshot_download(hf, allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model"])
    kopya = [f for f in ("tokenizer.json", "preprocessor_config.json") if (Path(kaynak) / f).exists()]
    gecici = hedef.with_name(hedef.name + ".tmp")
    ctranslate2.converters.TransformersConverter(kaynak, copy_files=kopya).convert(
        str(gecici), quantization="int8", force=True)
    gecici.rename(hedef)


class WhisperSarici:
    """faster-whisper modeli; modele özel ayarları (ör. tekrar cezası) kendisi ekler."""

    def __init__(self, ad, ek=None):
        from faster_whisper import WhisperModel
        self.ek = ek or {}
        self.m = WhisperModel(ad, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4,
                              download_root=str(KLASOR / "hf"))

    def transcribe(self, ses, **ayar):
        return self.m.transcribe(ses, **{**ayar, **self.ek})

    def detect_language(self, audio):
        return self.m.detect_language(audio=audio)


class OmniSarici:
    """Meta Omnilingual: en fazla ~40 sn ses alır; sessizliklerden bölüp sırayla çevirir.
    Zaman bilgisi parça düzeyindedir (her parça birkaç saniye ile 30 sn arası)."""

    DIL = {"tr": ["tur_Latn"], "uz": ["uzn_Latn", "uzb_Latn"]}

    def __init__(self, kart, dil_kosullu):
        try:
            from omnilingual_asr.models.inference.pipeline import ASRInferencePipeline
        except ImportError:
            _pip("omnilingual-asr")
            from omnilingual_asr.models.inference.pipeline import ASRInferencePipeline
        self.kart, self.dil_kosullu = kart, dil_kosullu
        self.p = ASRInferencePipeline(model_card=kart)

    def _dil_kodu(self, dil):
        adaylar = self.DIL.get(dil, [])
        try:
            from omnilingual_asr.models.wav2vec2_llama.lang_ids import supported_langs
            for a in adaylar:
                if a in supported_langs:
                    return a
        except Exception:
            pass
        return adaylar[0] if adaylar else None

    def transcribe(self, ses, language=None, **_):
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        parcalar = get_speech_timestamps(ses, VadOptions(max_speech_duration_s=28, min_silence_duration_ms=400))
        # Kısa parçaları birleştir (≤ 28 sn)
        birlesik = []
        for p in parcalar:
            if birlesik and (p["end"] - birlesik[-1]["start"]) <= 28 * ORNEK and p["start"] - birlesik[-1]["end"] < ORNEK:
                birlesik[-1]["end"] = p["end"]
            else:
                birlesik.append(dict(p))
        kod = self._dil_kodu(language) if self.dil_kosullu else None
        bilgi = SimpleNamespace(duration=len(ses) / ORNEK, all_language_probs=[])

        def uret():
            with tempfile.TemporaryDirectory() as tmp:
                for i in range(0, len(birlesik), 4):
                    grup = birlesik[i:i + 4]
                    yollar = []
                    for k, p in enumerate(grup):
                        yol = Path(tmp) / f"p{i + k}.wav"
                        with wave.open(str(yol), "wb") as w:
                            w.setnchannels(1)
                            w.setsampwidth(2)
                            w.setframerate(ORNEK)
                            w.writeframes((np.clip(ses[p["start"]:p["end"]], -1, 1) * 32767).astype("<i2").tobytes())
                        yollar.append(str(yol))
                    ayar = {"batch_size": len(yollar)}
                    if kod:
                        ayar["lang"] = [kod] * len(yollar)
                    sonuc = self.p.transcribe(yollar, **ayar)
                    for p, metin in zip(grup, sonuc):
                        metin = metin.get("text", "") if isinstance(metin, dict) else str(metin)
                        yield SimpleNamespace(start=p["start"] / ORNEK, end=p["end"] / ORNEK, text=" " + metin.strip())
        return uret(), bilgi


_onbellek = {}


def yukle(anahtar):
    """Model anahtarına göre (bir kere) yükler."""
    if anahtar in _onbellek:
        return _onbellek[anahtar]
    t = TANIM[anahtar]
    print(f"Model yükleniyor: {anahtar}")
    if t["tur"] == "whisper":
        m = WhisperSarici(t["ad"], t.get("ek"))
    elif t["tur"] == "donustur":
        hedef = KLASOR / anahtar
        hedef.parent.mkdir(parents=True, exist_ok=True)
        _donustur(t["hf"], hedef)
        m = WhisperSarici(str(hedef), t.get("ek"))
    else:
        m = OmniSarici(t["kart"], t.get("dil_kosullu", False))
    _onbellek[anahtar] = m
    return m


def yardimci():
    """Dil tespiti ve ayet bulma için her zaman genel large-v3 (tek dile özel modeller Arapçayı iyi tanımaz)."""
    return yukle("large-v3")


def ayet_modeli(anahtar):
    return yukle(anahtar) if anahtar in GENEL_WHISPER else yardimci()


def dil_ayirici():
    """Arapça okuyuşu konuşmadan ayırmak için hızlı model (Whisper small; large-v3'ten ~8 kat hızlı).
    Ses dilini tanımak, yazıya dökmekten çok daha kolaydır; small bu iş için yeterli."""
    try:
        return yukle("small")
    except Exception as e:
        print("Hızlı dil modeli yüklenemedi, büyük model kullanılacak:", e)
        return None


def tek_dil(anahtar):
    return TANIM.get(anahtar, {}).get("tek_dil")
