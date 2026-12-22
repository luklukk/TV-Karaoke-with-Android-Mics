use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::net::Shutdown;
use std::os::unix::net::UnixStream;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{ipc::Channel, Manager, State, WebviewWindow};

const KARAFUN: &str = "https://www.karafun.com/web/";
const RELEASES: &str = "https://github.com/luklukk/TV-Karaoke-with-Android-Mics/releases";

/// The window is one host of a LAN room. It joins the background service when
/// that runs, otherwise it starts its own server and keeps it until it closes.
#[derive(Default)]
struct Mixer {
    server: Option<Child>,
    message: Arc<Mutex<String>>,
    panel: Option<UnixStream>,
    active: bool,
    closed: bool,
}

#[derive(Clone, Default)]
struct Engine(Arc<Mutex<Mixer>>);

fn resources(mode: &str) -> std::io::Result<Command> {
    let mut command = Command::new("/usr/bin/python3");
    command.arg("-I").arg(std::env::current_exe()?).arg(mode);
    Ok(command)
}

fn socket() -> Result<std::path::PathBuf, String> {
    let dir = std::env::var_os("XDG_RUNTIME_DIR")
        .ok_or("No desktop session found. Open RoomMic from the signed-in desktop.")?;
    Ok(std::path::PathBuf::from(dir).join("roommic-lan/panel.sock"))
}

impl Engine {
    fn launch(&self, mixer: &mut Mixer) -> Result<(), String> {
        let fail = |e| format!("Could not start the RoomMic server: {e}");
        let mut child = resources("lan").map_err(fail)?.arg("--desktop")
            .stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::piped())
            .spawn().map_err(fail)?;
        let errors = child.stderr.take().unwrap();
        let message = Arc::new(Mutex::new(String::new()));
        mixer.message = message.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(errors).lines().map_while(Result::ok) {
                eprintln!("{line}");
                *message.lock().unwrap() = line.rsplit("error: ").next().unwrap().to_owned();
            }
        });
        mixer.server = Some(child);
        Ok(())
    }

    fn connect(&self) -> Result<UnixStream, String> {
        let path = socket()?;
        let deadline = Instant::now() + Duration::from_secs(15);
        loop {
            {
                let mut mixer = self.0.lock().unwrap();
                if mixer.closed { return Err("Window closed".into()); }
                if let Ok(stream) = UnixStream::connect(&path) {
                    mixer.panel = Some(stream.try_clone().map_err(|e| e.to_string())?);
                    return Ok(stream);
                }
                let mut exited = false;
                if let Some(server) = mixer.server.as_mut() {
                    exited = server.try_wait().map_err(|e| e.to_string())?.is_some();
                } else {
                    self.launch(&mut mixer)?;
                }
                if exited {
                    mixer.server = None;
                    let message = mixer.message.clone();
                    drop(mixer);
                    // Let the reader collect the final line after the exit.
                    std::thread::sleep(Duration::from_millis(100));
                    let text = message.lock().unwrap().clone();
                    return Err(if text.is_empty() { "RoomMic server stopped".into() } else { text });
                }
            }
            if Instant::now() > deadline {
                return Err("RoomMic server did not respond. Close the window and try again.".into());
            }
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    fn run(&self, events: &Channel<Value>) -> Result<(), String> {
        let stream = self.connect()?;
        let mut received = false;
        for line in BufReader::new(stream).lines().map_while(Result::ok) {
            let Ok(data) = serde_json::from_str::<Value>(&line) else { break };
            if let Some(error) = data["error"].as_str() { return Err(error.into()); }
            received = true;
            if events.send(data).is_err() { break; }
        }
        if received { return Ok(()); }
        Err("Receiver did not start. Check the output and try again.".into())
    }

    fn close(&self) {
        let mut mixer = self.0.lock().unwrap();
        mixer.closed = true;
        if let Some(panel) = mixer.panel.take() {
            let _ = panel.shutdown(Shutdown::Both);
        }
        let Some(mut server) = mixer.server.take() else { return };
        // Closing its input asks the server to end the room and exit.
        drop(server.stdin.take());
        for _ in 0..40 {
            if !matches!(server.try_wait(), Ok(None)) { return; }
            std::thread::sleep(Duration::from_millis(100));
        }
        let _ = server.kill();
        let _ = server.wait();
    }
}

fn valid(command: &str) -> bool {
    fn number(value: &str, low: u8, high: u8) -> bool {
        value.len() <= 3 && value.bytes().all(|b| b.is_ascii_digit())
            && value.parse::<u8>().is_ok_and(|v| (low..=high).contains(&v))
    }
    match command.split(' ').collect::<Vec<_>>().as_slice() {
        ["m" | "u" | "q" | "heartbeat"] | ["j", "0" | "1"] => true,
        ["v", v] => number(v, 0, 100),
        ["t", t] => number(t, 2, 80),
        ["c", i, v] => number(i, 1, 4) && (matches!(*v, "m" | "u") || number(v, 0, 150)),
        ["e", i, effect, amount] => number(i, 1, 4) && number(effect, 0, 8) && number(amount, 0, 100),
        _ => false,
    }
}

#[tauri::command]
fn control(engine: State<'_, Engine>, line: String) -> Result<(), String> {
    if !valid(&line) {
        return Err("Invalid mixer command".into());
    }
    let mut mixer = engine.0.lock().unwrap();
    let panel = mixer.panel.as_mut().ok_or("Receiver stopped")?;
    writeln!(panel, "{line}").map_err(|e| e.to_string())
}

#[tauri::command]
fn fullscreen(window: WebviewWindow) -> tauri::Result<()> {
    window.set_fullscreen(!window.is_fullscreen()?)
}

#[tauri::command]
fn start(engine: State<'_, Engine>, events: Channel<Value>) -> Result<(), String> {
    let engine = engine.inner().clone();
    {
        let mut mixer = engine.0.lock().unwrap();
        if mixer.active {
            return Err("Receiver already running. Try again shortly.".into());
        }
        mixer.active = true;
    }
    std::thread::spawn(move || {
        let result = engine.run(&events);
        {
            let mut mixer = engine.0.lock().unwrap();
            mixer.panel = None;
            mixer.active = false;
        }
        let _ = events.send(json!({"ended":true,"error":result.err()}));
    });
    Ok(())
}

#[tauri::command]
async fn outputs() -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let result = resources("outputs").and_then(|mut c| c.arg("--json").output())
            .map_err(|e| e.to_string())?;
        serde_json::from_slice(&result.stdout).map_err(|e| e.to_string())
    }).await.map_err(|e| e.to_string())?
}

#[tauri::command]
async fn newest() -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(|| {
        let result = resources("newest").and_then(|mut c| c.output());
        let found = result.ok().filter(|r| r.status.success())
            .and_then(|r| serde_json::from_slice::<Value>(&r.stdout).ok());
        json!({"version":env!("CARGO_PKG_VERSION"),"found":found})
    }).await.map_err(|e| e.to_string())
}

/// The page of one release, or the list when no version is known.
fn release_page(version: Option<&str>) -> Option<String> {
    let Some(version) = version else { return Some(RELEASES.into()) };
    let parts: Vec<_> = version.split('.').collect();
    let valid = parts.len() == 3 && parts.iter()
        .all(|p| (1..=5).contains(&p.len()) && p.bytes().all(|b| b.is_ascii_digit()));
    valid.then(|| format!("{RELEASES}/tag/roommic-v{version}"))
}

#[tauri::command]
fn release(version: Option<String>) -> Result<(), String> {
    browse(&release_page(version.as_deref()).ok_or("Invalid release version")?)
}

#[tauri::command]
fn karafun() -> Result<(), String> {
    browse(KARAFUN)
}

fn browse(address: &str) -> Result<(), String> {
    // Only fixed sites. The page cannot ask the desktop to open anything else.
    let mut child = Command::new("xdg-open").arg(address)
        .stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
        .spawn().map_err(|e| format!("Could not open a browser: {e}"))?;
    std::thread::spawn(move || child.wait());
    Ok(())
}

fn desktop() {
    tauri::Builder::default()
        .manage(Engine::default())
        .invoke_handler(tauri::generate_handler![start, control, fullscreen, outputs, karafun, newest, release])
        .on_window_event(|window, event| {
            if matches!(event, tauri::WindowEvent::Destroyed) {
                window.state::<Engine>().close();
            }
        })
        .run(tauri::generate_context!())
        .expect("RoomMic window could not start");
}

#[cfg(test)]
mod tests {
    #[test]
    fn release_pages_only() {
        let page = super::release_page;
        assert_eq!(page(None).unwrap(), super::RELEASES);
        assert_eq!(page(Some("0.9.1")).unwrap(), format!("{}/tag/roommic-v0.9.1", super::RELEASES));
        for version in ["", "0.9", "0.9.1.2", "0.9.x", "0.9.1/../..", "0..1", "1.2.345678", "-1.0.0"] {
            assert!(page(Some(version)).is_none());
        }
    }

    #[test]
    fn mixer_commands_only() {
        for command in ["q","m","u","heartbeat","j 0","j 1","v 100","c 1 m","c 4 150","t 2","e 1 0 0","e 4 8 100"] {
            assert!(super::valid(command));
        }
        for command in ["m\nu","j 2","a 128 3","v 101","t 81","c 5 u","c 0 m","c 1 151","e 1 9 10","e 5 1 10","e 1 1 101","e 1 1","--key"] {
            assert!(!super::valid(command));
        }
    }
}

// The audio engine is linked into this ELF. The LAN server runs it as a child process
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
        "--panel" => exit(receiver(&args)),
        "terminal" => exit(receiver(&args[1..])),
        "lan" | "cli" | "service" | "outputs" => {
            let error = Command::new("/usr/bin/python3").arg("-I").arg(env::current_exe().unwrap()).args(&args).exec();
            eprintln!("Python 3 is required for LAN control: {error}"); exit(1);
        }
        "--version" | "-V" => println!("RoomMic {}", env!("CARGO_PKG_VERSION")),
        "" | "help" | "--help" | "-h" => println!("RoomMic {}\n\n  roommic gui       Desktop mixer (default with a display)\n  roommic lan       Shared HTTPS mixer for laptops (alias: cli)\n  roommic terminal  Interactive audio receiver without web control\n  roommic service   Manage the installed boot service and signed updates\n  roommic outputs   Show which speakers RoomMic and the browser use\n\nUse --help after a command for options.", env!("CARGO_PKG_VERSION")),
        _ => { eprintln!("Unknown command. Run roommic --help."); exit(2); }
    }
}
