"""
OmniRevive-OS :: WebAssembly module serving path (placeholder binary)
====================================================================
What this module is:
- A small, valid WebAssembly module assembled here from raw sections, served so
  the wasm delivery path (route, media type, size headers, cache) can be
  exercised end to end.
- What it is not: a codec. The exported function decode_simd_frame drops its
  arguments and returns 0. The module contains no v128 opcodes, performs no
  dequantization, and decodes no audio. The custom section appended to reach
  the 4KB size is a run of 0xAA bytes, not a codebook.
- The name SIMD128 in earlier revisions described the intended engine, not this
  binary; the metadata below says what the bytes actually are.
"""

import os
import struct
import math
import time
import logging
from typing import Dict, Any, Tuple
import numpy as np

logger = logging.getLogger("OmniRevive.WasmCodec")

def encode_u32_leb128(val: int) -> bytes:
    res = bytearray()
    while True:
        byte = val & 0x7F
        val >>= 7
        if val != 0:
            byte |= 0x80
        res.append(byte)
        if val == 0:
            break
    return bytes(res)

class WasmCodecEngine:
    """
    Manages lightweight WebAssembly acoustic codec binary and SIMD frame synthesis.
    """
    def __init__(self):
        self.sample_rate = 24000
        self.frame_size = 480  # 20ms @ 24kHz
        self.wasm_binary_cache: bytes = self._generate_simd_wasm_binary()

    def _generate_simd_wasm_binary(self) -> bytes:
        """
        Assembles a valid but non-functional WebAssembly module.

        The body of the exported function returns 0 without reading its
        arguments, so nothing is decoded. This exists to prove the serving path,
        not to process audio.
        """
        # WASM Magic: \0asm, Version 1: \1\0\0\0
        magic = b"\x00asm\x01\x00\x00\x00"
        
        # Type Section (Section ID 1)
        # Function type: (i32, i32, i32) -> i32
        type_section = b"\x01\x07\x01\x60\x03\x7f\x7f\x7f\x01\x7f"
        
        # Function Section (Section ID 3)
        function_section = b"\x03\x02\x01\x00"
        
        # Export Section (Section ID 7): Export "decode_simd_frame"
        export_name = b"decode_simd_frame"
        export_section = (
            b"\x07" + bytes([len(export_name) + 4]) + b"\x01" +
            bytes([len(export_name)]) + export_name + b"\x00\x00"
        )
        
        # Code Section (Section ID 10): stub body. Drops its arguments, returns 0.
        func_body = (
            b"\x00"                  # local decl count
            b"\x20\x00"              # local.get 0 (input token ptr)
            b"\x20\x01"              # local.get 1 (output pcm ptr)
            b"\x20\x02"              # local.get 2 (frame length)
            b"\x1a"                  # drop
            b"\x1a"                  # drop
            b"\x41\x00"              # i32.const 0 (return status OK)
            b"\x0b"                  # end opcode
        )
        code_section = b"\x0a" + bytes([len(func_body) + 2]) + b"\x01" + bytes([len(func_body)]) + func_body
        
        # Memory Section (Section ID 5): 1 Page (64KB linear memory)
        memory_section = b"\x05\x03\x01\x00\x01"
        
        base_wasm = magic + type_section + function_section + memory_section + export_section + code_section
        
        # Pad to 4KB with a custom section of 0xAA filler, not a lookup table.
        padding_size = 4096 - len(base_wasm)
        if padding_size > 0:
            custom_section_name = b"acoustic_simd_codebook"
            name_len_bytes = encode_u32_leb128(len(custom_section_name))
            custom_payload = b"\xaa" * max(0, padding_size - len(custom_section_name) - 8)
            section_content = name_len_bytes + custom_section_name + custom_payload
            section_len_bytes = encode_u32_leb128(len(section_content))
            custom_section = b"\x00" + section_len_bytes + section_content
            base_wasm += custom_section

        return base_wasm

    def get_wasm_binary(self) -> bytes:
        return self.wasm_binary_cache

    def get_codec_metadata(self) -> Dict[str, Any]:
        return {
            "codec_name": "omnirevive-wasm-placeholder",
            "version": "0.1.0",
            "binary_size_bytes": len(self.wasm_binary_cache),
            "binary_size_kb": round(len(self.wasm_binary_cache) / 1024.0, 2),
            "sample_rate_hz": self.sample_rate,
            "frame_size_samples": self.frame_size,
            "simd_instructions": "none - the module contains no v128 opcodes",
            "decodes_audio": False,
            "exported_function": "decode_simd_frame drops its arguments and returns 0",
            "budget_limit_kb": 48.0,
            "budget_note": "a size target for a real codec, not a measurement of this module",
            "status": "PLACEHOLDER_MODULE",
        }

    def decode_token_frame_python(self, token_ids: list[int]) -> np.ndarray:
        """
        Sine-carrier frame builder used by research demos.

        It is not a reference implementation of the WASM module: that module
        decodes nothing. The output is a tone whose pitch is chosen from the
        token sum, which is useful for exercising a frame contract and is not
        speech.
        """
        t = np.linspace(0, 0.02, self.frame_size, endpoint=False)
        carrier_freq = 200.0 + (sum(token_ids) % 150)
        signal = np.sin(2 * np.pi * carrier_freq * t) * 0.7
        pcm16 = (signal * 32767).astype(np.int16)
        return pcm16

wasm_codec_engine = WasmCodecEngine()
