import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import ctypes
from ctypes import wintypes


ROOT = Path(__file__).resolve().parents[1]
NORMALIZER = ROOT / "tools" / "normalize_release_integrity.ps1"


def is_high_integrity():
    kernel32 = ctypes.WinDLL("kernel32")
    advapi32 = ctypes.WinDLL("advapi32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [
        wintypes.LPVOID,
        ctypes.POINTER(wintypes.LPWSTR),
    ]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        return False
    size = wintypes.DWORD()
    advapi32.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))
    buffer = ctypes.create_string_buffer(size.value)
    if not advapi32.GetTokenInformation(
        token, 25, buffer, size.value, ctypes.byref(size)
    ):
        return False
    sid = wintypes.LPWSTR()
    if not advapi32.ConvertSidToStringSidW(
        ctypes.c_void_p.from_buffer(buffer).value, ctypes.byref(sid)
    ):
        return False
    try:
        return sid.value == "S-1-16-12288"
    finally:
        kernel32.LocalFree(sid)


@unittest.skipUnless(os.name == "nt", "Windows integrity levels only")
@unittest.skipUnless(
    is_high_integrity(),
    "raising a Low fixture to Medium requires the elevated test runner",
)
class ReleaseIntegrityTests(unittest.TestCase):
    def _run_normalizer(self, release, level):
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(NORMALIZER),
                "-Path",
                str(release),
                "-Level",
                level,
            ],
            capture_output=True,
            text=True,
        )

    def test_normalizer_restores_low_release_tree_to_medium(self):
        with tempfile.TemporaryDirectory(prefix="tclevel-integrity-") as folder:
            release = Path(folder)
            nested = release / "_internal"
            nested.mkdir()
            executable = release / "TCLevelEditor.exe"
            executable.write_bytes(b"probe")
            (nested / "runtime.dll").write_bytes(b"probe")

            identity = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
            owner = subprocess.run(
                ["icacls", str(release), "/grant:r", f"{identity}:(OI)(CI)F", "/T", "/C"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(owner.returncode, 0, owner.stdout + owner.stderr)

            low = subprocess.run(
                ["icacls", str(release), "/setintegritylevel", "(OI)(CI)L", "/T", "/C"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(low.returncode, 0, low.stdout + low.stderr)

            result = self._run_normalizer(release, "Medium")

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            labels = subprocess.run(
                ["icacls", str(release), "/T"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(labels.returncode, 0, labels.stdout + labels.stderr)
            self.assertGreaterEqual(
                labels.stdout.count("Mandatory Label\\Medium Mandatory Level"),
                3,
            )

    def test_build_preparation_lowers_existing_release_tree(self):
        with tempfile.TemporaryDirectory(prefix="tclevel-rebuild-") as folder:
            release = Path(folder)
            nested = release / "_internal"
            nested.mkdir()
            (release / "TCLevelEditor.exe").write_bytes(b"probe")
            (nested / "runtime.dll").write_bytes(b"probe")

            result = self._run_normalizer(release, "Low")

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            labels = subprocess.run(
                ["icacls", str(release), "/T"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(labels.returncode, 0, labels.stdout + labels.stderr)
            self.assertGreaterEqual(
                labels.stdout.count("Mandatory Label\\Low Mandatory Level"),
                3,
            )


if __name__ == "__main__":
    unittest.main()
