"""Downloads the voice and speech-to-text models once. Run by Start-Simba.bat."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def voice():
    if not (HERE / "voices" / "en_US-ryan-medium.onnx").exists():
        (HERE / "voices").mkdir(exist_ok=True)
        subprocess.run([sys.executable, "-m", "piper.download_voices", "en_US-ryan-medium",
                        "--data-dir", str(HERE / "voices")], check=True)


def speech_to_text():
    from faster_whisper import WhisperModel
    for name in ("tiny.en", "base.en"):
        WhisperModel(name, device="cpu", compute_type="int8")


if __name__ == "__main__":
    failed = False
    for step in (voice, speech_to_text):
        print(f"Getting {step.__name__.replace('_', ' ')} ...", flush=True)
        try:
            step()
        except Exception as error:
            failed = True
            print(f"  That did not work: {error}\n  Simba will still start. Run this again later.")
    sys.exit(failed)
