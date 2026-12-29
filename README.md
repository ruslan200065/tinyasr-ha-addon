# TinyASR STT — Home Assistant add-on

Local, offline speech-to-text for Home Assistant powered by
[**TinyASR**](https://huggingface.co/TelegramMessenger/TinyASR) (Telegram Messenger):
INT4 Zipformer models, ~30–38 MB per language pack, 75 languages, punctuation,
capitalisation, word timestamps and automatic paragraph breaks.

- 🗣 **75 languages** across 40 packs — download only what you need
- 📦 **Tiny**: model ~35 MB, RAM ~100 MB, no GPU
- ⚡ **Fast**: 20–30× realtime on a 2-core x86 CPU (AVX2), ~1 s for a voice command
- 🔌 **OpenAI-compatible API** — `/v1/audio/transcriptions` (multipart and chunked
  streaming uploads), works with Home Assistant Assist through the
  [`ha-openai-whisper-stt-api`](https://github.com/fabio-garavini/ha-openai-whisper-stt-api)
  (HACS) custom provider, or any OpenAI-compatible STT client
- 📶 **Works completely offline** after the first model download
- 🧠 Model weights stay quantized in RAM (INT4), so it fits even small HA boxes

## Installation

1. In Home Assistant go to **Settings → Add-ons → Add-on store**.
2. Click **⋮ → Repositories**, add this repository URL:

   ```
   https://github.com/ruslan200065/tinyasr-ha-addon
   ```

3. Find **TinyASR STT**, click **Install** (first build compiles the Rust library, ~30 s–3 min
   on x86, longer on ARM).
4. On the add-on page open **Configuration** and set the languages you speak, e.g.:

   ```yaml
   languages:
     - ru
     - en
   beam: 4
   threads: 0
   paragraph: true
   api_key: ""
   ```

5. **Start** the add-on. Watch the log: it downloads the selected language packs from
   Hugging Face on first start (needs internet once), then serves
   `http://<HA_HOST>:18765/v1`.

## Connecting Home Assistant (Assist STT)

The add-on exposes an OpenAI-compatible transcription API. Use it with the HACS
integration [`ha-openai-whisper-stt-api`](https://github.com/fabio-garavini/ha-openai-whisper-stt-api):

1. Install/open `OpenAI Whisper Cloud` integration → **Add integration** → provider **Custom**.
2. Fill in:
   - **Name**: `TinyASR`
   - **URL**: `http://127.0.0.1:18765/v1`  
     (if HA core cannot reach 127.0.0.1, use the HA host LAN IP, e.g. `http://192.168.0.89:18765/v1`)
   - **API key**: the same value as the add-on option `api_key` (leave empty if you left it empty)
   - **Model**: `whisper-1` (the server accepts any model name)
   - **Streaming upload**: on (the server understands chunked streaming WAV)
3. In **Settings → Voice assistants**, pick the new `stt.tinyasr` engine for your pipeline.

> Any language code can be passed in the request (`ru`, `en`, `de-DE`, `zh-Hans`, …).
> If its pack was not pre-downloaded, the server downloads it on first request and caches it.

## Options

| Option | Type | Default | Description |
|---|---|---|---|
| `languages` | list of strings | `["ru"]` | Language codes to pre-download at start: `ru`, `en`, `uk`, `de`, `fr`, `es`, `it`, `pt`, `pl`, `tr`, `ar`, `zh`, … (any of the 75 languages). |
| `beam` | int 1–8 | `4` | Beam size for decoding. Lower = faster, higher = slightly more accurate. |
| `threads` | int 0–16 | `0` | CPU threads for inference. `0` = all cores. |
| `paragraph` | bool | `true` | Insert paragraph / line breaks with `tinypar`. |
| `api_key` | password | `""` | Optional Bearer token required for all API calls. |

## API

```bash
# Transcribe a Telegram voice note
curl -F file=@voice.ogg -F language=ru http://HA_HOST:18765/v1/audio/transcriptions
# -> {"text": "Афина, я не хочу, чтобы сегодня звонил будильник."}

# List available languages/models
curl http://HA_HOST:18765/v1/models

# Health / list of supported language codes
curl http://HA_HOST:18765/health
```

Also supports: `field audio_file`, `response_format=text`, `language` as
`ru-RU` / `zh-Hans` / etc., and `Transfer-Encoding: chunked` streaming uploads.

## Supported languages

`am ar as az ba be bg bn bs cs da de el en es et fa fi fr gu he hi hr hu hy id is it ja ka kk km kn ko ku ky lo lt lv mk ml mn mr ms my nl no or pa pl pt ro ru si sk sl sq sr sv ta te tg th tk tr tt uk ur uz vi yue zh`

Language packs are grouped (e.g. `en-ru-uk`, `fr-de`, `nl-sv-no-da-is-af`) — selecting one
language from a group downloads the whole shared pack (~30–38 MB).

## Notes

- **Offline**: everything except the one-time model download runs locally. No cloud API, no
  audio leaves your network (unless HA itself is remote).
- **ARM**: add-on declares `amd64` and `aarch64`; SIMD kernels use AVX2 on x86 and NEON/dotprod
  on ARM (build on ARM is slower).
- **Legal**: TinyASR models and library are licensed **GPL-3.0-or-later** (see `LICENSE`);
  shipping them requires the combined work to be GPL-compliant. VAD is
  [Silero VAD](https://github.com/snakers4/silero-vad) (MIT). Models were trained on
  YODAS v3 (CC BY 3.0).

---

## По-русски

**TinyASR STT** — локальный офлайн-распознаватель речи для Home Assistant на базе
[TelegramMessenger/TinyASR](https://huggingface.co/TelegramMessenger/TinyASR): INT4 модели по
~35 МБ на языковую группу, 75 языков, пунктуация и заглавные, ~100 МБ RAM, 20–30× реального
времени на CPU. Отдаёт OpenAI-совместимый API, языки качаются с Hugging Face при первом
запуске (потом всё офлайн).

**Установка:** *Настройки → Дополнения → Магазин дополнений → ⋮ → Репозитории* → добавить URL
этого репозитория → установить **TinyASR STT** → в конфигурации указать `languages` →
запустить. Подключение к Assist: интеграция `OpenAI Whisper Cloud` (HACS) с провайдером
**Custom**, URL `http://127.0.0.1:18765/v1`, ключ = `api_key` (если задан), модель любая
(`whisper-1`). В настройках голосового ассистента выбрать `stt.tinyasr`.
