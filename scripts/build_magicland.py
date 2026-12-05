"""Prepare a local Windows 11 build from the supplied Magicland disc."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import wave
import zipfile


from project_paths import BUILD, CACHE, DISC_INPUTS, GAME, ROOT


DISC = DISC_INPUTS / "FunSchool6_Extracted"
DISC_DIRS = ("Art", "FS6MENU", "Language", "Maths", "menugfx", "Music", "Physics")
SECTOR_BYTES = 2352

# Archive group, installed executable, SHA-256, drive probe offset, WinMM name offset.
EXECUTABLES = (
    (1, "Magic.exe", "feb9b76d62c31307af50bc3546c0bfbcb35407d00598f24ac20cd174ef085f4e", 0x524, 0x10D2C),  # pragma: allowlist secret
    (2, "Art/Art.exe", "42aa26842cd7fd37d58cba2d64c5513305ec425fae6aebb1d577a7abde73fe43", 0xD64, 0x2CEBA),  # pragma: allowlist secret
    (3, "Language/Language.exe", "dc1e1b3bda8c1e4d5fc72705d4865d2e41b1cd957215243ab58957b5ca2a1c98", 0x1E6B4, 0x32166),  # pragma: allowlist secret
    (4, "Maths/WEB.exe", "d10c8ea9f5a48bec4b18cd2bc2159f7912052b7c49aa6f74d9ca0d5585965fcd", 0x4D38, 0x4554E),  # pragma: allowlist secret
    (5, "Physics/PHYSICS.exe", "24443610444e3bcc3d581fa4bdbd25f93f62186215d83c358e2b0b4dc43bcefb", 0x21E36, 0x2FA0C),  # pragma: allowlist secret
    (6, "Music/music.exe", "1acf0b6f224e52c0e33298baf850867c5dc33abe309061441114939870a6ef5d", 0x61D4, 0x31770),  # pragma: allowlist secret
)
# Existing import thunk offsets in .text. The hashes above pin these targets.
# GetModuleFileNameA, SetCurrentDirectoryA, CreateFileA, CloseHandle.
FILE_THUNKS = {
    "Magic.exe": (0xE074, 0xE026, 0x88C4, 0x88A6),
    "Art/Art.exe": (0x23CF4, 0x23CA0, 0x1CEDA, 0x1CEBC),
    "Language/Language.exe": (0x284FC, 0x284AE, 0x216EC, 0x216E0),
    "Maths/WEB.exe": (0x40098, 0x40044, 0x37CDA, 0x37CB6),
    "Physics/PHYSICS.exe": (0x2AE42, 0x2ADF4, 0x22774, 0x22762),
    "Music/music.exe": (0x24EA4, 0x24E50, 0x1CA40, 0x1CA34),
}
# Root-relative asset strings and their offsets in the pinned disc binaries.
ROOT_ASSET_PATHS = {
    "Magic.exe": (
        0xEA40, 0xEA58, 0xEA74, 0xEA90, 0xEAAC, 0xEAC8,
        0xEAE4, 0xEB00, 0xEB1C,
    ),
    "Maths/WEB.exe": (0x42BC8, 0x42BDC),
}
# File offsets of CLI/STI pairs around locked graphics-buffer operations.
# The executable hashes above pin these offsets to the original disc build.
GRAPHICS_INTERRUPT_PAIRS = {
    "Magic.exe": ((0x3CEF, 0x3D67), (0x434D, 0x4393), (0x48B6, 0x48FC), (0x4DF9, 0x4E3F), (0x5675, 0x56B5)),
    "Art/Art.exe": ((0x1391, 0x1409), (0x2229, 0x226C), (0x241A, 0x245A), (0x189D1, 0x18A46)),
    "Language/Language.exe": (
        (0x14F5, 0x156A), (0x1ECDE, 0x1ED56), (0x1F177, 0x1F1CB),
        (0x1F8E6, 0x1F92C), (0x1FC6E, 0x1FCAE), (0x20019, 0x2005F),
    ),
    "Maths/WEB.exe": ((0xEC50, 0xECC8), (0xF237, 0xF27D), (0xFAEE, 0xFB2E), (0x14E37, 0x14E7D)),
    "Physics/PHYSICS.exe": ((0x145E3, 0x14620), (0x19E07, 0x19E7C), (0x20D20, 0x20D6F), (0x20F14, 0x20F63)),
    "Music/music.exe": ((0x6801, 0x6879), (0x750E, 0x7551)),
}
PACKAGES = {
    "idecomp.zip": (
        "https://codeload.github.com/lephilousophe/idecomp/zip/bd2b77624b96bb2a4f347518d087126759296a03",
        "1a8ae7d09ae20db1c155db38190e186fa77813a00d2cef687ef5c59f0dd8cce6",  # pragma: allowlist secret
    ),
    "cnc-ddraw.zip": (
        "https://github.com/FunkyFr3sh/cnc-ddraw/releases/download/v7.1.0.0/cnc-ddraw.zip",
        "0b13ab89a64c9918189b1dadd449ef6ed3cb3b7b19cabd96d8adbd95505bb908",  # pragma: allowlist secret
    ),
    "DirectWinMM.zip": (
        "https://github.com/Jione/Direct-WinMM/releases/download/v2.3.2/DirectWinMM-x86-v2.3.2.zip",
        "56a7a4a529b1b700dc1ce1483971ef1336798da5f2b48a4115938ff0b42b8813",  # pragma: allowlist secret
    ),
}


def unzip_dependencies(destination):
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in PACKAGES.items():
        package = CACHE / name
        cached = package.exists()
        if cached:
            data = package.read_bytes()
        else:
            print(f"Downloading {name}.", flush=True)
            with urlopen(url, timeout=30) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Dependency hash mismatch for {package}")
        if not cached:
            # Publish a complete copy to the cache after validation.
            with tempfile.TemporaryDirectory(dir=CACHE) as download:
                staged = Path(download) / name
                staged.write_bytes(data)
                try:
                    staged.rename(package)
                except FileExistsError:
                    pass
        with zipfile.ZipFile(package) as archive:
            archive.extractall(destination / package.stem)


def extract_payload(dependencies, destination, disc):
    extractor, = (dependencies / "idecomp").glob("*/idecomp.py")
    with (dependencies / "extract.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [sys.executable, str(extractor), "-C", str(destination), str(disc / "_SETUP.1")],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if result.returncode:
        raise ValueError((dependencies / "extract.log").read_text(errors="replace"))


def copy_files(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for file in source.iterdir():
        shutil.copy2(file, destination / file.name)


def relative_x86(opcode, source, target):
    # Source and target are file offsets within the same .text section.
    return opcode + struct.pack("<i", target - source - 5)


def patch_local_disc(binary, location, probe):
    physics = location == "Physics/PHYSICS.exe"
    menu = location == "Magic.exe"
    entry = probe - (0xFE if physics else 0xF6)
    scan = probe - 0x94
    stub = probe - 0x64
    save_disc_drive = probe + (0x72 if physics else 0x79)
    prologue = binary[entry : entry + 9]
    module_name, set_directory, create_file, close_handle = FILE_THUNKS[location]

    # Set the working directory before the original probe saves its install
    # path. Use existing import thunks so the new code needs no PE relocations.
    reserve = bytes.fromhex("81 ec 04 01 00 00")  # sub esp, MAX_PATH
    release = bytes.fromhex("81 c4 04 01 00 00")  # add esp, MAX_PATH
    # GetModuleFileNameA(NULL, buffer, MAX_PATH).
    code = bytearray(reserve + bytes.fromhex("89 e2 68 04 01 00 00 52 6a 00"))
    code += relative_x86(b"\xe8", stub + len(code), module_name)
    code += bytes.fromhex("85 c0 74 00 3d 04 01 00 00 73 00")  # Reject zero or a truncated name.
    fail_jumps = [len(code) - 9, len(code) - 2]
    # Walk backwards from the filename and terminate after the directory slash.
    code += bytes.fromhex("48 78 00")  # dec eax; js failure
    fail_jumps.append(len(code) - 2)
    code += bytes.fromhex("80 3c 04 5c 75 f7")  # Scan for a backslash.
    code += bytes.fromhex("c6 44 04 01 00 54")  # Terminate the path and pass it to SetCurrentDirectoryA.
    code += relative_x86(b"\xe8", stub + len(code), set_directory)
    code += bytes.fromhex("85 c0 74 00")
    fail_jumps.append(len(code) - 2)
    code += release + prologue
    code += relative_x86(b"\xe9", stub + len(code), entry + len(prologue))
    for jump in fail_jumps:
        code[jump + 1] = len(code) - jump - 2
    code += release + b"\x31\xc0\xc3"  # Return FALSE if the directory could not be set.

    # The original code has the install drive in EAX at the start of the scan.
    # Pass it straight to the existing disc-drive store.
    binary[entry : entry + len(prologue)] = relative_x86(b"\xe9", entry, stub) + b"\x90" * 4
    binary[scan : scan + 5] = relative_x86(b"\xe9", scan, save_disc_drive)
    binary[stub : stub + len(code)] = code

    # The second copy initializes the ID path on the stack. Activities run one
    # folder below the disc ID.
    old_id = b"c:\\fs6_4-7.id\0" if menu else b"c:\\fs6_6-9.id\0"
    local_id = b".\\fs6_4-7.id\0\0" if menu else b"..\\fs6_6-9.id\0"
    id_offset = binary.rindex(old_id)
    binary[id_offset : id_offset + len(old_id)] = local_id

    # OpenFile's OFSTRUCT limits the resolved filename to 127 bytes. Use
    # CreateFileA for the local ID check, opening with zero requested access.
    check = save_disc_drive + 5
    tail = probe + (0xA0 if physics else 0xB1 if location in {"Magic.exe", "Art/Art.exe"} else 0xA7)
    epilogue = tail + 0x43
    id_probe = bytearray(bytes.fromhex("31 c0 50 50 6a 03 50 6a 07 50"))
    id_probe += b"\x8d\x4d" + (b"\xec" if physics else b"\xf0") + b"\x51"
    id_probe += relative_x86(b"\xe8", tail + len(id_probe), create_file)
    id_probe += bytes.fromhex("83 f8 ff 74 0d 50")
    id_probe += relative_x86(b"\xe8", tail + len(id_probe), close_handle)
    id_probe += bytes.fromhex("b8 01 00 00 00 eb 02 31 c0")
    id_probe += relative_x86(b"\xe9", tail + len(id_probe), epilogue)
    binary[check : check + 5] = relative_x86(b"\xe9", check, tail)
    binary[tail : tail + len(id_probe)] = id_probe

    for offset in ROOT_ASSET_PATHS.get(location, ()):
        end = binary.index(0, offset) + 1
        rooted = bytes(binary[offset:end])
        if menu:
            binary[offset:end] = rooted[1:] + b"\0"
        else:
            # These shared assets live beside the activity directory.
            binary[offset:end + 2] = b".." + rooted

    if menu:
        # The menu already builds an absolute activity path for CreateProcess.
        # Use its directory for chdir as well. This skips the drive-root path
        # construction after popping its first argument.
        root_path = 0x3720
        change_directory = 0x3749
        binary[root_path:root_path + 7] = (
            b"\x58" + relative_x86(b"\xe9", root_path + 1, change_directory) + b"\x90"
        )
        binary[change_directory:change_directory + 6] = bytes.fromhex("8d 85 2c f8 ff ff")


def patch_startup_playback(binary):
    # Reuse the game's DirectSound WAV loader. The pinned executable has raw
    # padding after .text and room for two pointers after its zero-filled .bss.
    text_header, bss_header = 0x178, 0x1A0
    text_size, text_rva, text_raw_size, text_raw = struct.unpack_from("<4I", binary, text_header + 8)
    bss_size, bss_rva = struct.unpack_from("<2I", binary, bss_header + 8)
    if (
        (text_size, text_rva, text_raw_size, text_raw) != (0xDCD0, 0x1000, 0xDE00, 0x400)
        or (bss_size, bss_rva) != (0x261C, 0xF000)
        or binary[text_header : text_header + 8] != b".text\0\0\0"
        or binary[bss_header : bss_header + 8] != b".bss\0\0\0\0"
    ):
        raise ValueError("Unexpected Magic.exe sections for startup sound")

    padding = text_raw + text_size
    path_rva = text_rva + text_size
    wav_data = bss_rva + bss_size
    sound = wav_data + 4
    code = bytearray(b"Music\\Track02.wav\0")

    def begin():
        start = padding + len(code)
        # Save EBX and use the address after CALL as a base for data and IAT
        # references. The new code needs no absolute-address fixups.
        code.extend(bytes.fromhex("53 e8 00 00 00 00 5b"))
        return start, start + text_rva - text_raw + 6

    def call(target):
        code.extend(relative_x86(b"\xe8", padding + len(code), target))

    def finish(skip_jumps=()):
        for jump in skip_jumps:
            code[jump + 1] = len(code) - jump - 2
        code.extend(b"\x5b\xc3")  # pop ebx; ret

    load, base = begin()
    # Probe the local track before using the legacy WAV loader, which reports
    # missing assets in a dialog. Data-only installations have no CD tracks.
    code += bytes.fromhex("6a 00 6a 00 6a 03 6a 00 6a 01 6a 00 8d 83")
    code += struct.pack("<i", path_rva - base) + b"\x50"
    call(FILE_THUNKS["Magic.exe"][2])  # CreateFileA
    code += bytes.fromhex("83 f8 ff")
    missing = len(code)
    code += bytes.fromhex("74 00 50")
    call(FILE_THUNKS["Magic.exe"][3])  # CloseHandle
    code += b"\x8d\x83" + struct.pack("<i", path_rva - base) + b"\x50"
    call(0x66D)  # Read the WAV into fixed GlobalAlloc memory.
    code += bytes.fromhex("83 c4 04 89 83") + struct.pack("<i", wav_data - base)
    code += b"\x85\xc0"
    unreadable = len(code)
    code += bytes.fromhex("74 00 50")
    call(0x7ADC)  # Create a DirectSound buffer from the WAV.
    code += bytes.fromhex("83 c4 04 89 83") + struct.pack("<i", sound - base)
    finish((missing, unreadable))

    play, base = begin()
    code += b"\x8b\x83" + struct.pack("<i", sound - base) + b"\x85\xc0"
    no_sound = len(code)
    code += bytes.fromhex("74 00 8b 50 10 85 d2")  # Load and check the DirectSound buffer.
    no_buffer = len(code)
    code += bytes.fromhex("74 00 50 68")
    # Track 02 starts with over 0.8 seconds of digital silence. Seek past that
    # portion of the original 44.1 kHz, 16-bit stereo data before playing it.
    code += struct.pack("<I", 44100 * 4 * 8 // 10)
    code += bytes.fromhex("52 8b 0a ff 51 34")  # buffer->SetCurrentPosition
    call(0x78D0)  # Play the sound using the game's non-looping WAV player.
    code += bytes.fromhex("83 c4 04")
    finish((no_sound, no_buffer))
    start_playback = padding + len(code)
    call(play)
    code.extend(relative_x86(b"\xe9", padding + len(code), 0x1F15))

    stop, base = begin()
    code += bytes.fromhex("31 c0 87 83") + struct.pack("<i", sound - base) + b"\x50"
    call(0x793C)  # Stop playback and rewind.
    call(0x7B24)  # Release the DirectSound buffer and its descriptor.
    code += bytes.fromhex("83 c4 04 31 c0 87 83") + struct.pack("<i", wav_data - base)
    code += b"\x85\xc0"
    no_data = len(code)
    code += bytes.fromhex("74 00 50 ff 93") + struct.pack("<i", 0x1621C - base)  # GlobalFree
    finish((no_data,))

    story_timing = padding + len(code)
    # Give the wizard's entrance and castle reveal more time to reach their
    # sound cues. Recover that time across the rest of the story so the title
    # still begins with its own cue. The Europress frames use their own delay.
    castle_hold_end = 304
    early_story_ms, late_story_ms = 106, 93
    code.extend(b"\xba" + struct.pack("<I", early_story_ms))  # mov edx, early_story_ms
    code.extend(bytes.fromhex("66 81 78 18") + struct.pack("<H", castle_hold_end))
    code.extend(b"\x72\x05\xba" + struct.pack("<I", late_story_ms))  # jb store; mov edx, late_story_ms
    code.extend(bytes.fromhex("89 50 06"))  # Store the interval in the FLC state.
    code.extend(relative_x86(b"\xe9", padding + len(code), 0x7207))

    if text_size + len(code) > text_raw_size or any(binary[padding : padding + len(code)]):
        raise ValueError("Insufficient Magic.exe code padding for startup sound")
    binary[padding : padding + len(code)] = code
    struct.pack_into("<I", binary, text_header + 8, text_size + len(code))
    struct.pack_into("<I", binary, bss_header + 8, bss_size + 8)

    # Preload alongside the other menu WAVs. Start after the first FLC opens,
    # and stop the buffer on both the normal and skipped intro paths.
    hooks = (
        (0x2718, bytes.fromhex("e8 c1 62 00 00"), relative_x86(b"\xe8", 0x2718, load)),
        (0x1D46, bytes.fromhex("e9 ca 01 00 00"),
         relative_x86(b"\xe9", 0x1D46, start_playback)),
        (0x12B6, bytes.fromhex("e8 51 4d 00 00"), relative_x86(b"\xe8", 0x12B6, stop)),
        (0x13D3, bytes.fromhex("e8 34 4c 00 00"), relative_x86(b"\xe8", 0x13D3, stop)),
        (0x7200, bytes.fromhex("c7 40 06 5e 00 00 00"),
         relative_x86(b"\xe9", 0x7200, story_timing) + b"\x90\x90"),
    )
    for offset, expected, replacement in hooks:
        if binary[offset : offset + len(expected)] != expected:
            raise ValueError(f"Unexpected intro sound instruction at Magic.exe+{offset:#x}")
        binary[offset : offset + len(replacement)] = replacement

    old_wait = bytes.fromhex(
        "6a 02 e8 2e 42 00 00 83 c4 04 e8 e9 6c 00 00 a3 c4 10 41 00 "
        "e8 df 6c 00 00 2b 05 c4 10 41 00 3d bc 02 00 00 0f 86 05 00 00 00 "
        "e9 05 00 00 00 e9 e0 ff ff ff"
    )
    if binary[0x1CE6 : 0x1D1A] != old_wait or binary[0x11838 : 0x1183C] != bytes.fromhex("f6 38 01 39"):
        raise ValueError("Unexpected CD startup delay in Magic.exe")
    binary[0x1CE6 : 0x1D1A] = b"\x90" * len(old_wait)
    # Remove the two absolute address relocations for the old busy wait.
    binary[0x11838 : 0x1183C] = bytes(4)


def patch_startup_timing(binary, game):
    # Set the FLC player's fixed-clock flag at the three startup call sites.
    # Advancing from the previous deadline keeps individual presentation delays
    # from accumulating against the intro and book WAVs.
    # A signed elapsed-time check handles the deadline moving ahead of the
    # current tick when the story switches to its longer frame interval.
    patches = (
        (0x1D1A, "6a 01", "6a 05"),  # MAGIC-5.FLC
        (0x1363, "6a 01", "6a 05"),  # ENDMAGIC.FLC
        (0x297F, "6a 09", "6a 0d"),  # FS6MENU/Forintro.flc
        (0x719C, "0f 83 0a 00 00 00", "0f 8d 0a 00 00 00"),  # Compare elapsed time as signed.
        (0x71C5, "83 f8 02", "83 f8 01"),  # Start OPENBOOK.WAV with frame 1.
    )
    for offset, before, after in patches:
        expected = bytes.fromhex(before)
        if binary[offset:offset + len(expected)] != expected:
            raise ValueError(f"Unexpected startup timing instruction at Magic.exe+{offset:#x}")
        binary[offset:offset + len(expected)] = bytes.fromhex(after)

    # Match the Europress sequence, story, and title to the sections of track 02.
    # The book uses the disc's 85 ms interval to align its smoke burst with the
    # effect. Magic.exe subtracts 8 ms from each FLC header's initial delay.
    for name, frames, original_delay, interval in (
        ("MAGIC-5.FLC", 597, 42, 46),
        ("ENDMAGIC.FLC", 99, 71, 90),
        ("FS6MENU/Forintro.flc", 58, 85, 85),
    ):
        path = game / name
        with path.open("r+b") as animation:
            header = animation.read(128)
            if (
                len(header) != 128
                or struct.unpack_from("<HH", header, 4) != (0xAF12, frames)
                or struct.unpack_from("<I", header, 16)[0] != original_delay
            ):
                raise ValueError(f"Unexpected startup animation header in {path}")
            animation.seek(16)
            animation.write(struct.pack("<I", interval + 8))


def patch_english_intro(binary, sound_folder):
    # The opening FLC is phase -1. Send it through the same WAV player as
    # phases 0–6, whose dialogue must still start on the following FLC.
    intro_advance = 0x4A0D
    play_phase_audio = 0x4B04
    phase_relocation = 0x32A18
    skip_intro_cleanup = 0x4C46
    speech_table_operand = 0x4B16
    if (
        binary[intro_advance : intro_advance + 6] != bytes.fromhex("ff 05 fc da 43 00")
        or binary[phase_relocation : phase_relocation + 2] != bytes.fromhex("0f 36")
        or binary[skip_intro_cleanup : skip_intro_cleanup + 6] != bytes.fromhex("0f 84 1c 00 00 00")
        or struct.unpack_from("<I", binary, speech_table_operand)[0] != 0x440688
    ):
        raise ValueError("Unexpected English intro instructions")

    # Shift the WAV names within their existing 70-byte slots. This leaves
    # room for the phase -1 filename after the preceding SPmagx2 path.
    speech_table = 0x29E88
    stride = 70
    shift = 8
    cue = b"snd\\wizintro.wav\0"
    intro_slot = speech_table - stride + shift
    if any(binary[intro_slot : intro_slot + len(cue)]):
        raise ValueError("Unexpected data before the English help audio table")
    binary[intro_slot : intro_slot + len(cue)] = cue
    for index in range(7):
        slot = speech_table + index * stride
        name = binary[slot : slot + stride].split(b"\0", 1)[0]
        binary[slot : slot + stride] = (bytes(shift) + name).ljust(stride, b"\0")
    struct.pack_into("<I", binary, speech_table_operand, 0x440688 + shift)

    binary[intro_advance : intro_advance + 6] = (
        relative_x86(b"\xe9", intro_advance, play_phase_audio) + b"\x90"
    )
    # The jump is relative. Mark the old absolute address fixup as padding.
    struct.pack_into("<H", binary, phase_relocation, 0)
    binary[skip_intro_cleanup : skip_intro_cleanup + 6] = b"\x90" * 6

    # Use the disc's wizard effect for the second half of the opening, as the
    # face turns and pulls its moustache. The unedited FLC runs for 5.7 s.
    with wave.open(str(sound_folder / "Wizspin.wav"), "rb") as source:
        params = source.getparams()
        effect = source.readframes(params.nframes)
    if params.sampwidth != 2:
        raise ValueError("Expected 16-bit PCM for the English wizard effect")
    lead_in_frames = params.framerate * 5 // 2
    with wave.open(str(sound_folder / "wizintro.wav"), "wb") as output:
        output.setparams(params)
        output.writeframes(bytes(lead_in_frames * params.sampwidth * params.nchannels))
        output.writeframes(effect)


def install_game(payload, game, disc):
    for folder in DISC_DIRS:
        shutil.copytree(disc / folder, game / folder)
    shutil.copy2(disc / "fs6_6-9.id", game)
    copy_files(payload / "Group1", game)
    copy_files(payload / "Group2", game / "Art")
    copy_files(payload / "Group6", game / "Music")
    # The English question player joins these samples under a fixed 8-bit WAV
    # header. Copy the original recordings byte for byte.
    copy_files(payload / "Group7", game / "Language/EngSpee")
    copy_files(payload / "Group9", game / "Language/helpsnd")
    copy_files(payload / "Group10", game / "Physics/Palettes")

    language_flc = game / "Language/flc"
    language_flc.mkdir()
    for file in (payload / "Group8").iterdir():
        name = file.name.lower()
        if name == "fall.flc":
            destination = game / "Physics/Anims"
        elif re.fullmatch(r"level[1-5]\.flc", name):
            destination = game / "Maths/GFX"
        else:
            destination = language_flc
        shutil.copy2(file, destination / file.name)

    for group, location, digest, probe, winmm in EXECUTABLES:
        original = payload / f"Group{group}" / Path(location).name
        binary = bytearray(original.read_bytes())
        if hashlib.sha256(binary).hexdigest() != digest:
            raise ValueError(f"Unexpected executable version for {original.name}")

        patch_local_disc(binary, location, probe)
        # WinMM is a system DLL. Give the app-local CD-audio wrapper a unique name.
        binary[winmm : winmm + 9] = b"fs6mm.dll"
        # Windows user-mode code cannot mask hardware interrupts. The graphics
        # buffers are locked by DirectDraw while the original loops run.
        for disable, enable in GRAPHICS_INTERRUPT_PAIRS[location]:
            if (binary[disable], binary[enable]) != (0xFA, 0xFB):
                raise ValueError(f"Unexpected graphics instructions in {original.name}")
            binary[disable] = binary[enable] = 0x90
        if location == "Music/music.exe":
            # The frame loop already advances the saved cursor background slot
            # after Flip. Skip the extra advance at the end of the cursor draw
            # so the restore uses the slot saved for the newly writable page.
            cursor_branch = 0xF726
            if binary[cursor_branch : cursor_branch + 6] != bytes.fromhex("0f 84 26 00 00 00"):
                raise ValueError(f"Unexpected cursor branch in {original.name}")
            # NOP + JMP rel32 keeps the original branch target and length.
            binary[cursor_branch : cursor_branch + 2] = b"\x90\xe9"
        if location == "Magic.exe":
            patch_startup_timing(binary, game)
            patch_startup_playback(binary)
        if location == "Language/Language.exe":
            patch_english_intro(binary, game / "Language/snd")
        (game / location).write_bytes(binary)

    # The main menu asks for the ID from the younger edition when probing the CD.
    shutil.copy2(game / "fs6_6-9.id", game / "fs6_4-7.id")


def prepare_activity_menu_animation(path):
    data = path.read_bytes()
    if len(data) < 128:
        raise ValueError(f"Incomplete FLC header in {path}")
    file_size, file_type, frame_count = struct.unpack_from("<IHH", data)
    first_frame, second_frame = struct.unpack_from("<II", data, 80)
    if (file_size != len(data) or file_type != 0xAF12 or frame_count < 2
            or not 128 <= first_frame < second_frame < file_size):
        raise ValueError(f"Unexpected FLC header in {path}")

    output = bytearray(data[:first_frame])
    offset = first_frame
    previous_payload = b""
    previous_chunks = 0
    # The book alternates between two DirectDraw pages. Replay the preceding
    # frame's pixel updates before each delta so either page reaches this frame.
    # Include the FLC ring frame, which transitions from the last frame to the first.
    for index in range(frame_count + 1):
        if offset + 16 > file_size:
            raise ValueError(f"Incomplete FLC frame in {path}")
        size, frame_type, chunks = struct.unpack_from("<IHH", data, offset)
        end = offset + size
        if frame_type != 0xF1FA or size < 16 or end > file_size or (index == 0 and end != second_frame):
            raise ValueError(f"Unexpected FLC frame in {path}")

        frame = bytearray(data[offset:offset + 16])
        struct.pack_into("<IHH", frame, 0, size + len(previous_payload), frame_type, chunks + previous_chunks)
        payload = data[offset + 16:end]
        output.extend(frame)
        output.extend(previous_payload)
        output.extend(payload)
        previous_payload, previous_chunks = payload, chunks
        offset = end
    if offset != file_size:
        raise ValueError(f"Unexpected trailing FLC data in {path}")

    struct.pack_into("<I", output, 0, len(output))
    struct.pack_into("<I", output, 16, 60)  # The activity player subtracts 10 ms.
    path.write_bytes(output)


def audio_tracks(cue, sectors):
    rows = []
    current = None
    for line in cue.read_text(encoding="utf-8-sig").upper().splitlines():
        if match := re.fullmatch(r"\s*TRACK (\d+) (MODE1/2352|AUDIO)", line):
            current = (int(match[1]), match[2])
        elif current and (match := re.fullmatch(r"\s*INDEX 01 (\d+):(\d+):(\d+)", line)):
            minutes, seconds, frames = map(int, match.groups())
            if seconds >= 60 or frames >= 75:
                raise ValueError(f"Invalid CUE time: {line.strip()}")
            rows.append((*current, (minutes * 60 + seconds) * 75 + frames))
            current = None
    if [row[:2] for row in rows] != [(1, "MODE1/2352")] + [(n, "AUDIO") for n in range(2, 33)]:
        raise ValueError("Expected the Magicland mixed-mode disc with audio tracks 02–32.")
    boundaries = [row[2] for row in rows] + [sectors]
    if boundaries[0] != 0 or any(a >= b for a, b in zip(boundaries, boundaries[1:])):
        raise ValueError("CUE track positions do not match the BIN size.")
    return zip(range(2, 33), boundaries[1:], boundaries[2:])


def install_audio(game, cue, image):
    size = image.stat().st_size
    if size % SECTOR_BYTES:
        raise ValueError("BIN size is not a multiple of a CD sector.")
    with image.open("rb") as disc:
        for number, start, end in audio_tracks(cue, size // SECTOR_BYTES):
            track = game / "Music" / f"Track{number:02}.wav"
            disc.seek(start * SECTOR_BYTES)
            remaining = (end - start) * SECTOR_BYTES
            with wave.open(str(track), "wb") as audio:
                audio.setparams((2, 2, 44100, remaining // 4, "NONE", "not compressed"))
                while remaining:
                    block = disc.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise ValueError(f"Unexpected end of BIN in track {number}.")
                    audio.writeframesraw(block)
                    remaining -= len(block)
            for _, location, *_ in EXECUTABLES[1:]:
                music = (game / location).parent / "Music"
                music.mkdir(exist_ok=True)
                try:
                    os.link(track, music / track.name)
                except OSError:
                    shutil.copy2(track, music / track.name)


def install_wrappers(dependencies, game):
    ddraw = dependencies / "cnc-ddraw" / "ddraw.dll"
    winmm = dependencies / "DirectWinMM" / "winmm.dll"
    shader_folder = Path("Shaders/xbrz")
    config = (
        "[ddraw]\n"
        "windowed=true\n"
        "fullscreen=true\n"
        "maintas=true\n"
        "renderer=opengl\n"
        r"shader=Shaders\xbrz\xbrz-freescale-multipass.glsl" "\n"
        "toggle_borderless=true\n"
        "savesettings=0\n"
    )
    for _, location, *_ in EXECUTABLES:
        folder = (game / location).parent
        shutil.copy2(ddraw, folder / "ddraw.dll")
        shutil.copy2(winmm, folder / "fs6mm.dll")
        shutil.copytree(ddraw.parent / shader_folder, folder / shader_folder)
        # English advances slime bubbles and other sprites on game ticks.
        # Pace the original frame loop through cnc-ddraw's surface flips.
        activity_config = config
        if location == "Language/Language.exe":
            activity_config += "maxgameticks=30\n"
        (folder / "ddraw.ini").write_text(activity_config, encoding="ascii")
    shutil.copy2(dependencies / "DirectWinMM/THIRD-PARTY-NOTICES.txt", game)


def build_game(staging, disc, cd_audio):
    dependencies = staging / "dependencies"
    payload = staging / "payload"
    game = staging / "game"
    game.mkdir()
    unzip_dependencies(dependencies)
    print("Extracting the original game executables and installer assets.", flush=True)
    extract_payload(dependencies, payload, disc)
    install_game(payload, game, disc)
    prepare_activity_menu_animation(game / "menugfx/MOCK_UP3.FLC")
    prepare_activity_menu_animation(game / "Physics/menugfx/Mock_up3.flc")
    install_wrappers(dependencies, game)
    if cd_audio:
        print("Copying all 31 CD audio tracks.", flush=True)
        install_audio(game, *cd_audio)
    return game


def build_options(parser):
    parser.add_argument("--original-speech", action="store_true", help="Keep the original English speech files (now the default)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    build_options(parser)
    parser.parse_args()
    if GAME.exists():
        parser.error(f"{GAME} already exists. Move it aside before rebuilding.")
    cd_audio = DISC_INPUTS / "FUNSCHOOL6_MAGICLAND.CUE", DISC_INPUTS / "FUNSCHOOL6_MAGICLAND.BIN"
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="game-build-", dir=BUILD) as folder:
        game = build_game(Path(folder), DISC, cd_audio)
        game.rename(GAME)
    print(f"Ready to launch {GAME / 'Magic.exe'} or {ROOT / 'Play Magicland.cmd'}")


if __name__ == "__main__":
    main()
