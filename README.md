# TinyASR STT — Home Assistant Add-on

[![Add-on version](https://img.shields.io/badge/add--on-1.0.0-blue)](CHANGELOG.md)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

Offline speech-to-text for Home Assistant powered by
[TinyASR](https://github.com/dkaraush/tinyasr) / [TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) —
INT4 Zipformer models, ~35 MB per language pack, 75 languages, punctuation, capitalisation
and automatic paragraph breaks, running entirely on your Home Assistant host.

---

## Features

| | |
|---|---|
| 🗣 **75 languages** | 40 language packs; only the languages you configure are downloaded |
| 📦 **Tiny footprint** | ~35 MB model, ~100 MB RAM per recognition, no GPU required |
| ⚡ **Fast** | 20–30× realtime on a 2-core x86 CPU (AVX2); a voice command is transcribed in ~1 s |
| 🔌 **OpenAI-compatible API** | `POST /v1/audio/transcriptions` — multipart **and** chunked streaming uploads |
| 📶 **Works offline** | One-time model download from Hugging Face, then everything is local |
| 🧠 **Ready-to-use output** | Punctuation, capitalisation, `1986`-style number formatting, word timestamps, paragraphs |
| 🔐 **Optional auth** | Bearer token (`api_key`) or open access on your LAN |

---

## Requirements

- Home Assistant OS / Supervised, **amd64** or **aarch64**
- The HACS integration **[ha-openai-whisper-stt-api](https://github.com/fabio-garavini/ha-openai-whisper-stt-api)**
  (integration name: *OpenAI Whisper Cloud*) — it lets Home Assistant Assist use any
  OpenAI-compatible STT endpoint and is what creates the `stt.*` entity
- Internet access **once** to download models (~40 MB per selected language pack + 3 MB VAD/paragraph)

---

## Installation

1. In Home Assistant open **Settings → Add-ons → Add-on store**.
2. Click **⋮ → Repositories…**, paste:

   ```
   https://github.com/ruslan200065/tinyasr-ha-addon
   ```

   and click **Add**.
3. Find **TinyASR STT** in the store and click **Install**.
   The first build compiles the TinyASR Rust library — typically 30–90 s on x86 and a few
   minutes on ARM. The resulting image is ~250 MB.
4. Open the add-on's **Configuration** tab and choose your languages (see
   [Options](#options)), e.g.:

   ```yaml
   languages:
     - ru
     - en
   beam: 4
   threads: 0
   paragraph: true
   api_key: ""
   ```

5. Click **Save**, then **Start**. The log shows the model download on first start:

   ```
   Options: languages=['ru', 'en'] packs=['en-ru-uk'] threads=4 beam=4 paragraph=True
   Downloading https://huggingface.co/.../silero_vad.onnx.gz
   Downloading https://huggingface.co/.../tinypar.tpar.gz
   Downloading https://huggingface.co/.../en-ru-uk.tzf.gz
   Models ready: en-ru-uk
   tinyasr-stt listening on 0.0.0.0:18765, auth=off
   ```

The API is now available at **`http://<HA_HOST>:18765/v1`** (port `18765`, works offline
after the first start).

---

## Connect Home Assistant Assist

1. Install the [OpenAI Whisper Cloud](https://github.com/fabio-garavini/ha-openai-whisper-stt-api)
   integration via HACS and restart Home Assistant.
2. Go to **Settings → Devices & services → Add integration → OpenAI Whisper Cloud**.
3. Choose provider **Custom** and fill in:

   | Field | Value |
   |---|---|
   | Name | `TinyASR` |
   | URL | `http://127.0.0.1:18765/v1` (or `http://<HA_LAN_IP>:18765/v1`) |
   | API key | the add-on `api_key` value; leave empty if the add-on `api_key` is empty |
   | Model | `whisper-1` — any name is accepted |
   | Streaming upload | **on** (the server supports chunked streaming WAV) |

4. Go to **Settings → Voice assistants → Assist** and set **Speech-to-text** to
   `stt.tinyasr`.
5. Talk to Assist / your satellite and check **Settings → System → Logs** for the first result.

The integration detects the multipart field automatically (`file` is correct by default).

---

## Options

| Option | Type | Default | Description |
|---|---|---|---|
| `languages` | list of strings | `["ru"]` | Language codes to download and enable at start. Use the codes from [Supported languages](#supported-languages), e.g. `ru`, `en`, `de`, `fr`, `pl`, `tr`, `zh`. Selecting one language of a shared pack downloads the whole pack. |
| `beam` | int 1–8 | `4` | Decoding beam size. `1` is fastest, `4` is the balanced default, higher is marginally more accurate. |
| `threads` | int 0–16 | `0` | CPU threads used for inference. `0` = all available cores. |
| `paragraph` | bool | `true` | Insert line/paragraph breaks using the `tinypar` model. |
| `api_key` | password | `""` | Optional Bearer token. If set, every request must send `Authorization: Bearer <api_key>`. |

### Language downloads

Models are stored in the add-on's persistent `/data/models` volume and survive restarts.
- Languages listed in `languages` are downloaded at start.
- Any other supported language is downloaded **on demand** on the first request that asks
  for it (needs internet once) and then cached.
- To free space, stop the add-on and delete unused `*.tzf` files from the add-on's data
  folder (or uninstall/reinstall).

---

## API

The server implements the OpenAI audio transcription endpoint.

```bash
# Transcribe a Telegram voice message (Ogg/Opus)
curl -F file=@voice.ogg -F language=ru \
     http://HA_HOST:18765/v1/audio/transcriptions

# -> {"text":"Афина, я не хочу, чтобы сегодня звонил будильник."}
```

```bash
# List installed languages
curl http://HA_HOST:18765/v1/models
# -> {"object":"list","data":[{"id":"tinyasr","object":"model"},{"id":"tinyasr-ru",...}]}

# Health check and all supported language codes
curl http://HA_HOST:18765/health
```

| Endpoint | Method | Notes |
|---|---|---|
| `/v1/audio/transcriptions` | POST | Accepts `multipart/form-data` (`file` or `audio_file`) or the same body with `Transfer-Encoding: chunked`. Fields: `language` (default `ru`), `response_format` (`json` \| `text`). Returns `{"text": "..."}`. |
| `/v1/models` | GET | OpenAI-style model list (one entry per installed language). |
| `/health` | GET | `{"status":"ok","engine":"tinyasr","languages":[…]}`. |

Language codes may be full or short forms (`ru-RU`, `ru_RU`, `ru`, `zh-Hans`, `de-DE`, …).

---

## Supported languages

`am` `ar` `as` `az` `ba` `be` `bg` `bn` `bs` `cs` `da` `de` `el` `en` `es` `et` `fa` `fi`
`fr` `gu` `he` `hi` `hr` `hu` `hy` `id` `is` `it` `ja` `ka` `kk` `km` `kn` `ko` `ku` `ky`
`lo` `lt` `lv` `mk` `ml` `mn` `mr` `ms` `my` `nl` `no` `or` `pa` `pl` `pt` `ro` `ru` `si`
`sk` `sl` `sq` `sr` `sv` `ta` `te` `tg` `th` `tk` `tr` `tt` `uk` `ur` `uz` `vi` `yue` `zh`

Packs are shared between related languages, e.g. `en-ru-uk`, `fr-de`, `en-es-it-pt`,
`bg-sr-hr-bs-sl-mk`, `nl-sv-no-da-is-af`.

---

## Performance

Measured on a 2-vCPU Ryzen VPS (AVX2, threads=2, beam=4), cold process per request:

| Audio | Recognition time | Speed |
|---|---|---|
| 6 s TTS | 0.24 s | 25× realtime |
| 18.5 s TTS | 0.77 s | 24× realtime |
| 39 s TTS | 1.33 s | 29× realtime |
| 3.7 s human speech (Ogg/Opus) | ~0.7 s | ~2 s round-trip incl. HA |

Peak RSS 60–115 MB. A Celeron N5105 HA host is roughly 1.5–2× slower — still fine for
voice commands.

---

## Troubleshooting

| Symptom | Check |
|---|---|
| Add-on fails to build | Make sure your HA has internet access to `github.com` and Docker Hub; retry the build. |
| `Unsupported language: xx` in the log | Use a code from [Supported languages](#supported-languages) in the add-on options or in the integration request. |
| Integration shows `connection_error` | Confirm the add-on is started and the URL in the integration is `http://127.0.0.1:18765/v1` (or the HA LAN IP), with no trailing slash. |
| Integration shows `invalid_api_key` | The `api_key` in the integration must equal the `api_key` option of the add-on (or clear both). |
| Models don't download | Check the add-on log for `Downloading …`; verify DNS/internet; restart the add-on to retry. |
| Slow recognition | Raise `threads` (or leave `0`), lower `beam`, and avoid languages that share a large pack. |

---

## Project layout

```
repository.yaml            HA add-on repository index
tinyasr-stt/
├── config.yaml            add-on manifest, options/schema, port 18765
├── Dockerfile             multi-stage: Rust build (vendored TinyASR) → debian-slim runtime
├── server.py              OpenAI-compatible HTTP STT server (stdlib only)
├── cli.c                  tinyasr-cli: loads model/VAD/para, prints JSON chunks
├── icon.png / logo.png    add-on artwork
└── vendor/                vendored TinyASR source (upstream commit in UPSTREAM_COMMIT)
```

## Credits & License

- [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR) — models and library by
  Telegram Messenger, licensed **GPL-3.0-or-later**. This add-on is GPL-3.0-or-later as well
  (see [LICENSE](LICENSE)); if you redistribute a combined work, keep it GPL-compliant.
- Voice activity detection: [Silero VAD](https://github.com/snakers4/silero-vad) (MIT).
- Training data: [YODAS v3](https://huggingface.co/datasets/espnet/yodas3) (CC BY 3.0).
- HA integration: [fabio-garavini/ha-openai-whisper-stt-api](https://github.com/fabio-garavini/ha-openai-whisper-stt-api).

---

## По-русски

**TinyASR STT** — локальное офлайн-распознавание речи для Home Assistant на базе
[TinyASR от Telegram](https://huggingface.co/TelegramMessenger/TinyASR).

**Установка**

1. *Настройки → Дополнения → Магазин дополнений → ⋮ → Репозитории* → добавить
   `https://github.com/ruslan200065/tinyasr-ha-addon`.
2. Установить **TinyASR STT** (первая сборка компилирует библиотеку TinyASR: 30–90 с на x86,
   несколько минут на ARM).
3. Вкладка **Configuration** → выбрать языки:

   ```yaml
   languages:
     - ru
     - en
   beam: 4
   threads: 0
   paragraph: true
   api_key: ""
   ```

4. **Запустить**. В логе будет загрузка моделей с Hugging Face (~40 МБ на языковую группу),
   дальше всё работает офлайн. API: `http://<АДРЕС_HA>:18765/v1`.

**Подключение к Assist**

1. HACS-интеграция **OpenAI Whisper Cloud** → Add integration → провайдер **Custom**.
2. Заполнить: Name `TinyASR`, URL `http://127.0.0.1:18765/v1` (или LAN-IP HA), API key =
   `api_key` из настроек дополнения (или пустой), Model `whisper-1`, Streaming upload —
   включён.
3. *Настройки → Голосовые ассистенты → Assist* → распознавание речи `stt.tinyasr`.

**Опции:** `languages` (какие языки скачать), `beam` (1–8, по умолчанию 4), `threads`
(0 = все ядра), `paragraph` (абзацы), `api_key` (Bearer-токен, необязательно).

**Языки:** 75 языков (ru, en, uk, de, fr, es, pl, tr, zh, ar и др.). Язык, выбранный при
первом запросе, докачивается автоматически и кэшируется в `/data/models`.

**Скорость:** 20–30× реального времени на 2 ядрах x86, память ~100 МБ, без GPU.
