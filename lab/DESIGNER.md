# OpenVWorlds Designer · Windows x64

Extract the ZIP to a writable folder and double-click **OpenVWorlds Designer.exe**.
Keep the Rust converter beside it. The editor needs no VWorlds installation,
server or DLL registration. The preview uses flat shading.

1. Try **Design files → Open example**. **Sunlit arcade** includes shapes in the
   Gallery and Lobby. Switch rooms above the canvas. Choose an object in the list.
2. Drag the object or use the gold handles. Hold Shift to snap. **Top** moves
   across X and Z. **Front** changes X and lift. **Side** changes Z and lift.
   The arrows move 0.1 unit. In **Orbit**, right-drag to turn and tilt, then
   scroll to zoom. While dragging a shape or **Move**, tap X, Y or Z to
   follow just that axis. Follow the dashed line. Tap again to unlock.
   Use F for Focus, 0–3 to switch views and Esc to cancel a drag.
3. **Place**, **Rotate** and **Stretch** change the available grips. Type an
   exact number and press Enter. Duplicate or remove the selection at the right.
   Undo and Redo include object edits, changing colors and opening designs.
4. In **Avatars**, select Alice or Bob. Pick a pose from the list below the
   preview, or play all 27 frames. Click a colored area on the portrait, then
   adjust red, green and blue above it. Left and Right on the portrait change
   poses. Undo reverses a whole slider drag. One palette applies to every pose.
   Export a sprite set to a new name. A .spr import needs both companion GIFs.
   For a mesh, import a text .x from Mesh builder with its original .bmp.
5. Press Ctrl+S, enter a new title and select **Save design**. Find your
   .vwdesign under **Lab saves → Designs** beside this program. Use a new name
   each time. **Open selected** restores your work. **Open file** loads
   artwork from another folder. Edits stay in memory until saved.

## Visit a design in 3D

Extract **OpenVWorlds Lab** separately. In that application, use **Design →
Design files → Open file** and select your .vwdesign. Choose **Use design**,
**Start** and **Open 3D**. The full viewer shows the textures. Use **Save copy
& restart** in the Lab to save a checkpoint with player positions. The Designer
document includes only artwork and palettes. Up to 12 shapes share the rooms.
They are decorations in the room mesh and do not add collision or scripts.

When editing inside the Lab, **Escape** cancels a drag. If you close the
editor or the Lab with unsaved edits, choose **No** to keep working.

Developers can run openvworlds-design.exe with --inspect-design, --preview-design
or --write-design followed by a .vwdesign path or - for standard input. Each
operation writes JSON to standard output.

Built with Virtual Worlds technology developed by Microsoft Research and contributors (http://www.vworlds.org/).
