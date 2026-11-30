use std::env;
use std::io::{self, Read};
use std::process::ExitCode;

fn run() -> Result<(), String> {
    let namespace = env::args().nth(1).ok_or("missing shader namespace")?;
    let entry = env::args().nth(2).map_or_else(
        || {
            if namespace == "--offset-ir" {
                Err("missing offset entry")
            } else {
                Ok("kara_compile_paint".into())
            }
        },
        Ok,
    )?;
    let mut source = String::new();
    io::stdin()
        .read_to_string(&mut source)
        .map_err(|e| e.to_string())?;
    print!("{}", kara_wgsl::translate(&source, &namespace, &entry)?);
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
