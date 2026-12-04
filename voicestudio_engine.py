"""
voicestudio_engine.py - VoiceStudio (OmniVoice GGUF) Integration for Indian Mythology Reels.
Synthesizes natural, rich, human-sounding Hindi narration with zero robotic artifacts.
Directly modelled on the reference implementation from bio_voicestudio.py which produced
test_voicestudio.mp3.
"""

import os
import sys
import shutil
import subprocess
import time

VOICESTUDIO_DIR = os.path.expandvars(r"%LOCALAPPDATA%\Programs\VoiceStudio")
OMNIVOICE_BIN = os.path.join(VOICESTUDIO_DIR, "resources", "bin", "omnivoice-tts-windows-x86_64.exe")

# Model paths
MODELS_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "VoiceStudio", "models"))
BASE_MODEL = os.path.join(MODELS_DIR, "omnivoice-base-Q4_K_M.gguf")
TOKENIZER_MODEL = os.path.join(MODELS_DIR, "omnivoice-tokenizer-Q4_K_M.gguf")

DEFAULT_INSTRUCT = {
    "Hindi": "male, low pitch, middle-aged, indian accent",
    "Hinglish": "male, low pitch, middle-aged, indian accent",
    "English": "male, low pitch, middle-aged, british accent",
    "English-India": "male, low pitch, middle-aged, indian accent"
}

# 16 diffusion steps matched exactly to test_voicestudio.mp3
VOICE_QUALITY_STEPS = 16

def get_ffmpeg_binary() -> str:
    bin_path = shutil.which("ffmpeg")
    if bin_path:
        return bin_path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

def is_voicestudio_available() -> bool:
    """Check if VoiceStudio binary and GGUF models are ready."""
    return (
        os.path.exists(OMNIVOICE_BIN)
        and os.path.exists(BASE_MODEL)
        and os.path.exists(TOKENIZER_MODEL)
        and os.path.getsize(BASE_MODEL) > 300_000_000
        and os.path.getsize(TOKENIZER_MODEL) > 200_000_000
    )

def synthesize_with_voicestudio(
    text: str,
    output_path: str,
    language: str = "Hindi",
    instruct: str | None = None,
    steps: int | None = None
) -> bool:
    """
    Synthesizes speech using VoiceStudio's OmniVoice engine.
    Produces rich, natural, human-sounding speech from Hindi Devanagari text.
    Matches test_voicestudio.mp3 exactly.
    """
    if not is_voicestudio_available():
        raise RuntimeError("VoiceStudio engine or models are not ready.")

    actual_steps = steps if steps is not None else VOICE_QUALITY_STEPS
    bin_dir = os.path.dirname(OMNIVOICE_BIN)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    # Target wav file for direct synthesis
    temp_wav = output_path
    needs_mp3_conversion = output_path.lower().endswith(".mp3")
    if needs_mp3_conversion:
        temp_wav = output_path + ".wav"

    cmd = [
        OMNIVOICE_BIN,
        "--model", BASE_MODEL,
        "--codec", TOKENIZER_MODEL,
        "--steps", str(actual_steps),
        "-o", os.path.abspath(temp_wav),
        "--lang", "Hindi" if language in ["Hindi", "hi", "Hinglish"] else "English"
    ]

    instruction = instruct or DEFAULT_INSTRUCT.get(language, DEFAULT_INSTRUCT["Hindi"])
    cmd.extend(["--instruct", instruction])

    clean_text = text.strip()
    if not clean_text:
        return False

    print(f"[*] VoiceStudio synthesizing ({language}, steps={actual_steps}): {clean_text[:60]}... ({len(clean_text)} chars)")
    t0 = time.time()

    sub_env = os.environ.copy()
    sub_env["GGML_BACKEND"] = "CPU"
    sub_env["OMNIVOICE_GGUF_BACKEND"] = "cpu"

    result = subprocess.run(
        cmd,
        input=clean_text.encode("utf-8"),
        cwd=bin_dir,
        env=sub_env,
        capture_output=True,
        timeout=600
    )

    if result.returncode != 0:
        err = result.stderr.decode('utf-8', errors='replace')
        print(f"[!] VoiceStudio error: {err[-400:]}")
        return False

    elapsed = time.time() - t0
    print(f"[*] VoiceStudio generated in {elapsed:.1f}s")

    # Encode to high quality clean MP3 (transparent, identical to bio_voicestudio.py)
    if needs_mp3_conversion:
        ffmpeg_bin = get_ffmpeg_binary()
        convert_cmd = [
            ffmpeg_bin, "-y",
            "-i", temp_wav,
            "-b:a", "192k",
            "-ar", "44100",
            output_path
        ]
        conv_res = subprocess.run(convert_cmd, capture_output=True)
        if os.path.exists(temp_wav):
            try:
                os.remove(temp_wav)
            except Exception:
                pass
        if conv_res.returncode != 0:
            print(f"[!] FFmpeg conversion failed: {conv_res.stderr.decode('utf-8', errors='replace')}")
            return False

    return os.path.exists(output_path) and os.path.getsize(output_path) > 1000

if __name__ == "__main__":
    test_out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "temp", "test_voicestudio_check.mp3")
    ok = synthesize_with_voicestudio(
        "कुरुक्षेत्र का युद्ध शुरू होने से पहले, एक योद्धा सिर्फ तीन बाण लेकर आया था।",
        test_out
    )
    print("VoiceStudio test success:", ok)
