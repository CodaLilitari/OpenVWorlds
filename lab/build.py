"""Build the separate x64 Windows Lab in an empty external directory."""
import argparse
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
TOOLS = SOURCE / "engine/tools"          # the V-Worlds fork, a submodule: git submodule update --init
CHECK = TOOLS / "runtimecheck"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CHECK))
from action_stream import WALK_VERSION
from run import build_manifest, LIBRARIES, PROGIDS

# What is inside the programs besides the Rust libraries, and where the engine's build keeps its license.
INSIDE = (
    ("QuickJS-ng (in runtime/vwsystem.dll)", "_deps/quickjs_ng-src/LICENSE"),
    ("SDL 3 (in runtime/d3drm.dll)", "_deps/sdl3-src/LICENSE.txt"),
    ("HIDAPI (in SDL 3)", "_deps/sdl3-src/src/hidapi/LICENSE-bsd.txt"),
    ("yuv2rgb (in SDL 3)", "_deps/sdl3-src/src/video/yuv2rgb/LICENSE"),
)
MICROSOFT = """mfc140.dll, msvcp140.dll, vcruntime140.dll and vcruntime140_1.dll in the folder runtime are Microsoft's
Visual C++ runtime and its class library MFC, as Visual Studio 2022 has them for programs to bring along. They are
Microsoft's, under the license terms of Visual Studio for distributable code."""
PYTHON = ("Python and the libraries that come with it, Tcl/Tk among them (in OpenVWorlds Lab.exe, OpenVWorlds "
          "Designer.exe and the folder runtime)")
PYINSTALLER = """Those programs are made with PyInstaller (https://pyinstaller.org). Its bootloader is under the GNU General
Public License, version 2 or later, with an exception that lets programs made with it be distributed under any license,
and its run-time hooks are under the Apache License 2.0."""


def notices(rust, engine_build):
    """The Rust libraries' own notices, then everything else that the packages contain."""
    parts = [rust.read_text(encoding="utf-8").rstrip()]
    texts = [(title, (engine_build / path).read_text(encoding="utf-8-sig", errors="replace"))
             for title, path in INSIDE]
    texts.append(("Microsoft Visual C++ runtime and MFC", MICROSOFT))
    license_text = (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8-sig", errors="replace")
    texts.append((PYTHON, f"{PYINSTALLER}\n\n{license_text}"))
    for title, text in texts:
        parts.append(f"{'=' * 78}\n{title}\n{'=' * 78}\n\n{text.strip()}")
    return "\n\n".join(parts) + "\n"


def stage_view(binary, runtime):
    """Give only the optional native viewer the renderer's OCX mappings."""
    names = ("RenderRoot", "Render3D", "Render2D", "Frame", "PickData",
             "NavigationTool3D", "PickTool")
    progids = dict(PROGIDS, **{"VW" + name: f"VWSYSTEM.{name}.1" for name in names})
    libraries = dict(LIBRARIES, vwrendvw="vwocx/vwrendvw/vwrendvw.odl")
    view = runtime / "openvworlds_view.exe"
    shutil.copy2(binary / view.name, view)
    shutil.copy2(binary / "vwrendvw.dll", runtime)
    with tempfile.TemporaryDirectory(dir=runtime.parent) as temp:
        build_manifest(Path(temp), progids=progids, libraries=libraries)
        manifest = Path(temp) / "runtime.manifest"
        ns = "urn:schemas-microsoft-com:asm.v1"
        ET.register_namespace("", ns)
        tree = ET.parse(manifest)
        tree.find(f"{{{ns}}}assemblyIdentity").set("name", "OpenVWorlds.View")
        control = tree.find(f"{{{ns}}}file[@name='vwrendvw.dll']/{{{ns}}}comClass")
        if control is None or control.get("clsid") != "{44fac783-0ca4-11d0-89a9-00a0c9054129}":
            raise ValueError("Missing render control in the viewer manifest")
        control.set("threadingModel", "Apartment")
        tree.write(manifest, encoding="utf-8", xml_declaration=True)
        subprocess.run(["mt.exe", "-nologo", "-manifest", manifest,
                        f"-outputresource:{view};#1"], check=True, timeout=30)


def stage_manager(binary, runtime):
    """Use the same private classes as the headless worker."""
    manager = runtime / "openvworlds_server.exe"
    shutil.copy2(binary / manager.name, manager)
    with tempfile.TemporaryDirectory(dir=runtime.parent) as temp:
        manifest = Path(temp) / "manager.manifest"
        ns = "urn:schemas-microsoft-com:asm.v1"
        ET.register_namespace("", ns)
        tree = ET.parse(runtime / "runtime.manifest")
        tree.find(f"{{{ns}}}assemblyIdentity").set("name", "OpenVWorlds.Manager")
        tree.write(manifest, encoding="utf-8", xml_declaration=True)
        subprocess.run(["mt.exe", "-nologo", "-manifest", manifest,
                        f"-outputresource:{manager};#1"], check=True, timeout=30)


def stage_msvc(runtime):
    """Microsoft's C++ runtime and MFC, which the engine needs, so that nobody has to install them."""
    redist = Path(os.environ["VCToolsRedistDir"]) / "x64"
    for name in ("mfc140.dll", "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        source, = redist.glob(f"Microsoft.VC*/{name}")
        shutil.copy2(source, runtime)
        if (runtime / "_internal" / name).is_file():        # Python's own, which would come first
            shutil.copy2(source, runtime / "_internal")
    for binary in (*runtime.glob("*.dll"), *runtime.glob("*.exe")):
        report = subprocess.check_output(["dumpbin.exe", "/nologo", "/dependents", binary], text=True, timeout=60)
        for needed in re.findall(r"(?im)^\s+((?:mfc|msvc|vcruntime|vccorlib|concrt|atl)\w*\.dll)\s*$", report):
            if not (runtime / needed).is_file() and needed.lower() != "msvcrt.dll":
                raise ValueError(f"{binary.name} needs {needed}, which Windows doesn't have")


def make_demo(runtime, design, target):
    """A world with this design and Bob in the Gallery, saved by the Lab itself. It is made here and not kept in the
    repository, because every world has the name of the account and of the computer in it that saved it."""
    lab_module = runpy.run_path(str(HERE / "lab.pyw"))

    def wait(what, done):
        deadline = time.monotonic() + 60
        while not done():
            state = lab.poll()
            if state["status"] == "error" or time.monotonic() > deadline:
                raise RuntimeError(f"{what}: {state['message'] or state['status']}")
            time.sleep(.05)

    with tempfile.TemporaryDirectory(dir=target.parent, prefix="demo-") as folder:
        lab = lab_module["LocalWorld"](runtime, Path(folder))
        try:
            lab.start(design=lab_module["artwork"].Design.loads(design.read_bytes()))
            wait("Starting the demo", lambda: lab.poll()["status"] == "ready")
            lab.send("portal", "Bob", door="ToGallery")
            wait("Bob's way to the Gallery", lambda: any(
                p["name"] == "Bob" and p["room"] == "Gallery" for p in lab.poll()["players"]))
            lab.restart(save=True)
            wait("Saving the demo", lambda: lab.poll()["status"] == "ready" and lab.snapshots())
        finally:
            lab.close()
        saved, = lab.snapshots()
        shutil.copy2(lab.snapshot_path(saved), target)


def freeze(work, entry, name, *options):
    subprocess.run([sys.executable, "-B", "-m", "PyInstaller", "--noconfirm",
                    "--paths", TOOLS / "agent", "--paths", CHECK,
                    "--name", name, "--distpath", work / "app", *options, HERE / entry],
                   cwd=work, check=True, timeout=180)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--viewer-bin", type=Path, help="Matching SDL3 openvworlds_view build")
    parser.add_argument("--rust-host", type=Path, help="Optional OpenVWorlds supervisor")
    parser.add_argument("--demo-design", type=Path, help="Make the bundled Gallery demo from this .vwdesign")
    parser.add_argument("--example-design", type=Path, help="Trusted .vwdesign example for both editors")
    parser.add_argument("--design-writer", type=Path, help="Optional standalone Rust design converter")
    parser.add_argument("--design-notices", type=Path, help="Enable the Rust preview and include its THIRD-PARTY.txt")
    parser.add_argument("--engine-build", type=Path,
                        help="The engine's CMake build folder, for the notices of a package that others get")
    parser.add_argument("--walk", type=Path, help="Include the matching OpenVWorlds Walk viewer for Live 3D")
    parser.add_argument("--guard-move", action="store_true",
                        help="Enable Live 3D controls with matching Walk and host versions")
    parser.add_argument("--session-host", action="store_true", help="Use the v2 Rust player and server supervisor")
    parser.add_argument("--world-state", action="store_true", help="Use typed actions and Rust Gallery persistence")
    parser.add_argument("--manager-bin", type=Path, help="Directory with the x64 private Server Manager")
    parser.add_argument("--client-bin", type=Path, help="Staged x64 tools/portableclient output")
    args = parser.parse_args()
    if (args.manager_bin or args.session_host) and not args.rust_host:
        parser.error("--manager-bin and --session-host require --rust-host")
    if args.world_state and not args.session_host:
        parser.error("--world-state requires --session-host")
    if args.walk and not args.design_notices:
        parser.error("--walk requires --design-notices and --session-host")
    if args.guard_move:
        if not (args.walk and args.world_state):
            parser.error("--guard-move requires --walk and --world-state")
        for tool in (args.rust_host, args.walk):
            version = subprocess.check_output([tool, "--walk-origin-version"], timeout=5)
            if version.strip() != WALK_VERSION.encode("ascii"):
                parser.error(f"Use a matching Live 3D build of {tool.name}")
    if args.example_design and not args.design_writer:
        parser.error("--example-design requires --design-writer")
    if args.design_writer and not args.design_notices:
        parser.error("--design-writer requires --design-notices")
    if args.design_notices and not args.session_host:
        parser.error("--design-notices requires --session-host")
    if args.client_bin and not args.viewer_bin:
        parser.error("--client-bin requires --viewer-bin for viewer assets")
    if args.client_bin:
        data = (args.client_bin / "renderhost.exe").read_bytes()
        if b"--lab-session" not in data.replace(b"\0", b""):
            parser.error("Use the private RenderHost from tools/portableclient")
        if (args.client_bin / "objexplr.dll").read_bytes() != (args.bin / "objexplr.dll").read_bytes():
            parser.error("Rebuild the private client with the matching Object Explorer")
    out = args.out.resolve()
    if (sys.platform != "win32" or sys.maxsize <= 2**32 or out.is_relative_to(SOURCE)
            or any((p / ".git").exists() for p in [out, *out.parents])):
        parser.error("Use x64 Windows Python and a new output folder outside Git")
    out.mkdir(parents=True, exist_ok=False)
    build_manifest(out)
    freeze(out, "worker.py", "runtime", "--onedir", "--console",
           "--manifest", out / "runtime.manifest")
    app = out / "app"
    for name in (*LIBRARIES, "d3drm"):
        shutil.copy2(args.bin / (name + ".dll"), app / "runtime")
    shutil.copy2(out / "runtime.manifest", app / "runtime")
    if args.viewer_bin:
        stage_view(args.viewer_bin, app / "runtime")
    if args.rust_host:
        shutil.copy2(args.rust_host, app / "runtime/openvworlds-host.exe")
        if args.design_notices:
            version = subprocess.check_output([args.rust_host, "--design-version"], timeout=5)
            if version.strip() != b"OVW-DESIGN/1":
                raise ValueError("The Rust host does not support design preview")
            if args.engine_build:
                (app / "THIRD-PARTY.txt").write_text(notices(args.design_notices, args.engine_build), encoding="utf-8")
            else:
                shutil.copy2(args.design_notices, app / "THIRD-PARTY.txt")
            (app / "runtime/design-reader").write_bytes(version)
        if args.session_host:
            version = subprocess.check_output([args.rust_host, "--protocol"], timeout=5)
            if version.strip() != b"OVW/2":
                raise ValueError("The selected host does not support session control")
            (app / "runtime/session-v2").write_bytes(version)
            if args.world_state:
                version = subprocess.check_output([args.rust_host, "--world-version"], timeout=5)
                if version.strip() != b"OVW-WORLD/1":
                    raise ValueError("The selected host does not support typed world actions")
                (app / "runtime/world-state").write_bytes(version)
    if args.walk:
        shutil.copy2(args.walk, app / "openvworlds-walk.exe")
        if args.guard_move:
            (app / "runtime/walk-origin").write_bytes(WALK_VERSION.encode("ascii") + b"\n")
    if args.manager_bin:
        stage_manager(args.manager_bin, app / "runtime")
    if args.client_bin:
        for file in ("renderhost.exe", "objexplr.dll"):
            shutil.copy2(args.client_bin / file, app / "runtime")
    stage_msvc(app / "runtime")
    freeze(out, "lab.pyw", "OpenVWorlds Lab", "--onefile", "--windowed")
    if args.design_writer:
        version = subprocess.check_output([args.design_writer, "--version"], timeout=5)
        if version.strip() != b"OVW-DOCUMENT/1":
            raise ValueError("The selected Rust writer does not support design documents")
        shutil.copy2(args.design_writer, app / "openvworlds-design.exe")
    (app / "Open Designer.cmd").write_bytes(
        b'@echo off\r\nstart "" "%~dp0OpenVWorlds Lab.exe" --designer\r\n')
    subprocess.run([app / "OpenVWorlds Lab.exe", "--smoke-test-designer"], cwd=out,
                   check=True, timeout=60)
    if args.example_design:
        subprocess.run([args.design_writer, "--inspect-design", args.example_design],
                       stdout=subprocess.DEVNULL, check=True, timeout=10)
        (app / "Examples").mkdir()
        shutil.copy2(args.example_design, app / "Examples/Sunlit arcade.vwdesign")
    if args.demo_design:
        (app / "Examples").mkdir(exist_ok=True)
        make_demo(app / "runtime", args.demo_design, app / "Examples/Gallery.vwlab")
    shutil.copy2(SOURCE / "license.txt", app)
    shutil.copy2(HERE / "README.md", app)
    subprocess.run([app / "OpenVWorlds Lab.exe", "--smoke-test"], cwd=out,
                   check=True, timeout=100)
    shutil.make_archive(str(out / "OpenVWorlds-Lab-x64"), "zip", app)
    if args.design_writer:
        offline = out / "designer"
        offline.mkdir()
        freeze(offline, "designer.pyw", "OpenVWorlds Designer", "--onefile", "--windowed")
        target = offline / "app"
        for name in ("openvworlds-design.exe", "license.txt", "THIRD-PARTY.txt"):
            shutil.copy2(app / name, target)
        shutil.copy2(HERE / "DESIGNER.md", target / "README.md")
        if args.example_design:
            (target / "Examples").mkdir()
            shutil.copy2(app / "Examples/Sunlit arcade.vwdesign", target / "Examples")
        subprocess.run([target / "OpenVWorlds Designer.exe", "--smoke-test"], cwd=offline,
                       check=True, timeout=60)
        shutil.make_archive(str(out / "OpenVWorlds-Designer-x64"), "zip", target)


if __name__ == "__main__":
    main()
