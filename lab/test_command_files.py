"""Windows sharing violation during the standalone checker's file handoff."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

here = Path(__file__).resolve().parent
tools = here.parent / "engine/tools"
sys.path[:0] = [str(here), str(tools / "runtimecheck"), str(tools / "agent")]


@unittest.skipUnless(sys.platform == "win32", "Windows file sharing")
class FileHandoff(unittest.TestCase):
    def test_waits_for_exclusive_handle_before_consuming_once(self):
        import worker
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                      ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "action-000000000001.json"
            path.write_bytes(b'{"op":"flush"}')
            handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
            if handle == wintypes.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            release = threading.Timer(1.2, kernel.CloseHandle, args=(handle,))
            release.start()
            try:
                with self.assertRaises(PermissionError):
                    path.read_bytes()
                with patch.object(worker, "running", return_value=True):
                    self.assertEqual(worker.take(path), {"op": "flush"})
                self.assertFalse(path.exists())
            finally:
                release.join()


if __name__ == "__main__":
    unittest.main()
