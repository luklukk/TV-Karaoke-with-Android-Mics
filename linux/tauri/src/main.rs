use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use tauri::{ipc::Channel, Manager, State, WebviewWindow};

#[derive(Clone, Default)]
struct Engine(Arc<Mutex<Option<Child>>>);

impl Engine {
    fn stop(&self) {
        if let Some(mut child) = self.0.lock().unwrap().take() {
            drop(child.stdin.take());
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn valid(command: &str) -> bool {
    fn number(value: &str, low: u8, high: u8) -> bool {
        value.len() <= 3 && value.bytes().all(|b| b.is_ascii_digit())
            && value.parse::<u8>().is_ok_and(|v| (low..=high).contains(&v))
    }
    match command.split(' ').collect::<Vec<_>>().as_slice() {
        ["m" | "u" | "q" | "heartbeat"] => true,
        ["v", v] => number(v, 0, 100),
        ["t", t] => number(t, 2, 80),
        ["c", i, v] => number(i, 1, 4) && (matches!(*v, "m" | "u") || number(v, 0, 150)),
        _ => false,
    }
}

#[tauri::command]
fn control(engine: State<'_, Engine>, line: String) -> Result<(), String> {
    if !valid(&line) {
        return Err("Invalid mixer command".into());
    }
    let mut guard = engine.0.lock().unwrap();
    let input = guard.as_mut().and_then(|p| p.stdin.as_mut()).ok_or("Receiver stopped")?;
    writeln!(input, "{line}").map_err(|e| e.to_string())
}

#[tauri::command]
fn fullscreen(window: WebviewWindow) -> tauri::Result<()> {
    window.set_fullscreen(!window.is_fullscreen()?)
}

#[tauri::command]
fn start(engine: State<'_, Engine>, events: Channel<Value>) -> Result<(), String> {
    let engine = engine.inner().clone();
    let mut guard = engine.0.lock().unwrap();
    if guard.is_some() {
        return Err("Receiver already running. Try again shortly.".into());
    }
    let path = std::env::current_exe().map_err(|e| e.to_string())?;
    let mut child = Command::new(path)
        .arg("--desktop-panel")
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped())
        .spawn().map_err(|e| format!("Could not launch roommic-linux: {e}"))?;
    let output = child.stdout.take().unwrap();
    let errors = child.stderr.take().unwrap();
    *guard = Some(child);
    drop(guard);
    std::thread::spawn(move || {
        let log = std::thread::spawn(move || BufReader::new(errors).lines().map_while(Result::ok).last());
        for line in BufReader::new(output).lines().map_while(Result::ok) {
            let Ok(data) = serde_json::from_str::<Value>(&line) else { break };
            if events.send(data).is_err() { break; }
        }
        let mut guard = engine.0.lock().unwrap();
        let mut failure = None;
        if let Some(mut child) = guard.take() {
            drop(child.stdin.take());
            if !child.wait().is_ok_and(|s| s.success()) {
                failure = Some(log.join().ok().flatten().unwrap_or_else(|| "Receiver failed".into()));
            }
        }
        drop(guard);
        let _ = events.send(json!({"ended":true,"error":failure}));
    });
    Ok(())
}

fn desktop() {
    tauri::Builder::default()
        .manage(Engine::default())
        .invoke_handler(tauri::generate_handler![start, control, fullscreen])
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::Destroyed) {
                window.state::<Engine>().stop();
            }
        })
        .run(tauri::generate_context!())
        .expect("RoomMic window could not start");
}

#[cfg(test)]
mod tests {
    #[test]
    fn mixer_commands_only() {
        for command in ["q","m","u","heartbeat","v 100","c 1 m","c 4 150","t 2"] {
            assert!(super::valid(command));
        }
        for command in ["m\nu","v 101","t 81","c 5 u","c 0 m","c 1 151","--key"] {
            assert!(!super::valid(command));
        }
    }
}

// The audio engine is linked into this ELF. Each receiver runs in its own process
// so PipeWire and signal handlers never share the Tauri main loop.
fn receiver(args: &[std::ffi::OsString]) -> i32 {
    use std::ffi::{c_char, CString};
    use std::os::unix::ffi::OsStrExt;
    extern "C" {
        fn roommic_receiver(argc: i32, argv: *mut *mut c_char) -> i32;
    }
    let mut strings: Vec<_> = std::iter::once(CString::new("roommic terminal").unwrap())
        .chain(args.iter().map(|s| CString::new(s.as_bytes()).unwrap()))
        .map(CString::into_bytes_with_nul).collect();
    let mut argv: Vec<*mut c_char> = strings.iter_mut().map(|s| s.as_mut_ptr().cast()).collect();
    argv.push(std::ptr::null_mut());
    // PipeWire can reorder the writable argv pointers. All backing strings remain alive.
    unsafe { roommic_receiver(strings.len() as i32, argv.as_mut_ptr()) }
}

fn desktop_panel() -> std::io::Result<i32> {
    use std::io::{self, ErrorKind};
    use std::os::unix::net::UnixStream;
    if let Some(dir) = std::env::var_os("XDG_RUNTIME_DIR") {
        let path = std::path::PathBuf::from(dir).join("roommic-lan/panel.sock");
        match UnixStream::connect(path) {
            Ok(mut input) => {
                let mut output = input.try_clone()?;
                std::thread::spawn(move || {
                    let _ = io::copy(&mut io::stdin().lock(), &mut output);
                    let _ = output.shutdown(std::net::Shutdown::Write);
                });
                io::copy(&mut input, &mut io::stdout().lock())?;
                return Ok(0);
            }
            Err(e) if matches!(e.kind(), ErrorKind::NotFound | ErrorKind::ConnectionRefused) => (),
            Err(e) => return Err(e),
        }
    }
    Ok(receiver(&["--panel".into()]))
}

fn main() {
    use std::env;
    use std::os::unix::process::CommandExt;
    use std::process::exit;
    let mut args: Vec<_> = env::args_os().collect();
    let alias = std::path::Path::new(&args.remove(0)).file_name().unwrap_or_default().to_owned();
    if alias == "roommic-lan" { args.insert(0, "lan".into()); }
    if alias == "roommic-service" { args.insert(0, "service".into()); }
    let mode = args.first().map(|a| a.to_string_lossy()).unwrap_or_default();
    let graphical = env::var_os("DISPLAY").is_some() || env::var_os("WAYLAND_DISPLAY").is_some();
    match mode.as_ref() {
        "gui" | "" if graphical => desktop(),
        "gui" => { eprintln!("No graphical display. Run roommic lan over SSH."); exit(2); }
        "--desktop-panel" => match desktop_panel() {
            Ok(code) => exit(code),
            Err(e) => { eprintln!("Mixer connection failed: {e}"); exit(1); }
        },
        "--panel" => exit(receiver(&args)),
        "terminal" => exit(receiver(&args[1..])),
        "lan" | "cli" | "service" => {
            let error = Command::new("/usr/bin/python3").arg("-I").arg(env::current_exe().unwrap()).args(&args).exec();
            eprintln!("Python 3 is required for LAN control: {error}"); exit(1);
        }
        "--version" | "-V" => println!("RoomMic {}", env!("CARGO_PKG_VERSION")),
        "" | "help" | "--help" | "-h" => println!("RoomMic {}\n\n  roommic gui       Desktop mixer (default with a display)\n  roommic lan       Shared HTTPS mixer for laptops (alias: cli)\n  roommic terminal  Interactive audio receiver without web control\n  roommic service   Manage the installed boot service and signed updates\n\nUse --help after a command for options.", env!("CARGO_PKG_VERSION")),
        _ => { eprintln!("Unknown command. Run roommic --help."); exit(2); }
    }
}
