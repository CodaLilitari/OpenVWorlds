// Microsoft Research Source License, see ../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
// Independent artwork converter. No runtime, session or COM dependencies.
use openvworlds_design::{operation, process};
use std::{env, io};

fn main() -> io::Result<()> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if args == ["--version"] {
        println!("OVW-DOCUMENT/1");
        return Ok(());
    }
    if let [mode, source] = &args[..] {
        if let Some(output) = operation(mode) {
            return process(source, output);
        }
    }
    Err(io::Error::other("Use --inspect-design, --preview-design or --write-design followed by an input file or - for stdin. Output is JSON on stdout."))
}
