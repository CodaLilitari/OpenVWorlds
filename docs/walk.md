# OpenVWorlds Walk · Windows x64

Keep the program and its examples in one folder. Open **openvworlds-walk.exe** and press **P**
to follow Alice through a visit recorded in the native Lab. Press **4** to
follow Bob instead. Try the ninth step to see them under the Gallery arch.
Choose **Avatars → Next gesture** to see the selected player wave, cheer or dance.

Open a .vwtour saved with **Save tour** in the Lab, or a .vwdesign from
Designer. Use **Open…**, Ctrl+O, drag a file onto the window, or pass its
path in quotes at launch. The viewer tries **Lantern visit.vwtour** beside
the program first, then **Kestrel court.vwdesign**. Artwork opens with
avatars hidden. Press 3 or 4 to see the two palettes at the default Lobby
positions. The viewer leaves your files alone.

## Live from OpenVWorlds Lab

Start a session in **OpenVWorlds Lab** and click **Live 3D** beside
**Play as**. Walk starts by following Alice. Press **4** for Bob or **3**
for Alice. Your choice of speaker and chat draft in the Lab stay intact.

- **Watch** · Drag to look around or use WASD for a free camera. Follow
  either player again with 3 or 4. **G** previews a gesture locally.
- **Move a player** · Press **M** or choose **Player → Control selected
  player**. Look for *Controlling* in the title and the player's name at
  the bottom. Use WASD, the arrow keys or the Player menu for half-unit
  steps. At the starting edge of the Lobby, try **S** first. Press **Enter**
  to take the portal. These actions change the working world.
- **Stop controlling** · Press **Esc** or M. Selecting a player, dragging
  the view or moving the camera also ends control. The Lab map stays usable.

Walk waits for the world to report a change before showing a move. If you
click the map or take a portal at the same time, the Lab skips a key
that belonged to the previous position or direction. *Edge of map* means
try another direction. If *No movement observed* appears, check the map
and try again.

When Alice and Bob stand on the same spot, the title shows who is there
with you. Press **3** or **4** to see either player. Selecting a player
stops control. Press **M** to move again.

Close Walk to leave the Lab running. Restarting or stopping the Lab closes
the viewer. Reopen Live 3D when both players return. Use the Walk that came
with the Lab.

This window receives artwork and player poses directly from the Lab.
Use a separate offline window for files and tour playback. The Lab uses
a private native world engine. Its Open 3D button still launches Visitor.

## Offline controls

| Action | Controls |
| --- | --- |
| Play or pause a visit | P |
| Step backward or forward | Comma or period |
| Rewind to the start | R |
| Follow Alice or Bob | 3 or 4 |
| Preview a gesture | G cycles through Cheer, Wave, Dance and normal facing |
| Stop playback and gestures | Esc |
| Show or hide both avatars | V |
| Walk and sidestep | W A S D, or Up and Down to walk |
| Look around | Drag with the left mouse button. Left and Right turn. Q tilts down and E tilts up. |
| Change eye height | Page Up and Page Down |
| Move closer or farther away | Mouse wheel |
| Switch rooms | 1 for Lobby, 2 for Gallery |
| Look down at the artwork | Space or View → From above |
| See the whole 18 × 18 floor | 0 or View → Whole floor |
| Frame the room again | Home or View → Reset view |

Walk displays the room, position and facing direction at each observed
step. Each interval lasts at least 0.3 seconds and at most 2 seconds.
Moving the camera pauses playback. The follow camera shows both players
when they are nearby. Walls and objects can still obstruct the view.
Use the free camera to look around. The six directional views come from
the Lab's indexed artwork. Gesture previews are local to Walk.

To check an object near a wall, press **0**. The gold border marks the
same nine-unit extent in each direction as the Designer and native floor.
The placement limit of eight units applies to object centers. Large objects
can extend past the rim. Press **Space** for a closer top view of the artwork
or **Home** for a front view. These shortcuts also release live control.

The camera can pass through objects. The sky, floor and shadows are preview
aids. This first viewer supports the geometry and embedded textures of
Designer artwork versions 1 and 2. Exports use convex faces. The viewer uses
a software depth buffer and nearest-neighbor sampling. Very thin details can
shimmer when moving. An empty room shows just the floor and sky.

Use **OpenVWorlds Lab** for recording tours, chat, world checkpoints and the original
3D runtime. Walk does not open .vwlab archives or legacy world databases.

## Pictures without a window

On every system, also without a screen:

```sh
openvworlds-walk --picture <new.png> <file.vwdesign or file.vwtour> [view]
```

A view is `Lobby`, `Gallery`, `Lobby-above`, `Gallery-above`, or the number of a step in a tour, counted from 1. The picture is 1280 × 800. An existing file is not replaced.

[Research license](https://github.com/CodaLilitari/OpenVWorlds/blob/main/license.txt) · [Dependency notices](https://github.com/CodaLilitari/OpenVWorlds/blob/main/THIRD-PARTY.txt)

Built with Virtual Worlds technology developed by Microsoft Research and contributors (http://www.vworlds.org/).
