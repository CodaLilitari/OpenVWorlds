# OpenVWorlds

This is a local Windows x64 Cargo project for testing a portable VWorlds
runtime. It began with Coda and Andrei’s Workshop supervisor experiment.
It lives alongside VWorlds Revival so the two can be built independently.
No Git remote or registry publication is configured.

## Live 3D from the Lab

Start a session in the Pier Lab and press Live 3D. The shipping Lab
includes the Rust viewer as a sibling. The Lab manages the private engine
and both users. Walk follows either player, shows their latest orientation
and changes rooms as they cross portals. Walk opens in follow mode. Select
Alice or Bob with 3 or 4, then press M for optional control. WASD and the
arrow keys request single steps. Enter uses the current portal. Esc leaves
control. G is a local gesture preview. See [Walk controls](WALK.md).

The private --live entry point consumes a one-way standard input stream.
Each line ends in LF. The OVW-LIVE/1 line is followed by validated compact
UTF-8 design JSON, then one JSON pair of player poses per changed update.
Each pose is [room, x, z, facing x, facing z]. The design uses the regular
document limit. Updates are capped at 1,024 bytes. End of input closes the
window. The Lab uses a single-slot queue to avoid blocking Tk when Walk is
busy. The Rust UI polls a bounded channel. There is no listening socket,
direct world write or chat command in the viewer.

The Oriole and Pier Labs open Walk with `--live --guard-move` when the runtime
marker and worker both advertise `OVW-MOVE/2`. Plain `--live` is read-only.
Navigator's `--allow-move` remains available for older controllers.

Walk sends one LF-terminated ASCII message on its private return pipe, for
example `OVW-MOVE/2 Bob Gallery 1.5 3 0 -1 Down`. This includes the room,
position and facing last displayed. Only Left, Right, Up, Down and Portal
are valid. The Lab checks the age and pose and the supervisor forwards the
condition with the action. The worker compares it with the player's actual
pose before moving. This discards a step queued before a map move or portal.
The speaker and chat draft stay in the Lab.

Walk waits for the selected player's pose to change or two seconds to pass.
It never retries automatically. A pose update can also come from the map
and cannot certify which input moved the player. If both players occupy
one spot, 3 or 4 chooses the visible avatar without moving either one.

## Walk through a design in Rust

**OpenVWorlds Walk** is the small native viewer. Extract its ZIP and open
**openvworlds-walk.exe**. Press P to play a recorded Lab visit, 3 or 4
to follow Alice or Bob and G to preview gestures. Press 1 or 2 for Lobby or Gallery, drag to look
around, and use WASD to move. Space frames the artwork from above. Press 0 to include the whole 18 × 18 floor. Home
frames the front view. See [the controls](WALK.md) for more.

[The renderer](src/walk/render.rs) uses a CPU depth buffer, clipped triangles,
perspective-correct texture coordinates and a projected floor shadow for
each room. The [Windows window](src/walk/windows.rs) accepts a file argument,
drop, or the Open command. The viewer consumes the [same design reader](src/design/mod.rs)
as the converter. It only uses embedded texture data. It needs no Python,
browser, VWorlds DLLs, COM registration, or network session.

A full build from this source produces the viewer alongside the other
programs. Run it with a .vwdesign saved in Designer, or a .vwtour
from Lab. Only the binary download bundles the examples. The tour reader
validates a version 1 UTF-8 JSON envelope containing a design and up to
512 observations in increasing elapsed milliseconds. Each row contains
the time, then Alice and Bob as [room, x, z, facing x, facing z]. Walk uses
the same strict palette and geometry checks for both document types.
The 27 indexed poses in src/walk/poses.rle come from the project's original
spritegen.py. Each byte pair stores the run length and palette index. The
runtime recolors the poses using the design. No GIF decoder is required.

To match the viewer's static
CRT build, set the RUSTFLAGS shown below before starting a full build.

## Run the original world engine

For the multiplayer sample, use **OpenVWorlds Lab.exe** from Windows-Pier.
The bundled **openvworlds-host.exe** starts the local server and map
players. The standalone **openvworlds-lab-check.exe** runs the fixed
developer check below. No Cargo installation is needed to use the Lab.

## Quick Windows build from the source ZIP

Extract into a fresh directory. In an x64 Visual Studio developer PowerShell
with the stable Rust MSVC toolchain, run one of these from this folder.
The source ZIP contains this entire Cargo project and no binaries.

~~~powershell
.\Build.ps1 -DesignOnly
.\Build.ps1
.\Build.ps1 -Runtime 'D:\Apps\OpenVWorlds Lab\runtime'
~~~

The first command tests and builds the artwork library and CLI. The second
also builds Walk, the supervisor and the world checker. Neither needs a Revival checkout,
installed COM classes, a runtime folder or a running server. The third command
also starts the native sample check using a trusted **extracted Lab runtime**.
It exercises a new world, two clients, a save and a restart on IPv4 loopback.
The normal build uses the compiler's CRT default. The packaged converter
uses static CRT linkage as shown below.

The script tests the locked dependencies offline. Add **-Fetch** on first
use if Cargo needs to download dependencies. Leave the Cargo cache outside the
checkout. Each build uses a fresh folder under TEMP. Pass **-Scratch** with an
existing external directory to change the parent. Outputs, logs from any sample
sessions and their two private runtime copies stay there. The bin folder holds
the command-line programs and notices. It does not replace the packaged GUI.

## Standalone Designer

Open **OpenVWorlds Designer.exe** from its own ZIP or **Open Designer.cmd**
in the Lab. The standalone ZIP contains no world worker, private registry
or Revival runtime folder. Use **Design files → Open example** to start
with Sunlit arcade. Save a named copy, then load its .vwdesign in the Lab
with **Design → Design files → Open file**. Use design returns to the preview.

The new [openvworlds_design library](src/design/mod.rs) contains the
artwork inspector, transformed geometry preview and document writer.
[openvworlds-design](src/designer.rs) is a small CLI for this library.
It does not link to the Windows-only server supervisor or start a world.
The GUI uses Python and Tk. Windows x64 is the tested platform. Build the
converter independently after preparing the external cache below. To use
static CRT linkage in the Windows distribution, run this in a fresh
developer PowerShell with the frozen dependencies already available.

~~~powershell
$env:RUSTFLAGS = '-C target-feature=+crt-static'
cargo build --release --frozen --bin openvworlds-design --target-dir "$scratch/design-target"
~~~

Pass the resulting openvworlds-design.exe to build.py via --design-writer.
The packaged Walk viewer and standalone converter use this flag. The server supervisor
and full Lab keep their original native prerequisites.

The .vwdesign format is the JSON artwork member from a Lab archive. There
is no checkpoint, player identity, transcript or position history in this
document. The Rust writer emits the supported fields, including original
mesh text, texture bytes, palettes and normalized placement. Unknown
metadata is omitted. It preserves the input version. The desktop supplies
version 1 unless an object uses extended transforms. It checks the result
by reopening it and comparing every supported field before publishing an
entirely new file. On Windows a same-volume rename refuses an existing name.
An older layout without the converter uses the desktop serializer.

## What runs without registration

A new world starts in its own working folder. Private manifests resolve
the Revival DLLs for these processes. The native engine still uses COM.
Python owns the desktop controls, the 3D viewer launch and checkpoint
copies. Existing COM registrations are left alone. The supplied sample
uses Modern TCP on IPv4 loopback and omits the HTTP directory service.

## Inspect a room before starting a server

Choose **Try Gallery**. The Lab opens the demo in place. The Rust reader
processes the design from the selected archive and the canvas shows its
geometry in flat colors. Click a name to highlight a shape. The editor
opens on that object. Start creates a private copy of the world. Save
copy & restart creates a new dated file in Lab saves.

The [reader](src/design/mod.rs) supports versions one and two. It validates
the two palettes, object names and transforms, BMP payloads, and the
[mesh layout](src/design/mesh.rs) emitted by VWorlds Tools. The text
template in src/design/dx6.txt comes from Revival's xmesh.DX6_HEADER.
The geometry uses the same local tilt, roll and world heading as the
desktop editor. The lowest rotated vertex sets the lift reference.

Three CLI operations read a **design.json** or **.vwdesign** file or a dash for standard input.
None opens the world database. Standard output contains one JSON object.
A rejected design produces a nonzero exit status. Use an existing scratch
folder for the optional geometry output.

~~~powershell
& "$runtime\openvworlds-host.exe" --inspect-design "$scratch\design.json"
& "$runtime\openvworlds-host.exe" --preview-design "$scratch\design.json" > "$scratch\geometry.json"
~~~

The first reports version, both palettes, object placement and mesh counts.
The second adds transformed vertices and polygon indices. The third,
--write-design, emits a validated artwork document on standard output.
Use a binary stream to preserve UTF-8. Both the host and standalone CLI
accept the same operations. The Lab feeds
the reader only the design member of a locally validated Lab archive.
Old hosts, the Python fallback, and designs still being edited use the
desktop projection. The renderer still receives the full mesh and textures.
For a packaged build include [the dependency notices](THIRD-PARTY.txt).

## One host per session

The controller launches [the host](src/host.rs) with `--session-v2` or
`--session-manager-v2`. Both start the same two-player worker. The latter
uses the visible native Server Manager. [The session loop](src/session.rs)
monitors its children and private pipes. The caller maintains a heartbeat.

1. Rust sends READY with the server port. The controller waits for a
   complete STATE containing Alice and Bob before it enables the controls.
2. Since Estuary the world-state marker enables the typed ACT interface.
   Rust validates walks, queued steps, door choices, speech and profiles
   and emits one JSON record per accepted action. Text travels as hex
   UTF-8 to preserve spaces and line breaks. Without the marker, v2
   still accepts the older DO lines. The worker publishes the room
   and transcript. A speech line appears only after a native echo.
3. To save or restart, the controller requests FLUSH with the action
   count. The worker reports a POINT per player and replies APPLIED.
   Rust checks the count before passing FLUSHED back to the desktop.
4. With a viewer open, CLOSE-VIEW signals the players to leave. The
   controller now requires a confirmed zero exit before it sends VIEW-CLOSED. In a
   map-only session CLOSE starts shutdown directly. Rust checks the exits
   of both the player worker and the server before issuing STOPPED with
   the same count. In typed mode both positions are mandatory. After
   clean child exits Rust replaces gallery.json in the working copy,
   or removes stale return points when both are back in the Lobby.
   Lobby coordinates remain in the native VWC file. CLOSED alone represents a discard. The controller
   requires a clean host exit before it can save a copy.

`--server-v1` on the Lab restores the older server-only Rust supervisor
with file-based readiness and Python-managed client pipes. `--python-host`
runs the background server without Rust. The design files are shared.

## Run from an x64 Visual Studio developer PowerShell

Use the full extracted Navigator Lab, its matching Visual C++ runtime, a local
Rust MSVC toolchain and a writable scratch drive. The locked serde_json and base64 dependencies must be
available for a frozen build. Use a scratch Cargo cache as shown below. The optional parallel check uses Python 3.11 or later.
Run from this folder. Change the scratch drive to suit your machine.

~~~powershell
$runtime = (Resolve-Path -LiteralPath '..\Windows-Navigator\OpenVWorlds Lab\runtime').Path
$scratch = Join-Path 'E:\CodexScratch' ('openvworlds-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
$target = Join-Path $scratch 'target'
$env:CARGO_HOME = Join-Path $scratch 'cargo-home'
cargo fetch --locked
if ($LASTEXITCODE) { throw 'Dependency download failed' }
cargo test --frozen --target-dir $target
if ($LASTEXITCODE) { throw 'Unit test failed' }
cargo build --release --frozen --target-dir $target
if ($LASTEXITCODE) { throw 'Build failed' }
cargo run --release --frozen --target-dir $target -- $runtime $scratch
if ($LASTEXITCODE) { throw 'World check failed' }
python -B check_parallel.py "$target\release\openvworlds-lab-check.exe" $runtime $scratch
if ($LASTEXITCODE) { throw 'Parallel check failed' }
~~~

Use the trusted runtime from the package. The program launches its executable
and DLLs. Each check makes two private runtime copies and leaves both in
scratch for inspection. It creates its own sample and never opens user worlds.

The typed session check also needs the matching VWorlds Revival source
and Python with Tk. Set $source to its tools/localworld folder, then run
`python -I -B check_world.py $source $runtime $scratch`. It drives the Lab
controller without opening a desktop window. It checks queued steps, split
rooms, two Gallery positions, return to a plain Lobby checkpoint and three
fresh launches. Every reopen must leave the saved bytes unchanged.

## What the check proves

The supervisor starts an IPv4 loopback server and two player sessions. It
observes Alice’s speech, changes two profiles, sends Bob through the Gallery
portal and moves him to X 1.25, Z 2.0. It waits for acknowledgement, closes
the clients and server, and copies just the checkpoint and Gallery return
points to another folder. It checks both files byte for byte. On restart,
the same two players must return in the correct rooms with their descriptions,
Bob’s coordinates and an empty transcript. The parallel check reads both
sets of worker logs and verifies that each chat contained only its own marker.

The standalone check uses a strict, fixed reply for this sample. It cannot interpret
arbitrary worlds, recover crashes, open design bundles or replace the script
engine. In the interactive build Rust owns action validation and
the Gallery return records. The worker still invokes the native COM world
and its persistence and transport APIs. Rust reads artwork for preview and writes standalone artwork documents.
Python still validates the original bundle, stages the native assets and
publishes each save. Before moving the native archive writer, verify byte preservation
for native worlds and old bundles, cancellation and interrupted writes.

## License

This prototype keeps the [Microsoft Research Source License](license.txt)
of the VWorlds-derived work. OpenVChat remains a separate project.

Built with Virtual Worlds technology developed by Microsoft Research and contributors (http://www.vworlds.org/).
