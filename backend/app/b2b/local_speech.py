"""Render speech with the open-source eSpeak NG engine, without network access."""

import ctypes
import io
import sys
import wave
from pathlib import Path

from espeakng_loader import get_data_path, get_library_path


def synthesize_wav(text: str, language: str) -> bytes:
    engine = ctypes.CDLL(get_library_path())
    # Synchronous retrieval keeps all callbacks on this worker process.
    engine.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    engine.espeak_Initialize.restype = ctypes.c_int
    engine.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    engine.espeak_SetVoiceByName.restype = ctypes.c_int
    callback_t = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)
    engine.espeak_SetSynthCallback.argtypes = [callback_t]
    engine.espeak_Synth.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint, ctypes.c_int,
                                    ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    engine.espeak_Synth.restype = ctypes.c_int
    rate = engine.espeak_Initialize(2, 50, str(Path(get_data_path()).parent).encode(), 0x8000)
    if rate <= 0 or engine.espeak_SetVoiceByName(language.encode("ascii")) != 0:
        raise RuntimeError("Local speech voice unavailable")
    samples = bytearray()

    @callback_t
    def collect(audio, count, events):
        if audio and count > 0:
            samples.extend(ctypes.string_at(audio, count * 2))
        return 0

    engine.espeak_SetSynthCallback(collect)
    source = ctypes.create_string_buffer(text.encode("utf-8"))
    if engine.espeak_Synth(source, len(source), 0, 1, 0, 1, None, None) != 0 or not samples:
        raise RuntimeError("Local synthesis failed")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(samples)
    return output.getvalue()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"en", "hi", "te"}:
        raise SystemExit(2)
    sys.stdout.buffer.write(synthesize_wav(sys.stdin.buffer.read().decode("utf-8"), sys.argv[1]))
