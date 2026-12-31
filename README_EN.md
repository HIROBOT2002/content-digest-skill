# content-digest: Turn Videos and Posts into Knowledge Notes

English | [简体中文](README.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/format-Agent%20Skills-blue.svg)](https://agentskills.io/specification)

Turn Bilibili videos and Xiaohongshu posts into **consistent, quota-bounded, worth-revisiting** Markdown knowledge notes: subtitles first → local Whisper transcription → key frames / images → saved as `<creator>/<yyyymmdd>-<short-title>.md`.

`content-digest` is an enhanced, portable fork of [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill), maintained as a standalone project. It binds to no specific agent, runtime, or private config: no path placeholders, virtualenvs, or built-in mirror URLs — only a standard Python toolchain plus `yt-dlp` / `ffmpeg`. Drop the `content-digest/` directory into your agent's skills directory and it works.

## Features

- **Platforms**: Bilibili videos and Xiaohongshu posts (for Xiaohongshu video posts, grab the text and cover first, then fetch the video/audio); links from any other platform are rejected outright
- **Bilibili collections & spaces**: uploader space (`space.bilibili.com/<mid>`), collection, series, and "collections & series" overview links are first expanded into a video list (with title, duration, and publish date; sortable and sliceable); `batch_prepare.py` then fetches subtitles / audio for the videos concurrently and returns a transcription job list (3 threads by default, up to 8), before the same writing pipeline
- **Subtitles first**: official subtitles → platform auto-subtitles → local Whisper transcription
- **Local-only transcription**: `faster-whisper` (recommended) or `openai-whisper`; no online API or API key needed; batched inference on by default, and multi-video jobs share one loaded model across threads (auto by default, at most 3 threads)
- **Key frames**: dual-track sampling (anchor floor + scene-change points) with real timestamps and coverage gaps, for visual analysis of charts, code, and step-by-step demos
- **Xiaohongshu posts**: parses body text, author, publish time, and tags, then downloads all images in their original order (standard library only, no extra dependencies)
- **Knowledge notes**: written to S/M/L/XL quota tiers; the body keeps only conclusions and elaboration, while source, material, and tier go in the closing "Appendix"; **knowledge-dense (K-type)** content (interview question banks, course lectures, knowledge-point summaries) switches to an "Overview + Knowledge List" template with per-entry quotas (title / answer / conditions / pitfalls as separate fields, every source item kept, no whole-note word cap, plus an "Item audit" line in the appendix)

### Note template and quota tiers

See [`references/note_template.md`](references/note_template.md) for the full template and quota rules: the top half is the template, the bottom half is the quota rules. Use them together; never put the rules into the note.

```markdown
# <Original title (hashtags stripped, not rewritten)>
> <One-sentence takeaway: a judgment, ≤60 characters, with object or condition>
>
> `#domain/topic` `#type` | Related: <>
## Key points
- <3–6 items (by tier), ≤50 characters each: facts, judgments, numbers; never "The author introduces…">
## <Topic>
<One point per paragraph: mechanism, steps, boundaries as needed; no chronological recap>
## <Topic>
<…1–6 sections, ≤200 characters each; section count and total per tier>
---
## Appendix
- **Source**: <original title> · <platform> · <creator> · <YYYY-MM-DD publish date> · <URL>
- **Material & doubts**: <official subtitles / auto subtitles / Whisper transcript / frames not extracted / N key frames (max gap X s) / N post images (M failed)>; <uncovered segments, uncertain transcriptions; "none" if none>
- **Generated**: content-digest · tier <S/M/L/XL> (<video N min or N images> · <type>) · digest date YYYY-MM-DD
```

| Tier | Video length / images | Key points | Sections (≤200 chars each) | Max length* | Read time |
|---|---|---|---|---|---|
| S | ≤5 min / 1–3 images | 3 items | 1–2 sections · ≤300 chars total | 550 chars | ~1.5 min |
| M | 5–20 min / 4–9 images | 3–4 items | 2–3 sections · ≤300→600 chars total | 900 chars | ~3 min |
| L | 20–60 min / 10–18 images | 3–5 items | 3–5 sections · ≤900 chars total | 1250 chars | ~4 min |
| XL | >60 min / >18 images | 4–6 items | 4–6 sections · ≤1200 chars total | 1600 chars | ~5 min |

\* Full note = takeaway (≤60) + key points (≤50 each) + sections + action (≤40), excluding the appendix.

File name: `yyyymmdd` is the content's publish date (`upload_date` / Xiaohongshu publish time); if missing, fall back to the digest date and mark "digest date" after the date in the appendix's "Source" line. The short title drops hashtags and punctuation; multiple notes from the same creator on the same day are told apart by their titles.

**Knowledge-dense (K-type)**: content built from parallel questions or knowledge points — interview question banks, course lectures, knowledge-point summaries, term / command cheat sheets — is classified by purpose / structure / form (any primary signal, or two or more form signals). K-type notes drop the whole-note word cap and use per-entry quotas: every source item is kept (reference ranges: K-S ≤5, K-M ≤15, K-L ≤35, K-XL unlimited), length limits apply per entry (answer ≤80 characters, whole entry ≤200 characters), and the appendix adds an "Item audit" line (M items in source / N kept / reasons for any omission). Rules for ordinary opinion / interview / podcast content are unchanged. Full criteria and quotas: [`references/note_template.md`](references/note_template.md).

## Installation

This repository follows the [Agent Skills specification](https://agentskills.io/specification): the repo root is the skill directory, and `name: content-digest` in `SKILL.md` must match the install directory name. The GitHub repo is `content-digest-skill`; name the install directory `content-digest`:

```bash
# Option 1: git clone (recommended; easy to update with git pull --ff-only)
git clone https://github.com/HIROBOT2002/content-digest-skill.git ~/.workbuddy/skills/content-digest

# Cloning without a target directory yields content-digest-skill/; rename and move it into your skills directory:
#   mv content-digest-skill ~/.workbuddy/skills/content-digest

# Skills directories of other agents (adjust paths to their conventions):
#   Claude Code user-level: ~/.claude/skills/content-digest
#   project-level:          <project>/.claude/skills/content-digest or <project>/.agents/skills/content-digest

# Option 2: download the ZIP and extract it into your skills directory; final path must be <skills-dir>/content-digest/SKILL.md
```

Verify the install (run the absolute paths from any directory):

```bash
python ~/.workbuddy/skills/content-digest/scripts/setup_check.py
python ~/.workbuddy/skills/content-digest/tests/smoke_test.py
```

> Reload the agent session (or restart) for a newly added skill to appear. To upgrade: `git -C ~/.workbuddy/skills/content-digest pull --ff-only`.

## Dependencies

- Required: Python 3.9+, `yt-dlp` (Bilibili videos and Xiaohongshu video posts; not needed for text-and-image posts)
- Recommended: `ffmpeg` / `ffprobe` (audio extraction, key frames, subtitle-to-srt conversion)
- Optional: `faster-whisper` (local transcription, recommended) or `openai-whisper` (requires system ffmpeg)
- Optional: `playwright` (only for `login_check.py --login` automatic browser-login cookie export; `pip install playwright`, drives the system Edge/Chrome, no `playwright install` needed)

```bash
pip install -U yt-dlp
pip install faster-whisper   # optional: local transcription, no system ffmpeg required
# Install ffmpeg / ffprobe via your system package manager, or download a static build and add it to PATH
# (or point CONTENT_DIGEST_FFMPEG_DIR to the directory containing them)
```

> If `faster-whisper` fails with `open() got an unexpected keyword argument 'metadata_errors'`, a too-new PyAV is the cause; downgrade it: `pip install "av==15.1.0"`.

After installing, run `python scripts/setup_check.py`.

## Environment variables and target environment

This project ships no private configuration. The following are provided by the target environment as needed, all via standard environment variables or command flags (see `config.example.env` for a template):

| Setting | Need | Notes |
|---|---|---|
| `CONTENT_DIGEST_PYTHON` | Optional | When the default interpreter lacks `faster-whisper`, point to a venv Python that has it; read by both `run_local.py` and `setup_check.py` |
| `CONTENT_DIGEST_FFMPEG_DIR` | Optional | Directory containing `ffmpeg` / `ffprobe` when they are not on `PATH` |
| `HTTPS_PROXY` / `HTTP_PROXY` | Optional | Provided by the runtime when access to Bilibili / Xiaohongshu is restricted; read by `yt-dlp` and the scripts |
| `HF_ENDPOINT` / `HF_HOME` | Optional | Model download mirror and cache directory, set by the user as needed (no mirror built in); cached models load offline automatically |
| `WHISPER_DISABLE_VAD=1` | Optional | Force VAD off (on by default; automatically disabled and retried when VAD filters out all speech or onnxruntime is unavailable) |
| Cookies (Bilibili / Xiaohongshu) | Only for login-gated / restricted content | Bilibili: `--cookies-from-browser <browser>` or `--cookies <path>` (`expand_links.py` also accepts `--cookie "SESSDATA=..."`; `login_check.py --login` opens a browser window to export cookies after a QR login, or imports extension-exported cookies.txt / JSON, verifies the login state, and probes the uploader-list API); Xiaohongshu: `--cookie "a1=...; web_session=..."` or `--cookies <cookies.txt>`. Sensitive credentials — never commit them (`.gitignore` already ignores `assets/cookies/`) |
| Tool mapping | Target-agent adaptation | "View key frames / read images / present files" are done with the agent's own file-reading, multimodal image-reading, and file-output capabilities; state clearly when images cannot be read |
| Workspace write access | Allowed by target environment | Temp files go to `.content-digest/<content-id>/`; notes go to `./<creator>/<yyyymmdd>-<short-title>.md` (both relative to the current working directory) |

Also: any working Python 3.9+ interpreter will do (docs use `python`; substitute `python3` where that's all you have); the skill can live in any skills directory; frontmatter keeps only `name` / `description`, and you may add extra fields your agent requires.

## Usage

In any skill-capable agent, just give a link and a request; the agent follows the workflow in `SKILL.md`:

```
Summarize the method in this Bilibili tutorial https://www.bilibili.com/video/BVxxxxx
Turn every video in this collection into notes https://space.bilibili.com/xxxx/lists/xxxx?type=season
Turn this Xiaohongshu post into a note https://www.xiaohongshu.com/explore/xxxxxxxx
What is this video about? [URL]
```

## Manual usage (debugging)

```bash
# 1. Video: fetch subtitles + metadata only
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx"

# 1b. Expand a Bilibili uploader / collection / series link into a video list (--order asc|desc, --limit N; add --cookies-from-browser chrome if the upload list is rate-limited)
python scripts/expand_links.py --url "https://space.bilibili.com/<mid>/lists/<id>?type=season"

# 1c. Concurrent batch prep: expand → fetch subtitles / extract text / download audio → transcribe_jobs (--workers defaults to 3, max 8; --skip-audio gives verdicts only)
python scripts/batch_prepare.py --url "https://space.bilibili.com/<mid>/lists/<id>?type=season" --limit 5
#     or feed the expand_links.py output: python scripts/batch_prepare.py --links links.json

# 1d. Import Bilibili cookies (Netscape / extension JSON) → verify login → probe the uploader-list API (defaults to assets/cookies/bilibili.txt when no cookie flag is given; add --login to open a browser window for QR login export)
python scripts/login_check.py --cookies "cookies.txt" --test-space 517327498

# 2. Extract text (with timestamps and coverage report)
python scripts/extract_subtitles.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --timestamps

# 3. When subtitles fall short, add local transcription (auto-picks an interpreter with faster-whisper; batched inference on by default, --batch-size 8; --beam-size 1 is faster)
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx" --audio
python scripts/run_local.py --input-dir ".content-digest/BVxxxx" \
  --output ".content-digest/BVxxxx/transcript.txt" --model turbo --timestamps --language zh

# 3b. Batch-transcribe multiple videos: repeat --input-dir/--output in pairs; jobs share one model (--workers defaults to 0 = auto, up to 3 threads on GPU); expand transcribe_jobs[] from batch_prepare.py into these pairs
python scripts/run_local.py --input-dir ".content-digest/A" --output ".content-digest/A/transcript.txt" \
  --input-dir ".content-digest/B" --output ".content-digest/B/transcript.txt" --workers 0

# 4. When visuals matter, extract key frames (default dual: anchor floor + scene-change points)
python scripts/download.py --url "URL" --output ".content-digest/BVxxxx/video" --video
python scripts/extract_frames.py --input "<video file>" \
  --output-dir ".content-digest/BVxxxx/frames" --max-frames 24

# 5. Xiaohongshu posts: same command (default mode fetches text + all images)
python scripts/download.py --url "https://www.xiaohongshu.com/explore/xxxxxxxx" \
  --output ".content-digest/xxxxxxxx"
# → <id>.info.json + images/01.jpg, 02.jpg…

# 6. Compute the note save path (<creator>/<yyyymmdd>-<title>.md) and check for name collisions
#    Pass the info_json path from the step-1 output (Bilibili: <id>_p1.info.json; Xiaohongshu: <id>.info.json)
python scripts/note_path.py --info-json ".content-digest/BVxxxx/BVxxxx_p1.info.json" --base-dir .
```

## Repository layout

```
content-digest/                  # repo content-digest-skill root = skill directory (install dir must be content-digest)
├── SKILL.md                     # skill definition and workflow (name: content-digest)
├── README.md / README_EN.md     # Chinese / English docs
├── LICENSE                      # MIT
├── config.example.env           # optional env-var template (all may stay empty)
├── references/
│   ├── note_template.md         # note template + tier quota rules (template on top, rules below)
│   ├── platform_notes.md        # platform differences (Bilibili / Xiaohongshu) and troubleshooting
│   └── prompt_templates.md      # per-analysis-type guidance / Q&A / output examples
├── scripts/
│   ├── setup_check.py           # dependency and capability check
│   ├── download.py              # subtitles / audio / video (yt-dlp) + Xiaohongshu branch
│   ├── xhs_note.py              # Xiaohongshu post scraper: text, metadata, images (stdlib only)
│   ├── expand_links.py          # Bilibili uploader / collection / series link → video list (stdlib only)
│   ├── batch_prepare.py         # concurrent batch prep: subtitles / text / audio → transcribe_jobs
│   ├── login_check.py           # Bilibili cookies import / login check / uploader-list API probe
│   ├── extract_subtitles.py     # subtitles (SRT/VTT/JSON) → timestamped text + coverage
│   ├── transcribe.py            # local Whisper transcription (batched inference + shared-model job threads)
│   ├── run_local.py             # cross-platform local transcription launcher
│   ├── extract_frames.py        # ffmpeg key frames + frames.json
│   ├── note_path.py             # compute note save path (with collision check)
│   └── utils.py                 # shared helpers
└── tests/
    └── smoke_test.py            # smoke tests (stdlib only, runs offline)
```

## Portability

Core functionality and layout stay the same, with everything tied to a specific agent, OS, or private environment removed:

- **Unified naming**: `name: content-digest` in `SKILL.md`, the `CONTENT_DIGEST_*` env-var prefix, the default temp directory `.content-digest/`, and the install directory name all match (the GitHub repo is `content-digest-skill`)
- **Relative paths only**: scripts and docs reference paths relative to the skill directory (`scripts/...`, `references/...`), with no agent-specific path placeholders
- **Local transcription only**: `run_local.py` probes `CONTENT_DIGEST_PYTHON` → current interpreter → `python3`/`python` on `PATH`; no online transcription API or API key
- **Minimal dependencies**: Xiaohongshu scraping and Bilibili link expansion use only the standard library (`urllib` to parse `__INITIAL_STATE__`, call Bilibili APIs, and download images); frame-diff MAE is computed in pure Python without numpy
- **Environment decides**: `ffmpeg` location, model mirrors, and proxies come only from standard environment variables (`CONTENT_DIGEST_FFMPEG_DIR` / `HF_ENDPOINT` / `HF_HOME` / `HTTPS_PROXY`); `setup_check.py` prints generic install hints only; docs and frontmatter use generic wording only

## Credits and license

- Modified from [`video-summarizer`](https://github.com/nothinginterested/video-summarizer-skill) (MIT), maintained as the standalone project `content-digest`.
- License: [MIT](LICENSE).
