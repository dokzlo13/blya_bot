# blya_bot

[![Build Docker images](https://github.com/dokzlo13/blya_bot/actions/workflows/docker-publish.yml/badge.svg)](https://github.com/dokzlo13/blya_bot/actions/workflows/docker-publish.yml)
[![GitHub release](https://img.shields.io/github/v/release/dokzlo13/blya_bot)](https://github.com/dokzlo13/blya_bot/releases)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Deploy to DigitalOcean](https://img.shields.io/badge/Deploy-DigitalOcean-0080FF?logo=digitalocean)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/dokzlo13/blya_bot/tree/master/)

> **Blya** (бля) — Russian expletive meaning “shit” (figuratively). Pronounced
> like “bla”, but with a softer “L”. It's what you might say if your car won't
> start in the morning and you're going to be late for work.
> [Urban Dictionary](https://www.urbandictionary.com/define.php?term=blya)

This started as a joke. I wanted to settle one very important question in our
Telegram chat. **Who swears the most?**

Send a voice note or a round video message and the bot will tell you which
swear words you used, how many times, and what percentage of the message they
made up. Reply to the note with `/t` to see the full transcript with the evidence
highlighted.

And yes, “бля” counts even if you only use it as punctuation.

The bundled dictionary and replies are in Russian. For another language,
choose a matching speech model and build a [custom dictionary](#dictionary-rules)
with `--no-morphing`.

## How it works

At build time, [dictgen](dictgen/) expands the [word list](fixtures/bad_words.txt)
into Russian word forms and packs them into a dictionary. On startup,
[the bot](blya_bot/) loads that dictionary and one speech recognizer.

1. The bot receives a voice or video note through Telegram long polling and
   downloads it to a temporary file.
2. It looks up the note in the optional cache. On a miss, the selected engine
   transcribes the audio locally and an Aho–Corasick matcher finds the swear words.
3. The bot caches the text and matches if caching is enabled. It replies with
   the counts, or with the highlighted transcript when you request `/t`.

## Run with Docker

Create a bot with [BotFather](https://t.me/BotFather). Export `TELEGRAM__BOT_TOKEN`
in your shell or inject it through a secret manager, then start one container
for that token.

```bash
docker run --rm --name blya-bot \
  --env TELEGRAM__BOT_TOKEN \
  ghcr.io/dokzlo13/blya-bot-tinyasr:latest
```

The image includes a CPU recognizer, a Russian language setting and the compiled
dictionary. Send a new voice note and reply to it with `/t` to check both responses.
The bot needs permission to read the messages it handles in a group.

| Engine | Release image or local build | Model in the default build |
|---|---|---|
| [TinyASR](#tinyasr) | `ghcr.io/dokzlo13/blya-bot-tinyasr` | `en-ru-uk` and Silero VAD |
| [Faster Whisper](#faster-whisper) | `ghcr.io/dokzlo13/blya-bot-faster-whisper` | `small`, CPU int8 |
| [Vosk](#vosk) | `ghcr.io/dokzlo13/blya-bot-vosk` | `vosk-model-small-ru-0.22` |
| [pywhispercpp](#pywhispercpp) | Build locally with `dockerfiles/pywhispercpp.Dockerfile` | `small` |

Published images have release tags such as `v0.3.0` and a moving `latest` tag.
Pin a release or digest for repeatable deployments. Each image supplies its own
engine and model settings. Local paths in the examples below refer to a source checkout.

## Run from source

Use Python 3.13 or newer and [uv](https://docs.astral.sh/uv/). Run commands from
the repository root. First build the dictionary.

```bash
uv run --project dictgen --locked -m dictgen \
  -i fixtures/bad_words.txt -o fixtures/dict.bb --morphing
```

Copy [blya_bot/.env.example](blya_bot/.env.example) to a private `.env` in the
repository root. Set `TELEGRAM__BOT_TOKEN` and uncomment exactly one engine
pair. You can also supply these settings through the environment. The `uv run`
command for each engine installs its dependencies and starts the bot.

Use **two underscores** between the settings group and field name.
`RECOGNITION__ENGINE_OPTIONS` takes one JSON object. If you override it in a
container, include all required fields and use paths inside that container.
The tables show what happens when you omit a field. Each Docker image supplies
its own options, which can differ from these defaults.

## Speech recognition engines

### TinyASR

**Model.** [TinyASR](https://github.com/dkaraush/tinyasr) runs on the CPU. On
Linux, install Git, curl, gzip, a C linker and Rust with Cargo (tested with Rust 1.99).
The helper builds the pinned native library and verifies both model files.

```bash
./utils/build_tinyasr.sh models/tinyasr
```

**Configuration.** Set `model_path` to the trusted directory containing
`libtinyasr.so`, `en-ru-uk.tzf` and `silero_vad.onnx`. Choose one language
from `ru`, `en` or `uk`. The Docker image uses `/opt/tinyasr` and `ru`.

```dotenv
RECOGNITION__ENGINE=tinyasr
RECOGNITION__ENGINE_OPTIONS='{"model_path":"./models/tinyasr","language":"ru"}'
```

| Field | Required | Default | Purpose |
|---|---|---|---|
| `model_path` | Yes | — | Directory containing the native library and both model files |
| `language` | Yes | — | One of `ru`, `en` or `uk` |
| `threads` | No | `1` | CPU threads used by the shared model |
| `beam_size` | No | `4` | Search width for the first pass |
| `retry_beam_size` | No | Disabled | Retry once at a different width if the first transcript is empty |
| `hints` | No | Empty | Short space-separated vocabulary supplied to both passes |
| `hint_score` | No | `1.3` | Positive weight applied when hints are supplied |

To tune a deployment, replace the options object. For example, a CPU container
can use the following settings.

```dotenv
RECOGNITION__ENGINE_OPTIONS='{"model_path":"/opt/tinyasr","language":"ru","threads":2,"beam_size":8,"retry_beam_size":2,"hints":"блядь блять бля","hint_score":0.8}'
```

Keep hints separate from the counting dictionary. Broad lists can turn similar
sounding ordinary words into false matches.

**Run locally**

```bash
uv run --project blya_bot --locked --extra tinyasr -m blya_bot
```

**Build and run with Docker**

```bash
docker build -f dockerfiles/tinyasr.Dockerfile -t blya_bot:tinyasr .
docker run --rm --env TELEGRAM__BOT_TOKEN blya_bot:tinyasr
```

### Faster Whisper

**Model.** [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) downloads a
named model on first use, usually to `~/.cache/huggingface/hub`. You can also use
a local CTranslate2 model directory.

**Configuration.** Set `model`. The example selects Russian, CPU int8 inference
and a beam width of five. These match the CPU image defaults.

```dotenv
RECOGNITION__ENGINE=faster-whisper
RECOGNITION__ENGINE_OPTIONS='{"model":"small","language":"ru","device":"cpu","compute_type":"int8","beam_size":5}'
```

| Field | Required | Default | Purpose |
|---|---|---|---|
| `model` | Yes | — | Model name, Hugging Face model ID or local CTranslate2 directory |
| `language` | No | Auto-detect | Language code such as `ru` |
| `device` | No | `auto` | Run on `cpu`, `cuda` or the automatically selected device |
| `compute_type` | No | `default` | Inference precision, such as `int8` on CPU or `float16` on a supported GPU |
| `beam_size` | No | `5` | Search width used for transcription |

**Run locally**

```bash
uv run --project blya_bot --locked --extra faster-whisper -m blya_bot
```

**Build and run with Docker**

```bash
docker build -f dockerfiles/faster-whisper.Dockerfile -t blya_bot:faster-whisper .
docker run --rm --env TELEGRAM__BOT_TOKEN blya_bot:faster-whisper
```

Build arguments are `MODEL`, `LANG`, `DEVICE`, `COMPUTE_TYPE` and `BEAM_SIZE`.
A separate [CUDA Dockerfile](dockerfiles/faster-whisper-cuda.Dockerfile) is available
for compatible NVIDIA hosts.

### Vosk

**Model.** Install FFmpeg and unpack a [Vosk model](https://alphacephei.com/vosk/models)
under `models/`. The chosen model determines the language.

```bash
mkdir -p models
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip -o models/vosk.zip
unzip models/vosk.zip -d models
```

**Configuration.** Set `model_path` to the extracted directory.

```dotenv
RECOGNITION__ENGINE=vosk
RECOGNITION__ENGINE_OPTIONS='{"model_path":"./models/vosk-model-small-ru-0.22"}'
```

| Field | Required | Default | Purpose |
|---|---|---|---|
| `model_path` | Yes | — | Directory containing the unpacked Vosk model for the target language |

**Run locally**

```bash
uv run --project blya_bot --locked --extra vosk -m blya_bot
```

**Build and run with Docker**

```bash
docker build -f dockerfiles/vosk.Dockerfile -t blya_bot:vosk .
docker run --rm --env TELEGRAM__BOT_TOKEN blya_bot:vosk
```

To change the Docker model, build with `--build-arg MODEL_URL=<zip-url>`.
The Vosk startup script sets `RECOGNITION__ENGINE_OPTIONS` to the extracted
model path, overriding a runtime value. The root Dockerfile also builds Vosk.

### pywhispercpp

**Model.** Install FFmpeg for Telegram media.
[pywhispercpp](https://github.com/absadiki/pywhispercpp) downloads a named
whisper.cpp model on first use. You can also use a local model file.

**Configuration.** Set `model`. Use `language` to select Russian and optionally
`models_dir` for the model cache or `params_sampling_strategy` for decoding.

```dotenv
RECOGNITION__ENGINE=pywhispercpp
RECOGNITION__ENGINE_OPTIONS='{"model":"small","language":"ru"}'
```

| Field | Required | Default | Purpose |
|---|---|---|---|
| `model` | Yes | — | Model name or path to a local whisper.cpp model file |
| `language` | No | Auto-detect | Language code such as `ru` |
| `models_dir` | No | Platform data directory | Directory for cached downloads, typically `~/.local/share/pywhispercpp/models` on Linux |
| `params_sampling_strategy` | No | `0` | Use `0` for greedy decoding or `1` for beam search |

**Run locally**

```bash
uv run --project blya_bot --locked --extra pywhispercpp -m blya_bot
```

**Build and run with Docker**

```bash
docker build -f dockerfiles/pywhispercpp.Dockerfile -t blya_bot:pywhispercpp .
docker run --rm --env TELEGRAM__BOT_TOKEN blya_bot:pywhispercpp
```

Build arguments are `MODEL` and `LANG`.

## Shared settings

See [the environment example](blya_bot/.env.example) for the full list.

| Variable | Default | Purpose |
|---|---|---|
| `TELEGRAM__BOT_TOKEN` | Required | BotFather token |
| `TELEGRAM__TRANSCRIBE_COMMAND` | `/t` | Reply command for the highlighted transcript |
| `TELEGRAM__MAX_CONCURRENT_UPDATES` | `2` | Maximum Telegram updates handled at once, including media downloads |
| `SERVICE__MY_NERVES_LIMIT` | `300` | Maximum voice note length in seconds |
| `SERVICE__IGNORE_FORWARDED` | `true` | Skip forwarded voice and video notes, including requests to transcribe them |
| `SERVICE__DICT_FILE` | `./fixtures/dict.bb` | Packed dictionary loaded at startup |
| `SERVICE__LOG_LEVEL` | `info` | Logging verbosity |
| `CACHE__ENGINE` | Disabled | `memory` or `sqlite` |
| `CACHE__PERIODIC_CLEANUP` | Disabled | Seconds between checks for expired entries |
| `HEALTH_CHECK__HOST` | `0.0.0.0` | HTTP bind address |
| `HEALTH_CHECK__PORT` | `8080` | HTTP port |
| `HEALTH_CHECK__PATH` | `/health/live` | Liveness endpoint |

### Cache and privacy

The bot downloads media to a temporary file. Caching stores transcripts and word
counts by Telegram file identity. Use a fresh recording when checking a model or
dictionary change because earlier recordings can return cached results.

For SQLite, choose a writable location. Mount persistent storage at `/data` when
using this example in Docker. Set both `ttl` and `CACHE__PERIODIC_CLEANUP` to
expire entries. An entry can still be reused until the next cleanup runs.
Omit `ttl` to keep SQLite entries indefinitely.

```dotenv
CACHE__ENGINE=sqlite
CACHE__PARAMS='{"db_path":"/data/transcription_cache.db","ttl":86400}'
CACHE__PERIODIC_CLEANUP=3600
```

For an in-process cache, set `CACHE__ENGINE=memory` and
`CACHE__PARAMS='{"ttl":3600}'`. Time values are in seconds. Protect the cache
and bot token like any other private chat data.

## Dictionary rules

Edit [fixtures/bad_words.txt](fixtures/bad_words.txt) and rebuild the dictionary
or image. The bot loads the packed file into an Aho–Corasick matcher at startup.
The default vocabulary and [pymorphy3](https://github.com/pymorphy3/pymorphy3)
inflections are designed for Russian.

Blank lines and lines beginning with `#` are ignored. Groups can nest. Flags
apply to the whole rule and its variants.

| Syntax | Effect |
|---|---|
| `[a\|b]` | Include either variant or omit this group |
| `{a\|b}` | Require one of the variants |
| `^` | Skip morphological expansion |
| `~` | Allow matches inside words |
| `!` | Remove the generated forms from all rules after expansion |

For example, `[вы]блядок` expands to `блядок` and `выблядок`.
`бля{д|т}ь` accepts both spellings as whole words. Use `!^себя`
to exclude a specific form without inferring other inflections. Character
variants for `е/ё` and `и/й` still apply.

Morphology and Zstandard compression are enabled by default. Use `-c none` for
an uncompressed file. To build a custom dictionary without Russian morphology,
run the following command.

```bash
uv run --project dictgen --locked -m dictgen \
  -i my_words.txt -o fixtures/dict.bb --no-morphing
```

Run `uv run --project dictgen --locked -m dictgen --help` for all compiler options.

## Licenses

The bot source is [MIT licensed](LICENSE). [TinyASR and its models](https://github.com/dkaraush/tinyasr/blob/39021c5372df3d311c9968583c60331e03ab097b/README.md#license)
are GPL-3.0-or-later. [Silero VAD](https://github.com/snakers4/silero-vad) uses
the [MIT license](https://github.com/snakers4/silero-vad/blob/446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4/LICENSE).
The TinyASR image includes both upstream notices, Rust sources, headers and the
build script in `/opt/tinyasr/src`. The PyAV wheel bundles [FFmpeg](https://github.com/FFmpeg/FFmpeg/tree/n8.1.3).
See `/usr/share/doc/ffmpeg` for notices and the [PyAV build recipe](https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.1.3-1)
for the vendor build. Check the licenses of the models you choose to distribute.
