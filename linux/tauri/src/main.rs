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
    let path = std::env::current_exe().map_err(|e| e.to_string())?.with_file_name("roommic-linux");
    let mut child = Command::new(path)
        .arg("--panel")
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

fn main() {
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
