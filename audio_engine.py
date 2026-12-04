#!/usr/bin/env python3
"""
audio_engine.py - Synthesizes expressive Hindi narration using VoiceStudio (OmniVoice GGUF)
with seamless Edge-TTS support for headless CI runners.
"""

import os
import sys
import asyncio
import json
import subprocess
import shutil
import imageio_ffmpeg

FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()

try:
    from voicestudio_engine import synthesize_with_voicestudio, is_voicestudio_available
except ImportError:
    def is_voicestudio_available(): return False
    synthesize_with_voicestudio = None

try:
    import edge_tts
except ImportError:
    edge_tts = None

async def synthesize_sentence_edgetts(text: str, output_path: str, voice: str = "hi-IN-MadhurNeural", rate: str = "-2%"):
    """Synthesize speech with Edge-TTS (with retry for transient network glitches)."""
    if edge_tts is None:
        raise RuntimeError("edge-tts package is not installed.")
    last_err = None
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(text, voice=voice, rate=rate)
            await comm.save(output_path)
            if os.path.exists(output_path) and os.path.getsize(output_path) > 500:
                return
        except Exception as e:
            last_err = e
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Edge-TTS failed after 3 attempts: {last_err}")

def get_audio_duration(file_path: str) -> float:
    """Returns duration in seconds using ffmpeg."""
    cmd = [FFMPEG_EXE, "-i", file_path]
    res = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    import re
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if m:
        h, mins, s = map(float, m.groups())
        return round(h * 3600 + mins * 60 + s, 2)
    return 3.0

def build_narration_track(
    beats: list,
    output_dir: str,
    engine: str = "voicestudio",
    voice: str = "hi-IN-MadhurNeural",
    force_resynth: bool = False
) -> tuple[str, list]:
    """
    Synthesizes each beat using VoiceStudio (when requested and available) or Edge-TTS,
    calculates timestamps, and merges into master audio.

    force_resynth=True: deletes any cached beat audio and re-synthesizes from scratch.
    """
    os.makedirs(output_dir, exist_ok=True)
    timed_beats = []
    current_time = 0.0
    concat_list = os.path.join(output_dir, "concat_audio.txt")
    file_entries = []

    use_vs = (engine == "voicestudio") and is_voicestudio_available()
    print(f"[AUDIO] Engine: {'VoiceStudio OmniVoice' if use_vs else 'Edge-TTS'}")

    for idx, beat in enumerate(beats):
        beat_audio_name = f"beat_{idx:02d}.mp3"
        beat_audio_path = os.path.join(output_dir, beat_audio_name)

        # Prioritize Hindi Devanagari text for natural pronunciation
        script_text = beat.get("text_hindi") or beat["text"]

        # Clear stale cache if forced or if file is suspiciously small
        min_cache_bytes = 5000 if use_vs else 1000
        if force_resynth and os.path.exists(beat_audio_path):
            os.remove(beat_audio_path)
            print(f"[AUDIO] Cleared cached beat_{idx:02d} for fresh synthesis.")
        elif os.path.exists(beat_audio_path) and os.path.getsize(beat_audio_path) < min_cache_bytes:
            print(f"[AUDIO] Stale/small beat_{idx:02d} detected ({os.path.getsize(beat_audio_path)} bytes) — re-synthesizing.")
            os.remove(beat_audio_path)

        if not (os.path.exists(beat_audio_path) and os.path.getsize(beat_audio_path) > 1000):
            success = False
            if use_vs:
                print(f"[AUDIO] Synthesizing beat {idx} via VoiceStudio: {script_text[:60]}...")
                try:
                    success = synthesize_with_voicestudio(
                        text=script_text,
                        output_path=beat_audio_path,
                        language="Hindi"
                    )
                except Exception as e:
                    print(f"[!] VoiceStudio error on beat {idx}: {e}")
                    success = False

            if not success:
                print(f"[AUDIO] Synthesizing beat {idx} via Edge-TTS: {script_text[:60]}...")
                asyncio.run(synthesize_sentence_edgetts(script_text, beat_audio_path, voice=voice))
        else:
            print(f"[AUDIO] Using cached beat_{idx:02d}.mp3")

        dur = get_audio_duration(beat_audio_path)
        start_t = current_time
        end_t = current_time + dur

        timed_beats.append({
            "id": idx,
            "text": script_text,
            "text_hindi": beat.get("text_hindi", script_text),
            "scene": beat.get("scene", f"scene_{idx}"),
            "keyword": beat.get("keyword"),
            "sublabel": beat.get("sublabel"),
            "start_time": round(start_t, 2),
            "end_time": round(end_t, 2),
            "duration": round(dur, 2),
            "audio_file": beat_audio_path
        })

        escaped_file = os.path.abspath(beat_audio_path).replace(chr(92), "/")
        file_entries.append(f"file '{escaped_file}'")
        current_time = end_t

    # Write concat list
    with open(concat_list, "w", encoding="utf-8") as f:
        f.write("\n".join(file_entries))

    # Merge via ffmpeg
    master_audio = os.path.join(output_dir, "master_narration.mp3")
    cmd = [
        FFMPEG_EXE, "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", concat_list,
        "-c", "copy",
        master_audio
    ]
    subprocess.run(cmd, capture_output=True, check=True)

    return master_audio, timed_beats

if __name__ == "__main__":
    from mythology_scriptwriter import get_story
    story = get_story("karna_secret")
    test_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "temp", "voice_test")
    master, timed = build_narration_track(story["beats"][:2], test_dir, engine="voicestudio", force_resynth=True)
    print("Master audio created:", master)
    for b in timed:
        print(f"  Beat {b['id']}: {b['duration']:.1f}s - {b['text'][:40]}")
