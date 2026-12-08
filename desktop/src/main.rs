//! Spoti-CL Desktop — a minimal GUI over the Spoti-CL command line.
//!
//! Every download is handled by the installed `spoti-cl get` command, so the
//! desktop app and the CLI share the same resolver, matcher and cookie retry.

use iced::theme::Palette;
use iced::widget::{button, column, container, row, text, text_input, Space};
use iced::{color, Element, Fill, Task, Theme};

const FORMATS: [Format; 7] = [
    Format::Best,
    Format::Mp3,
    Format::Flac,
    Format::Opus,
    Format::M4a,
    Format::Aac,
    Format::Wav,
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Format {
    Best,
    Mp3,
    Flac,
    Opus,
    M4a,
    Aac,
    Wav,
}

impl Format {
    fn label(self) -> &'static str {
        match self {
            Format::Best => "best",
            Format::Mp3 => "mp3",
            Format::Flac => "flac",
            Format::Opus => "opus",
            Format::M4a => "m4a",
            Format::Aac => "aac",
            Format::Wav => "wav",
        }
    }

    fn as_str(self) -> &'static str {
        self.label()
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Status {
    Idle,
    Working,
    Done,
    Failed,
}

impl Status {
    fn label(self) -> &'static str {
        match self {
            Status::Idle => "Ready",
            Status::Working => "Working",
            Status::Done => "Done",
            Status::Failed => "Failed",
        }
    }
}

struct App {
    link: String,
    output: String,
    format: Format,
    status: Status,
    detail: String,
}

#[derive(Debug, Clone)]
enum Message {
    LinkChanged(String),
    OutputChanged(String),
    FormatChanged(Format),
    Download,
    OpenFolder,
    Finished(Result<String, String>),
}

fn new() -> App {
    App {
        link: String::new(),
        output: "downloads/spoti-cl".into(),
        format: Format::Best,
        status: Status::Idle,
        detail: "Paste a Spotify link and press Download.".into(),
    }
}

fn theme(_: &App) -> Theme {
    Theme::custom(
        "spoti-cl-minimal",
        Palette {
            background: color!(0x0f, 0x0f, 0x23),
            text: color!(0xf8, 0xfa, 0xfc),
            primary: color!(0x22, 0xc5, 0x5e),
            success: color!(0x22, 0xc5, 0x5e),
            warning: color!(0xe0, 0xaf, 0x68),
            danger: color!(0xef, 0x44, 0x44),
        },
    )
}

fn update(app: &mut App, message: Message) -> Task<Message> {
    match message {
        Message::LinkChanged(value) => app.link = value,
        Message::OutputChanged(value) => app.output = value,
        Message::FormatChanged(value) => app.format = value,
        Message::OpenFolder => {
            let _ = std::fs::create_dir_all(&app.output);
            open_folder(&app.output);
        }
        Message::Download => {
            let link = app.link.trim().to_owned();
            if !(link.contains("spotify.com/") || link.starts_with("spotify:")) {
                app.status = Status::Failed;
                app.detail = "Enter a Spotify track, album, playlist or artist link.".into();
                return Task::none();
            }
            app.status = Status::Working;
            app.detail = "Resolving metadata and matching audio...".into();
            let output = app.output.clone();
            let format = app.format;
            return Task::perform(run_download(link, output, format), Message::Finished);
        }
        Message::Finished(Ok(summary)) => {
            app.status = Status::Done;
            app.detail = summary;
        }
        Message::Finished(Err(error)) => {
            app.status = Status::Failed;
            app.detail = error;
        }
    }
    Task::none()
}

fn view(app: &App) -> Element<'_, Message> {
    let formats = row(
        FORMATS
            .iter()
            .map(|format| {
                let selected = *format == app.format;
                button(text(format.label()).size(12))
                    .on_press(Message::FormatChanged(*format))
                    .style(if selected {
                        button::primary
                    } else {
                        button::subtle
                    })
                    .into()
            })
            .collect::<Vec<_>>(),
    )
    .spacing(6);

    container(
        column![
            text("spoti-cl").size(30),
            text("Spotify links in. Audio out.").size(13),
            Space::new().height(24),
            text_input("Paste a Spotify link", &app.link)
                .on_input(Message::LinkChanged)
                .padding(12)
                .size(14),
            text_input("Output folder", &app.output)
                .on_input(Message::OutputChanged)
                .padding(10)
                .size(12),
            text("FORMAT").size(11),
            formats,
            Space::new().height(10),
            row![
                button("Download")
                    .on_press(Message::Download)
                    .style(button::primary)
                    .padding([10, 18]),
                button("Open folder")
                    .on_press(Message::OpenFolder)
                    .style(button::subtle)
                    .padding([10, 18]),
            ]
            .spacing(8),
            Space::new().height(8),
            text(format!("{}  ·  {}", app.status.label(), app.detail)).size(12),
        ]
        .spacing(12)
        .max_width(620),
    )
    .width(Fill)
    .height(Fill)
    .center(Fill)
    .padding(40)
    .into()
}

async fn run_download(link: String, output: String, format: Format) -> Result<String, String> {
    let mut command = tokio::process::Command::new(executable());
    command
        .arg("get")
        .arg(&link)
        .arg("-o")
        .arg(&output)
        .arg("-f")
        .arg(format.as_str());

    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    let result = command
        .output()
        .await
        .map_err(|error| format!("Could not start spoti-cl: {error}"))?;

    let stdout = String::from_utf8_lossy(&result.stdout).into_owned();
    let stderr = String::from_utf8_lossy(&result.stderr).into_owned();
    if result.status.success() {
        Ok(summary(&stdout, &stderr))
    } else {
        Err(summary(&stderr, &stdout))
    }
}

fn summary(primary: &str, secondary: &str) -> String {
    let chosen = if primary.trim().is_empty() {
        secondary
    } else {
        primary
    };
    let mut lines = chosen
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .rev()
        .take(12)
        .collect::<Vec<_>>();
    if lines.is_empty() {
        "No output from spoti-cl.".into()
    } else {
        lines.reverse();
        lines.join("\n")
    }
}

fn executable() -> String {
    #[cfg(windows)]
    {
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            let candidate = std::path::Path::new(&local)
                .join("spoti-cl")
                .join("bin")
                .join("spoti-cl.cmd");
            if candidate.exists() {
                return candidate.to_string_lossy().into_owned();
            }
        }
    }
    "spoti-cl".into()
}

fn open_folder(path: &str) {
    #[cfg(windows)]
    let (program, arg) = ("explorer", path);
    #[cfg(target_os = "macos")]
    let (program, arg) = ("open", path);
    #[cfg(all(unix, not(target_os = "macos")))]
    let (program, arg) = ("xdg-open", path);

    let _ = std::process::Command::new(program).arg(arg).spawn();
}

pub fn main() -> iced::Result {
    iced::application(new, update, view).theme(theme).run()
}
