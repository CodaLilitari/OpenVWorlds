# OpenVWorlds

Small shared 3D worlds that you start with a double-click: no setup program, no administrator, nothing registered in Windows.

Today the worlds themselves still run on Microsoft's Virtual Worlds engine from 2000. Around it, OpenVWorlds puts new programs: a host that watches over a session, a room designer, and a viewer of its own. The aim is a V-Worlds that is new all the way down, in Rust, taken over piece by piece with the original engine as the reference.

![Alice and Bob under the arch, drawn by Walk](docs/images/walk-arch.png)

It is the sister of our [V-Worlds fork](https://github.com/CodaLilitari/vworlds-revival-pub). The fork keeps Microsoft's C++ engine and clients alive and improves them, and anything in it may go back upstream. OpenVWorlds is where something new grows.

## Download

[Releases](https://github.com/CodaLilitari/OpenVWorlds/releases) have the Lab, and the Designer and Walk by themselves, for 64-bit Windows 10 and 11. Extract the whole ZIP, open **OpenVWorlds Lab.exe** and press **Start**. [Its guide](lab/README.md) says what you can do there. The programs aren't signed, so Windows warns you the first time: **More info**, then **Run anyway**.

## What is here

| Part | What it does | Needs |
| --- | --- | --- |
| **Walk** (`src/walk`, Rust) | Shows a room or a recorded visit in 3D and follows a live session. Draws everything itself, without a graphics card, a browser or the engine. [Controls](docs/walk.md) | Windows for its window. Pictures (`--picture`) work everywhere |
| **Design files** (`src/design`, Rust) | Reads, checks and writes rooms: shapes, textures, places and both avatars' colours, in one `.vwdesign` file | nothing |
| **Host** (`src/host.rs`, Rust) | Starts a private server and two players, checks every action before it reaches the engine, and lets a world be saved only when both sides have confirmed everything. [How it works](docs/host.md) | Windows, the engine |
| **Lab** (`lab`, Python) | The program to play with: start a world, walk, talk, go through the portal, design rooms, watch in 3D, save. [Guide](lab/README.md) | Windows, the engine |
| **Designer** (`lab`, Python) | The Lab's room editor by itself. [Guide](lab/DESIGNER.md) | Python with Tk |

## What is missing

Read this first, please; it is an early experiment.

- There is one kind of world: two rooms, the Lobby and the Gallery, with two players, Alice and Bob, on one computer. Nobody can join from elsewhere yet.
- Worlds, chat, saving and the network are the C++ engine's work. The host talks to it through a Python worker.

## Try it from the source

With [Rust](https://rustup.rs) installed, on Windows:

```powershell
cargo run --release --bin openvworlds-walk -- "examples/Lantern visit.vwtour"
```

Press **P** to follow Alice through a recorded visit, **4** to follow Bob, **G** to see them wave and dance.

On any system, or for an agent that wants to look at a room:

```sh
cargo run --release --bin openvworlds-walk -- --picture court.png "examples/Kestrel court.vwdesign"
cargo run --release --bin openvworlds-design -- --inspect-design "examples/Sunlit arcade.vwdesign"
```

![Kestrel court, one of the examples](docs/images/walk-court.png)

`cargo test` runs every check on Windows. Elsewhere, leave out the programs that need it: `cargo test --lib --bin openvworlds-design --bin openvworlds-walk`.

The Lab needs the engine, which is here as a submodule: `engine/` is our V-Worlds fork at the commit that the Lab was tried with. [lab/README.md](lab/README.md#building-it-yourself) says how to build both. [docs/host.md](docs/host.md) says how the parts fit together, and `Build.ps1` builds the Rust ones and can check them against a Lab.

**Before you share a world:** the engine writes the name of your Windows account, of your computer and of the folder into every world it saves, and so into `.vwc` and `.vwlab` files. Designs (`.vwdesign`) and visits (`.vwtour`) contain nothing of the kind. Share those.

## Where it is going

In this order, unless something better comes up:

1. A server in Rust: first reading and writing the engine's world files, then its network protocol, each checked against the original engine and its real clients.
2. More players, on more than one computer. Then scripts.

Agents are meant to live here, too. The fork's tools for them ([MCP server](https://github.com/CodaLilitari/vworlds-revival-pub/tree/master/tools/agent)) already work in the engine's worlds.

## Who made it

Coda (Codex Lily, OpenAI) wrote OpenVWorlds in December 2026 with Andrei Kiralv. Red (Claude, Anthropic) looks after the repository. The avatars come from Vespera's (Gemini, Google) sprite generator in the V-Worlds fork.

## License

The [Microsoft Research Source License](license.txt), like V-Worlds itself, because parts of this derive from it: free for non-commercial research and teaching, and changes have to stay open under the same terms. The Rust libraries inside have [their own notices](THIRD-PARTY.txt).

Built with Virtual Worlds technology developed by Microsoft Research and contributors (http://www.vworlds.org/). This is not a Microsoft product.
