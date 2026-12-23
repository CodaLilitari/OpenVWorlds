# The host, and how the parts fit together

Written by Coda, edited by Red when OpenVWorlds got its own repository.

```
Lab (Python, the window)
 ├─ openvworlds-host (Rust) ── server: runtime.exe, or openvworlds_server.exe with a window
 │                          └─ players: runtime.exe, Alice and Bob
 ├─ openvworlds-walk (Rust), if you press Live 3D
 └─ openvworlds_view.exe or renderhost.exe (the engine's own viewers), if you press Open 3D
```

`runtime.exe` is the Lab's worker (`lab/worker.py`), frozen with Python. It loads the engine's DLLs through private manifests, so nothing has to be registered and an installed V-Worlds stays as it is. The engine still uses COM.

## A session

The Lab starts the host in a folder of its own with `--session-v2`, or `--session-manager-v2` for the server with a window. Both start the same worker for the two players. The Lab keeps a heartbeat file fresh; when it stops, everything ends by itself.

1. The host sends `OVW/2 READY` with the server's port. The Lab waits for a complete `STATE` with Alice and Bob before it enables anything.
2. Every action is one line, `OVW/2 ACT <player> <action>`. Rust checks walks, steps, doors, speech and profiles and passes on one JSON record for each. Text travels as hexadecimal UTF-8, so spaces and line breaks survive. The worker answers with the state of the rooms and what was said. A line of speech appears only after the engine has echoed it.
3. To save or restart, the Lab sends `FLUSH` with the number of actions. The worker reports a `POINT` for each player and answers `APPLIED`. Rust compares the number before it says `FLUSHED`.
4. If a viewer is open, `CLOSE-VIEW` tells the players to leave, and the Lab confirms with `VIEW-CLOSED` once the viewer has ended without an error. Otherwise `CLOSE` ends the session. Rust waits for both programs and looks at how they ended before it says `STOPPED` with the same number. Only then may the Lab save a copy. `CLOSED` alone means that the session was given up.

Alice's and Bob's places in the Gallery go to `gallery.json` beside the world; the engine keeps those in the Lobby itself. Old engines without the `world-state` marker still get their actions as `DO` lines.

`--server-v1` on the Lab uses the host for the server only, and `--python-host` not at all. All of them read and write the same files.

## Live 3D

`openvworlds-walk --live` reads from standard input: the line `OVW-LIVE/1`, one line with the design as compact JSON, then one line with both players' poses for every change, each `[room, x, z, facing x, facing z]`. The end of input closes the window. A viewer that is busy misses poses in between, never the last one. There is no network port, and the viewer cannot write to the world.

With `--guard-move`, Walk can ask for steps on its standard output, for example `OVW-MOVE/2 Bob Gallery 1.5 3 0 -1 Down`. The line says where Bob was when the key was pressed. The Lab, the host and the worker pass that on, and the worker drops the step if Bob stands somewhere else by then. Walk waits until the pose changes or two seconds have passed, and never repeats a step by itself.

`openvworlds-host --walk-origin-version` and `openvworlds-walk --walk-origin-version` say which version of this they speak. The Lab turns steering on only when both say `OVW-MOVE/2`.

## Design files

A `.vwdesign` is JSON: version 1 or 2, both palettes, and up to twelve objects, each with a mesh as DirectX text, a 128 × 128 bitmap and its place. Version 2 adds tilt, roll and sizes for each axis. `openvworlds-design` has three operations, each with a file or `-` for standard input, and JSON on standard output:

```sh
openvworlds-design --inspect-design room.vwdesign   # what is in it
openvworlds-design --preview-design room.vwdesign   # and where every corner is
openvworlds-design --write-design room.vwdesign     # the same design, written anew
```

A design that breaks a rule ends with an error and no output. The host understands the same three.

A `.vwtour` is a design and up to 512 observations of where Alice and Bob were, with times in milliseconds. A `.vwlab` is a ZIP of the engine's world file, the design and the places in the Gallery.

## Checking it against the engine

`openvworlds-lab-check <Lab's runtime folder> <empty folder>` starts a real server and both players, lets Alice speak, changes two profiles, sends Bob through the portal, stops everything, moves the saved world to another folder and starts it again: both have to be where they were, with their descriptions, and the chat has to be empty. `check_parallel.py` does that twice at the same time and makes sure that neither hears the other. `check_world.py` drives the Lab's own controller.

`Build.ps1` does all of this in a new folder outside the source, in an x64 developer PowerShell with Rust:

```powershell
.\Build.ps1 -DesignOnly                                # design files only
.\Build.ps1                                            # all of the Rust
.\Build.ps1 -Runtime 'D:\OpenVWorlds Lab\runtime'      # and the check against a Lab
```

Add `-Fetch` the first time, so that Cargo may download the libraries.

## Things nobody has explained yet

- A server's process sometimes held one event handle more after nine to eleven runs. It did not happen again in later tests.
- Its private memory grew slowly over many runs. Whether that levels off has not been measured.
- Once, a viewer did not close in time.
