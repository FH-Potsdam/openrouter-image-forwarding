# OpenRouter Chat

A lightweight Node.js proxy server and browser-based chat UI that connects to the [OpenRouter](https://openrouter.ai) API. OpenRouter provides a unified interface to hundreds of language models (OpenAI, Anthropic, Google, Meta, Mistral, and more) through a single OpenAI-compatible endpoint.

## Features

- **Model selector** — choose from every model available on your OpenRouter account; the list is loaded dynamically on startup
- **Streaming responses** — assistant replies stream token-by-token via Server-Sent Events
- **Markdown rendering** — assistant messages are rendered as formatted HTML (headings, lists, code blocks, tables, blockquotes) via [marked](https://marked.js.org/) with [DOMPurify](https://github.com/cure53/DOMPurify) sanitization
- **Structured system prompt** — Name, Role, Tonality, and Task fields (in a collapsible section, closed by default) compose into a structured markdown system prompt; Name is UI-only and never sent to the model
- **Settings export/import** — save the system prompt fields and generation parameters to a JSON file (named after the Name field) and restore them later
- **Parameter info boxes** — tap-to-toggle inline explanations for each generation parameter (temperature, top P, penalties, max tokens, top K, seed), usable on touch and desktop
- **Speech output** — reads assistant responses aloud via the Web Speech API, with voice, rate, and pitch controls persisted in localStorage
- **Multi-chat history** — conversations are saved to a sidebar (localStorage-backed); start, switch between, and rename chats
- **Reset** — a sidebar button deletes all chats at once, after a confirmation dialog that offers to download them all first
- **Multi-turn conversation** — full message history is maintained in the browser and sent on each request
- **Conversation download** — download the current conversation as a plain-text file from the chat header (via the share sheet where supported)
- **Image generation** — separate page with three tools: **Generate Image** (text-to-image, with optional aspect ratio and a reference image for img2img), **Image to Prompt** (describe an uploaded image as a generation prompt), and **Improve Prompt** (expand a rough prompt into a detailed one)
- **Reference image handling** — drag-and-drop or file-picker upload, a pasted image URL, or reusing a previously generated image as a reference, all sharing one removable preview box
- **Tool switcher** — a "Tools" dropdown in the sidebar switches between Chat and Images, carrying the key and language along
- **Localization** — EN/DE language toggle available on every page, driven by `public/i18n.js`
- **Error handling** — maps API error codes (invalid key, no credits, rate limits, etc.) to plain-language messages
- **Key via URL** — no server-side secrets; each user supplies their own API key in the URL
- **Guided key entry** — `key.html` lets a user paste their API key once and pick a destination (Chat or Images); the key is then automatically attached to that page's URL
- **Privacy notice** — a data-protection modal is shown on every page load of the chat and image tools, informing users that nothing is persisted beyond the browser session

## Requirements

- Node.js 18 or later (built-in `fetch` is required)
- An [OpenRouter](https://openrouter.ai) API key

## Getting started

```bash
# 1. Install dependencies
npm install

# 2. Start the server (with live reload)
npm run dev

# 3. Open the app — replace YOUR_KEY with your OpenRouter key
open http://localhost:3000/chat.html?key=YOUR_KEY
```

For production:

```bash
npm start
```

The port defaults to `3000` and can be overridden with a `PORT` environment variable or in `.env`:

```ini
PORT=1515
```

`npm run open:key` / `npm run dev:open` instead open `public/key.html` directly through VS Code Live Server on port `5500`; in that setup, point `public/config.js`'s `BASE_PATH` at the running backend.

## Pages

### `/chat.html` — Chat interface

The main chat application. Requires a `key` URL parameter containing your OpenRouter API key.

```
http://localhost:3000/chat.html?key=YOUR_KEY
```

If no key is present the page replaces itself with an instruction screen. Assistant responses are rendered as formatted markdown (headings, lists, fenced code blocks with syntax-aware theming, tables, blockquotes).

Conversations are listed in a sidebar and persisted to localStorage. You can start a new chat (sidebar button or **Start new conversation** in settings), switch between saved chats, and rename a chat via its pencil icon in the sidebar or by clicking the title above the settings (Enter/blur saves, Escape cancels). There is no per-chat delete: **Reset** at the bottom of the sidebar deletes all chats after a confirmation dialog, which offers **Download all chats** as a single text file first.

The system prompt section is collapsed by default. It is composed from four fields — **Name** (UI-only, shown in the chat but never sent to the model), **Role**, **Tonality**, and **Task** — merged into a structured markdown prompt sent with every request. These fields, along with the generation parameters, can be saved to and restored from a JSON file via the Export/Import buttons in settings. Each generation parameter has a tap-to-toggle info button with an inline explanation.

Assistant replies can be read aloud via the speech-output toggle in the chat header, with voice, rate, and pitch configurable in a dedicated settings section. The Download button in the chat header saves the current conversation as plain text (disabled while the chat is empty). A JSON export (`downloadChatJson` in `chat.js`) still exists but is not wired to the UI.

### `/image.html` — Image tools

Three image-related tools in one page: **Generate Image**, **Image to Prompt**, and **Improve Prompt**. Requires the same `key` URL parameter. The sidebar's Tools dropdown (`nav.js`) switches between this page and the chat, carrying `key` and `lang` along.

```
http://localhost:3000/image.html?key=YOUR_KEY
```

The reference image used for img2img generation can come from an uploaded file (drag-and-drop or file picker), a pasted image URL, or a previous result reused as a reference — all sharing one preview box with a Remove button that clears whichever source is active.

### `/key.html` — API key entry

The guided entry point for users who don't already have a `?key=` URL. A standalone form where the user pastes their OpenRouter API key once; on submit they choose a destination — **Chat** or **Images** — and the key is automatically attached as `?key=` to that page's URL, so the user never has to build the link themselves. Not linked from the main application — share this URL directly with new users.

```
http://localhost:3000/key.html
```

### `/credits.html` — API key details

Shows details for the key passed in the URL, fetched directly from the browser via `GET https://openrouter.ai/api/v1/key` (not proxied through the local server). Displays label, credit limit, remaining credits, limit reset cadence, all-time/daily/weekly/monthly usage (regular and BYOK), free-tier status, and whether BYOK usage counts toward the limit.

```
http://localhost:3000/credits.html?key=YOUR_KEY
```

## Project structure

```
magnific-forwarding/
├── server.js          # Express proxy server
├── package.json
├── .env               # PORT override (optional)
├── .env.example
└── public/
    ├── chat.html          # Chat UI
    ├── chat.js            # Chat client JS
    ├── image.html         # Image tools UI (generate / image-to-prompt / improve)
    ├── app.js             # Image tools client JS
    ├── key.html           # Standalone API key entry page
    ├── credits.html       # API key details & usage page
    ├── i18n.js            # EN/DE strings and language-toggle logic, shared by all pages
    ├── config.js          # Runtime config (BASE_PATH used by app.js / chat.js)
    ├── nav.js             # Sidebar "Tools" dropdown (Chat ⇄ Images, keeps key + lang)
    ├── privacy-modal.js   # Privacy/data-protection modal (shown on every session start)
    ├── style.css          # Shared styles (all pages, incl. key/credits)
    ├── tokens.css         # Design tokens mirrored from the Figma variables
    └── assets/            # Logos and icons
requirements.txt       # Python packages for the browser tests
setup_tests.py         # One-step test environment setup
tests/
    ├── server/            # Node test runner: server.js against a mock OpenRouter
    └── e2e/               # Playwright (Python): browser tests, mocked and live
```

## How the API key works

The key is read from `?key=` in the browser URL. The frontend attaches it as an `x-api-key` header on every request to the local server. The server converts it to `Authorization: Bearer <key>` before forwarding to OpenRouter. The key is never written to disk or logged.

Because multiple users each supply their own key, a single running server instance can serve many users simultaneously.

## Backend API routes

All routes require the `x-api-key` request header.

| Method | Route | Description |
|--------|-------|-------------|
| `GET` | `/api/models` | Returns the list of models available to the key, proxied from `GET https://openrouter.ai/api/v1/models` |
| `POST` | `/api/chat` | Streams a chat completion, proxied from `POST https://openrouter.ai/api/v1/chat/completions` |
| `POST` | `/api/generate-image` | Generates an image via `chat/completions` with `modalities: ["image"]`; accepts an optional `reference_image` (base64 data URL or HTTPS URL) for img2img and an optional `aspect_ratio` |
| `POST` | `/api/image-to-prompt` | Streams a generated prompt describing an uploaded image, using a fixed server-side system prompt |
| `POST` | `/api/improve-prompt` | Streams an expanded, detailed version of a rough prompt, using a fixed server-side system prompt |

Any base64 reference/uploaded image is resized server-side (via `sharp`) so its longest edge is ≤ 1024px before being sent to OpenRouter; HTTPS image URLs are passed through unchanged. The JSON body limit is 20 MB to accommodate base64 images.

### `/api/chat` request body

```json
{
  "model": "openai/gpt-4o",
  "messages": [
    { "role": "system", "content": "You are a helpful assistant." },
    { "role": "user", "content": "Hello" }
  ],
  "temperature": 0.7,
  "top_p": 1,
  "frequency_penalty": 0,
  "presence_penalty": 0,
  "max_tokens": 1024,
  "top_k": 0,
  "seed": 0
}
```

`messages` carries the full conversation, including the composed system prompt as a leading `system`-role message when one is set — the server does not build the system prompt itself, it forwards `messages` as given. The sampler fields (`temperature`, `top_p`, `frequency_penalty`, `presence_penalty`, `max_tokens`, `top_k`, `seed`) are all optional and only forwarded when present. The server always requests `"stream": true` from OpenRouter and forwards the SSE response directly to the browser.

### Streaming format

The server passes through OpenRouter's SSE stream unchanged. Each event is a standard OpenAI-compatible chunk:

```
data: {"choices":[{"delta":{"content":"Hello"},"index":0}]}

data: [DONE]
```

Errors that arrive inside the stream (e.g. mid-generation quota exhaustion) include an `error` field and are surfaced to the user by the frontend.

## Error handling

HTTP error codes from OpenRouter are forwarded to the browser. The frontend maps them to user-readable messages:

| Status | Message shown |
|--------|---------------|
| 401 | Invalid or missing API key |
| 402 | Insufficient credits — add credits at openrouter.ai |
| 403 | Access denied |
| 400 / 422 | Bad request — surfaces the API's own message |
| 429 | Rate limit reached, retry shortly |
| 500 | OpenRouter internal error |
| 502 / 503 / 504 | Service temporarily unavailable |
| 413 | Image too large — returned by the local server when the request body exceeds the 20 MB limit |

## Model loading

On startup the frontend fetches `/api/models` and populates the model selector, grouping models by provider. While the request is in flight a curated fallback list of seven popular models is shown so the user can start chatting immediately. If the fetch fails, the fallback list remains.

## Testing

There are two test suites:

| Suite | Tooling | What it covers |
|-------|---------|----------------|
| `tests/server/` | Node's built-in test runner | `server.js` started as a child process against a mock OpenRouter: auth header handling, request forwarding for every route, SSE passthrough, image resizing, invalid images, 413, upstream errors, unreachable upstream |
| `tests/e2e/` | Playwright + pytest (Python) | The real UI in Chromium, driving `server.js` against a mock OpenRouter (`mock_openrouter.py`): key page, privacy modal, language toggle, tool switching, chat (streaming, markdown, system prompt, parameters, history sidebar, renaming, new conversation, reset, downloads, settings import/export, errors) and image tools (generation, aspect ratios, reference images, image-to-prompt, improve prompt), plus the credits page |
| `tests/e2e/test_live.py` | same, marked `live` | The same flows against the real OpenRouter API, using `OPENROUTER_API_KEY` from `.env` |

### Setup (once)

```bash
python3 setup_tests.py        # or: npm run setup:test
```

The script is safe to re-run (`--recreate` rebuilds `.venv` from scratch). It checks for Node.js 18+, runs `npm install`, creates the Python virtualenv in `.venv`, installs `requirements.txt` into it, downloads Playwright's Chromium, and creates `.env` from `.env.example` if missing.

For the live tests, put a key in `.env` (see `.env.example`). It is only read by the tests; the server itself still takes keys from the URL.

### Running

```bash
npm test               # server tests (no network)
npm run test:e2e       # browser tests against the mock API (no credits used)
npm run test:live      # browser tests against the real API (uses a few cents of credit)
npm run test:all       # everything
LIVE_IMAGE=1 npm run test:live   # also run live image generation (more expensive)
```

Pass extra pytest options directly, e.g. `.venv/bin/pytest -k chat --headed`. Live models can be changed with `LIVE_TEXT_MODEL` (default `openai/gpt-4o-mini`) and `LIVE_IMAGE_MODEL` (default `google/gemini-2.5-flash-image`). The browser tests need internet access for `chat.html`'s CDN scripts (marked, DOMPurify).

The server reads `OPENROUTER_BASE_URL` (default `https://openrouter.ai/api/v1`); the tests use it to point the server at the mock.

## License

See [LICENSE](LICENSE).
