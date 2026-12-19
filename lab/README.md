# OpenVWorlds Lab

Extract the entire folder, open **OpenVWorlds Lab.exe** and press **Start**.
Keep the adjacent runtime folder with the program. This Windows x64 pilot
uses the VWorlds Revival DLLs and the Microsoft Visual C++ x64 runtime
including MFC for the native viewer.
It needs no DLL registration or administrator step.

## Watch and move players in Live 3D

Press **Start** and click **Live 3D** beside
**Play as**. Walk starts by following Alice. Press **4** for Bob or **3**
for Alice. Your choice of speaker and chat draft in the Lab stay intact.

- **Watch** · Drag to look around or use WASD for a free camera. Follow
  either player again with 3 or 4. **G** previews a gesture locally.
- **See the room** · Press **0** or choose **View → Whole floor** to see
  the full 18 × 18 floor. **Space** frames the artwork from above. Either
  view releases player control. Press **Home** to reset the camera.
- **Move a player** · Press **M** or choose **Player → Control selected
  player**. Look for *Controlling* in the title and the player's name at
  the bottom. Use WASD, the arrow keys or the Player menu for half-unit
  steps. At the starting edge of the Lobby, try **S** first. Press **Enter**
  to take the portal. These actions change the working world.
- **Stop controlling** · Press **Esc** or M. Selecting a player, dragging
  the view or moving the camera also ends control. The Lab map stays usable.

Walk waits for the world to report the new position before showing a move
or accepting another step. *Edge of map* means try another direction.
If *No movement observed* appears, check the Lab map and try again.
If you click the map and press a Walk key before the player arrives, the
map move takes priority. Lab checks the player's room, position and facing
again before applying the key. If any changed, wait for Walk to catch up
and press the key again. Earlier kits can still show Live 3D in viewing
mode. Use the Lab map to move when the control option is absent.

**Close live** closes just this view. Stop, Restart, applying a design or
saving a checkpoint ends the live view. Open it again once the players
return. **Open 3D** still opens the original native viewer as Visitor.
Both viewers can run at once. Only the native viewer shows the original
environment, Visitor and scripting effects.

Live 3D shows the design and the latest two player poses observed by this
Lab. It sends those to the adjacent openvworlds-walk.exe over a
private pipe. A second pipe carries only optional movement and portal requests
back to this session. Neither pipe carries chat or profiles.
A busy viewer can skip intermediate updates. There is no additional login,
network port or recording on disk. To keep a recording, use Save tour.

## Take a visit with you

Once both players appear, try walking, turning and entering a portal.
Choose **Save tour** before stopping, restarting or applying a new design.
Find the dated .vwtour in **Lab saves → Tours**. Open it with the separate
**OpenVWorlds Walk** viewer or drop it onto that window. Press P to play
and 3 or 4 to follow Alice or Bob.

This local file includes the complete design and the last 512 changes
observed on the map. It records elapsed times, rooms, positions and facing
directions for Alice and Bob. Quick moves between map updates may be missed.
Chat, profile fields, Visitor and gesture history are excluded. The current
history resets with each session. A tour is a read-only recording. Use the
regular save controls to keep a world you can reopen for editing.

## Preview and edit before starting

Choose **Try Gallery** to load the bundled example, or select a dated
copy at the bottom. **Show Lobby** and **Show Gallery** switch rooms.
Click the preview and drag to orbit. Left and Right turn in 15° steps,
Home resets the view and Enter switches rooms. The two rows of swatches
show the saved colors for Alice and Bob.

Select a name in the room list to highlight its shape. Double-click or
press Enter to edit that object in Design. **Use design** updates the
preview. Start the world and use **Save copy & restart** to create a new
dated save. The Gallery demo stays unchanged.

The preview uses flat colors to distinguish objects. Dense meshes show
a selection of faces. Open 3D shows the full native scene and textures.
No server starts during preview. The Rust reader reads design.json from
the selected copy. Python opens the archive and still handles saves,
loading and the fallback preview.

## Playing locally

Choose Alice or Bob. Click the map to walk, write a message and switch players
to reply. Go through the portal to Gallery. Change your avatar description,
then restart the server to reload the same sample. Both players share this
computer. The server uses Modern TCP on IPv4 loopback only.

Inlet uses a Rust supervisor for the server and both players. The Lab
shows **Local · Rust host** after both players sign in. The private DLLs
still implement the world and its objects. Keep this folder together.
For compatibility, `"OpenVWorlds Lab.exe" --server-v1` gives Rust just
the server. Use `--python-host` to run the background server without Rust.
All three options use the same save format.

The 3D control now waits for its paint thread to exit while still servicing
synchronous window messages. This also lets the window close after an early
thread failure. If a save reports a problem, keep your previous dated copy
and check that a new file appeared before you close the Lab.

For a live connection count and the server log, select **Server Manager**
before **Start**. Its title shows the loopback address and assigned port.
Closing that window minimizes it. Use the Lab to save, restart or stop. The
manager works with the Rust host. With the default options the same sample
starts with the background worker.

For a tree of the live room and its objects, select **3D with Object Explorer**
before **Open 3D**. Click an avatar in the tree to inspect its properties.
Use the **Object Explorer** menu in the 3D window to reopen the tree.
This inspector is read-only. Use **Design** in the Lab to change the world.
Close the 3D window to switch between the two viewers. Either viewer can
join either server. The optional launcher flags are `--server-manager` and
`--explorer`. Leave both off to start with the lighter interface.

Each arrow moves half a unit from the current player position. You can
queue several steps or follow a click with steps before the map redraws.
The Windows event loop keeps a native timer active while polling the map.

Actions pass through private pipes. Rust checks the player, action and
arguments, then forwards the edit to the native player worker. Rust also
records Gallery return points in the working copy once both clients and
the server exit. Lobby positions remain in the native checkpoint.
 The default host checks how many
actions the players applied and confirms shutdown before the Lab saves a
copy. Use the launcher and runtime from the same ZIP. The developer
checker retains the earlier file interface.

### Make it yours

In the 3D Lab, press **Design** before Start or during a session.

For editing without opening a server, launch **Open Designer.cmd**. The
smaller standalone download has **OpenVWorlds Designer.exe** and needs no
Revival runtime folder. Both use the same editor. Use **Design files**
or Ctrl+S to save a named copy. This writes a .vwdesign under **Lab saves**
in **Designs**. The portable file contains both rooms, textures, placements
and both avatar palettes. It carries no player positions, chat or checkpoint.
Use **Open file** to transfer artwork from another folder. **Open example**
loads the two-room **Sunlit arcade**. Opening a document changes the draft.
Undo returns to the previous design, including its colors.

The bundled Rust writer converts the draft to version 1 or 2 JSON. The
desktop verifies the result in memory before publishing the file under a
new name. The Python writer remains available in layouts without the
standalone converter. A failed Rust write leaves the original files intact.

1. Choose Lobby or Gallery. Add a shape and texture or import a text .x
   from Mesh builder with its original .bmp beside it. Use the handles in
   the preview or enter the numbers and press **Apply** or Enter.
2. In **Avatars**, choose Alice or Bob. Select a pose below the portrait or
   play the 27 frames. Click a colored area to pause and pick its part. Tune
   red, green and blue above the preview or open the color swatch on the right.
   The seven colors apply to all poses for this player. With the portrait
   focused, Left and Right step through poses. Home and End jump to each end.
   Load a .spr from Avatar maker with both its companion GIFs in the same folder.
   Export to a fresh name to keep a separate avatar set.
3. Choose **Use design**, then **Start**. If already connected, **Apply &
   restart** closes the viewer and clears chat. Open 3D again to see textures.
   **Cancel**, Escape and closing either window ask before discarding
   unsaved design changes, including numbers you are still typing. Choose
   **No** to keep editing. Saved designs and exported avatars stay on disk.
4. Press **Save copy & restart** to keep your design. Customized copies and
   sessions with a player in the Gallery use a .vwlab file containing the
   checkpoint, room artwork, avatar palettes and any Gallery return points.
   Select the dated copy before Start and reopen Design to continue editing.
   Unmodified Lobby samples still use .vwc. Keep Gallery saves with this
   build. Earlier copies without return points reopen in the Lobby.

The two rooms share a limit of 12 decorations. They become part of the room
mesh and have no collision or scripting. The placement grid shows approximate
shading and starting positions. The native visitor starts in Lobby. Use
exports from the supplied tools, not arbitrary DirectX or avatar files.

### Place, rotate and stretch

Use the view selector next to the room or press 0–3 on the canvas.
In **Orbit** (0), right-drag horizontally to turn or vertically to tilt.
While dragging a shape or its **Move** handle, tap X, Y or Z. The colored
guide follows that world axis. Move along it to adjust only that coordinate.
Tap another axis to change direction from the starting point, or the same
key to unlock. Release to commit. **Fit** resets the angle and zoom.

**Top** (1) edits X and Z.
**Front** (2) edits X and lift. **Side** (3) edits Z and lift. Each flat
view preserves the hidden coordinate. Press the arrows to move 0.1 unit
on the current plane. Shift snaps a drag to the quarter-unit grid.
Select an obscured shape from the list and drag its Move grip.

Use **Place**, **Rotate** or **Stretch** above the preview. On the canvas,
P, R and S switch modes. Rotate lets you turn, tilt and roll independently.
Stretch changes the local width, height and depth from 0.1 to 4 before the
overall scale is applied. Drag Height up or down and the other stretch
handles sideways. Hold Shift for 0.1 steps or 15° turns. **Reset** restores
only the current mode’s values. Undo is available after Reset. Lift always
measures from the lowest point of the transformed shape to the floor.

Existing designs open here. Using tilt, roll or axis stretching saves a
version 2 design. Open those copies with Delta or newer. A design with the original
axis settings still writes version 1.

Click a shape or select its name in the list to reach a small or overlapping
object. Gold corners mark the selection. The arrow shows which way it faces.
Click **Focus** or press **F** on the canvas to bring the selection into view.
Right-drag to orbit, roll the wheel to zoom and click **Fit** to see the room.

| Handle | Drag to change | Hold Shift while dragging |
| --- | --- | --- |
| **Move** | Slide across the floor, or drag the object itself | Snap X and Z to 0.25 units |
| **Lift** | Pull up or down. The dotted line shows the gap to the floor. Zero rests on the floor. | Snap height to 0.25 units |
| **Turn** | Drag left or right to rotate around the vertical axis | Snap to 15° |
| **Scale** | Drag right to enlarge or left to shrink, from 0.05 to 5 times the original size | Snap to 0.1 steps within the limits |

Press Escape during a drag to cancel only that gesture. This also works
while adjusting an avatar color slider. Releasing the mouse
commits one undo step if the object changed. With the canvas focused,
use the arrow keys to nudge by 0.1 units, Delete to remove, and Ctrl+Z or
Ctrl+Y to undo or redo object edits. Undo and redo restore the room and
selection. Avatar edits share this history, with one undo per slider drag.
Changing the camera leaves the design unchanged.

### Keep your sample

**Save copy & restart** writes a new timestamped checkpoint beside the Lab in
**Lab saves**. Keep the folder writable. Restart closes any 3D viewer, reconnects
the two map players and clears the chat panel. Wait for the save confirmation.
Choose **Stop** and confirm to leave a session. The most recent copy saved
in that session is selected when you return. Pick **New sample** or any
dated copy at the bottom of the window before pressing **Start**. Each session uses a working copy. Closing the Lab discards changes since
the last copy. Existing copies are never edited in place. Use only your own Lab
checkpoints with the same build. This chooser does not import installed worlds.

### Visit in 3D

In the SDL3 viewer build, press **Open 3D** after Start. A separate window
joins the same server as Visitor. Use **Forward**, **Back** and the turn
buttons or hold Ctrl and use the arrow keys. **Center** returns you to the
middle of the room. Press **Enter Gallery** or F6 to travel. Use F6 again
to return. Press Ctrl+L to focus chat, type a message and press Enter or
**Send**. Only players in the same room hear you. Switch back to the map to
move Alice or Bob. Closing the viewer leaves the Lab running. Close the viewer
before leaving the computer unattended. The sample uses locally generated
geometry and sprites. It has no remote hosting, scripting console or sound.
The regular VWorlds Revival clients and installers retain their own setup
requirements.

## Building from source

Use 64-bit Windows Python 3.11 or later and PyInstaller 6.22.3. From the
VWorlds source folder, point the following command at a matching x64 SDL3
build of this fork and a new output directory outside Git.

    python -B tools/localworld/build.py --bin C:\Build\VWorlds\bin --out C:\Build\Lab

To embed the optional Rust supervisor in a source build, append
`--rust-host <path-to-openvworlds-host.exe>` to the build.py command.
For a separate offline test of the Design controls, run
`python -I -B tools/localworld/test_design_ui.py -v` on Windows.
It creates its own private desktop and needs no server or viewer.
Run `python -B tools/localworld/test_action_stream.py -v` for the pipe tests.

To include the 3D viewer, build the matching x64 SDL3 CMake targets
`openvworlds_view` and `vwrendvw`. Use a Visual Studio developer shell with
`mt.exe` on PATH. Append `--viewer-bin C:\Build\Release` with the directory
containing both files. The viewer requires its embedded COM manifest, a private
runtime directory and the local server created by the Lab. Launch it through
the Lab.

For the Inlet configuration, build the SDL3 runtime with
`-DVWORLDS_HTTP_DIRECTORY=OFF` to omit the directory listener on port 7002.
The regular Revival build keeps this service by default. Also build the x64
`openvworlds_server` target and pass `--manager-bin C:\Build\Release` with
`--rust-host`, `--session-host` and `--world-state`. Use the matching build from tools/portableclient and pass
`--client-bin <client directory>` alongside `--viewer-bin`. Use a single
set of DLLs from this build. Only use trusted local files. Registration-free
activation controls the DLL selection and does not sandbox arbitrary code.

The build embeds the runtime classes from the checked-in IDLs, creates the
GUI and worker, and runs the GUI workflow with real local clients before
packing the ZIP. Run the executable with `--smoke-test` for a hidden retest.
Use `--smoke-test-3d` on the viewer build to also open both windows,
check the native Visitor login twice across a server restart and save
while the viewer is active. With --smoke-test-design the same workflow also
checks the bundled Gallery when included, edits both palettes, adds a
transformed ring, reopens the saved design and
logs Visitor in a third time. These tests use disposable copies of the sample.
Wait for the executable to exit and check for exit code zero.
The server and clients use separate private application hives and a fresh
temporary directory. The launcher never registers these classes with Windows.

This pilot remains part of the VWorlds Revival work under the accompanying
Microsoft Research Source License. Keep it separate from OpenVChat.

Built with Virtual Worlds technology developed by Microsoft Research and contributors (http://www.vworlds.org/).

For Inlet include the matching Rust host, the session and world
options above, `--design-notices <OpenVWorlds/THIRD-PARTY.txt>` and
`--demo <trusted-gallery-example.vwlab>`. Ship the dependency notices
with any build containing the new host. The preview reads through
`--preview-design -` using standard input. `--python-host` keeps the
Python preview available without invoking Rust. Add
`--design-writer <path-to-openvworlds-design.exe>` and
`--example-design <Sunlit arcade.vwdesign>` for both portable packages.
Run the standalone Designer with `--smoke-test` or the Lab with
`--smoke-test-designer` to exercise artwork without connecting.

For a source build, pass `--walk` with the matching x64 Walk executable to
`build.py` alongside `--session-host`, `--rust-host` and `--design-notices`.
Add `--world-state --guard-move` to enable movement. The build checks that
both the host and Walk report `OVW-MOVE/2` with `--walk-origin-version`
before writing `runtime/walk-origin`. Keep the worker, host and Walk from
the same build together. A worker without this support opens Walk in
viewing mode. Older kits without Walk retain the native viewer.
