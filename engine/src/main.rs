//! Puente entre Blizzard y `audio-map-editor`: analiza audio, lee mapas y escribe su JSON canónico.
//! Todo el análisis y las reglas del formato viven en la biblioteca original; aquí solo se traduce a JSON.

use std::fs;
use std::io::{Read, Write};
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::time::Duration;

use audio_map_editor::analysis::AnalysisSettings;
use audio_map_editor::cache::{AnalysisCache, analyze_file_cached_progress};
use audio_map_editor::edit::MapDocument;
use audio_map_editor::error::AnalysisError;
use audio_map_editor::map::{AudioEvent, AudioMap, Intensity, MapError};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Doc {
    sound: String,
    resource: String,
    sha256: String,
    duration_ms: u32,
    intensity: Option<DocIntensity>,
    events: Vec<DocEvent>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct DocIntensity {
    step_ms: u32,
    values: Vec<f64>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct DocEvent {
    time_ms: u32,
    #[serde(rename = "type")]
    event_type: String,
    strength: f64,
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.first().map(String::as_str) {
        Some("analyze") => analyze(&args[1..]),
        Some("parse") => parse(),
        Some("build") => build(),
        _ => Err(json!({"code": "USAGE", "detail": "analyze | parse | build"})),
    };
    let (value, code) = match result {
        Ok(value) => (value, 0),
        Err(value) => (value, 1),
    };
    let _ = writeln!(std::io::stdout(), "{value}");
    std::process::exit(code);
}

fn failure(code: &str, detail: impl ToString) -> Value {
    json!({"code": code, "detail": detail.to_string()})
}

fn stdin_bytes() -> Result<Vec<u8>, Value> {
    let mut bytes = Vec::new();
    std::io::stdin()
        .read_to_end(&mut bytes)
        .map_err(|e| failure("IO", e))?;
    Ok(bytes)
}

fn option<'a>(args: &'a [String], name: &str) -> Result<&'a str, Value> {
    args.iter()
        .position(|a| a == name)
        .and_then(|i| args.get(i + 1))
        .map(String::as_str)
        .ok_or_else(|| failure("USAGE", format!("falta {name}")))
}

fn analyze(args: &[String]) -> Result<Value, Value> {
    let audio = args.first().ok_or_else(|| failure("USAGE", "falta el audio"))?;
    let settings = fs::read(option(args, "--settings")?).map_err(|e| failure("IO", e))?;
    let settings: AnalysisSettings =
        serde_json::from_slice(&settings).map_err(|e| failure("INVALID_SETTINGS", e))?;
    let cache = AnalysisCache::new(option(args, "--cache-dir")?);
    let (out, wave) = (option(args, "--out")?, option(args, "--wave")?);

    let progress = AtomicU64::new(0);
    let finished = AtomicBool::new(false);
    let cancel = AtomicBool::new(false); // Blizzard cancela terminando el proceso.
    let result = std::thread::scope(|scope| {
        scope.spawn(|| {
            while !finished.load(Ordering::Relaxed) {
                eprintln!("PROGRESS {}", progress.load(Ordering::Relaxed));
                std::thread::sleep(Duration::from_millis(100));
            }
        });
        let result =
            analyze_file_cached_progress(Path::new(audio), &settings, Some(&cache), &cancel, &progress);
        finished.store(true, Ordering::Relaxed);
        result
    });
    let (analysis, from_cache) = result.map_err(|e| {
        let code = match &e {
            AnalysisError::Io { .. } => "IO",
            AnalysisError::Unsupported { .. } => "UNSUPPORTED",
            AnalysisError::Corrupt { .. } => "CORRUPT",
            AnalysisError::Empty { .. } => "EMPTY",
            AnalysisError::TooLong { .. } => "TOO_LONG",
            AnalysisError::InvalidSettings(_) => "INVALID_SETTINGS",
            AnalysisError::Cancelled => "CANCELLED",
        };
        failure(code, e)
    })?;
    let onsets: Vec<Value> = analysis
        .onsets
        .iter()
        .map(|o| json!({"timeMs": o.time_ms, "strength": o.strength, "uncertaintyMs": o.uncertainty_ms}))
        .collect();
    let summary = json!({
        "sha256": analysis.source.sha256,
        "durationMs": analysis.source.duration_ms,
        "sampleRate": analysis.source.sample_rate,
        "channels": analysis.source.channels,
        "frames": analysis.source.frames,
        "clippedFrames": analysis.clipped_frames,
        "intensity": {"stepMs": analysis.settings.window_ms, "values": analysis.intensity},
        "onsets": onsets,
        "fromCache": from_cache,
    });
    fs::write(wave, analysis.waveform.to_bytes()).map_err(|e| failure("IO", e))?;
    fs::write(out, summary.to_string()).map_err(|e| failure("IO", e))?;
    Ok(json!({"ok": true}))
}

fn problem(error: &MapError) -> Value {
    json!({"code": error.code.as_str(), "path": error.path, "detail": error.detail})
}

fn parse() -> Result<Value, Value> {
    let paths: Vec<String> =
        serde_json::from_slice(&stdin_bytes()?).map_err(|e| failure("USAGE", e))?;
    let results = paths.iter().map(|path| {
        let bytes = match fs::read(path) {
            Ok(bytes) => bytes,
            Err(e) => return json!({"ok": false, "error": failure("IO", e)}),
        };
        match AudioMap::parse(&bytes) {
            Ok(map) => json!({"ok": true, "map": to_doc(&map)}),
            Err(e) => json!({"ok": false, "error": problem(&e)}),
        }
    });
    Ok(Value::Array(results.collect()))
}

fn to_doc(map: &AudioMap) -> Value {
    let events: Vec<Value> = map
        .events
        .iter()
        .map(|e| json!({"timeMs": e.time_ms, "type": e.event_type, "strength": e.strength}))
        .collect();
    json!({
        "sound": map.sound,
        "resource": map.resource,
        "sha256": map.sha256,
        "durationMs": map.duration_ms,
        "intensity": map.intensity.as_ref().map(|i| json!({"stepMs": i.step_ms, "values": i.values})),
        "events": events,
    })
}

fn build() -> Result<Value, Value> {
    let doc: Doc = serde_json::from_slice(&stdin_bytes()?).map_err(|e| failure("USAGE", e))?;
    let document = MapDocument::from_map(AudioMap {
        sound: doc.sound,
        resource: doc.resource,
        sha256: doc.sha256,
        duration_ms: doc.duration_ms,
        intensity: doc.intensity.map(|i| Intensity {
            step_ms: i.step_ms,
            values: i.values,
        }),
        events: doc
            .events
            .into_iter()
            .map(|e| AudioEvent {
                time_ms: e.time_ms,
                event_type: e.event_type,
                strength: e.strength,
            })
            .collect(),
    });
    let problems = document.problems();
    if !problems.is_empty() {
        let problems: Vec<Value> = problems.iter().map(problem).collect();
        return Ok(json!({"ok": false, "problems": problems}));
    }
    match document.to_map() {
        Ok(map) => Ok(json!({"ok": true, "json": map.to_json()})),
        Err(e) => Ok(json!({"ok": false, "problems": [problem(&e)]})),
    }
}
