"""Windows: make the venv-local MSVC runtime DLLs (msvc-runtime pkg) visible to onnxruntime.
Import this module BEFORE fastembed/onnxruntime. No-op on other platforms."""
import os, sys
if os.name == "nt":
    for d in (sys.prefix, os.path.join(sys.prefix, "Scripts")):
        if os.path.isdir(d):
            os.add_dll_directory(d)
