# browser-monitor-playwright

[![CI](https://github.com/1852503270-dot/browser-monitor-playwright/actions/workflows/ci.yml/badge.svg)](https://github.com/1852503270-dot/browser-monitor-playwright/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

English | [简体中文](README.zh-CN.md)

A browser automation sample that **reuses a saved login state, polls a page on a schedule, records every change and captures a screenshot on failure**, built with Python 3.12 and [Playwright](https://playwright.dev/python/).

It ships with a local demo site written with the Python standard library only (a login page, a session cookie and a dashboard whose number changes on demand), so **the whole flow can be demonstrated offline**: no external website, real account or API key is needed.

## Features

| Capability | Where | What it does |
| --- | --- | --- |
| Login state reuse | `src/browser_monitor/playwright_adapter.py` | When the target page redirects to the login page, the monitor logs in once and saves Playwright's `storage_state.json`. On later runs it starts from the saved state and skips the login form. If the session has expired, it logs in again and overwrites the saved state. |
| Scheduled monitoring | `monitor.py`, `src/browser_monitor/runner.py` | Polls the text of one CSS selector every `--interval` seconds, or a single time with `--once`. |
| Change alerts | `src/browser_monitor/diff.py`, `artifacts/changes.jsonl` | When the text differs from the previous value (after whitespace is normalised), one JSON line is appended with the timestamp, old value, new value, URL and selector. |
| Retries and failure screenshots | `src/browser_monitor/runner.py` | Each poll is attempted up to `retries` times, rebuilding the page context between attempts. If it still fails, a full-page screenshot is saved to `artifacts/screenshots/` and the error is written to the log. |
| Offline demo site | `demo_site/server.py` | `/login`, `/` (dashboard), `/change` and `/logout`. |

## How login state reuse works

1. The monitor opens the target URL in a new browser context. If `storage_state.json` already exists, the context is created from that file, so the session cookie is sent with the first request.
2. If the browser lands on a page whose URL contains `login.url_includes`, the monitor treats it as the login page, fills in the username and password, and submits the form.
3. After a successful login it saves the storage state (cookies and `localStorage`) to `artifacts/storage_state.json` and returns to the target page.
4. If the site invalidates the session later, the next poll is redirected to the login page again and the monitor logs in and re-saves the state automatically.

Restarting the monitor does not submit the login form again, which the integration tests verify against the demo site's login counter.

## 3-minute offline demo

Requirements: Python 3.11 or newer (CI uses 3.12).

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium

# Terminal 1: start the local demo site at http://127.0.0.1:8765 (demo / demo123)
python demo_site/server.py

# Terminal 2: poll the order counter on the dashboard every 5 seconds
python monitor.py --interval 5
```

In a third terminal, change the number and watch the monitor report it:

```bash
curl "http://127.0.0.1:8765/change?to=250"   # set a new value
curl "http://127.0.0.1:8765/change?by=3"     # add 3 to the current value
curl "http://127.0.0.1:8765/change"           # add 1 (default)
```

The monitor prints log lines in Chinese. They read as "change detected (initial): None -> '100'" and "change detected (change): '100' -> '250'":

```
2026-12-20 08:00:00 INFO 检测到变化（initial）：None -> '100'
2026-12-20 08:00:10 INFO 检测到变化（change）：'100' -> '250'
```

All output goes to `artifacts/`, which is ignored by `.gitignore`:

| File | Content |
| --- | --- |
| `changes.jsonl` | One JSON object per line for each change (fields are described below) |
| `storage_state.json` | The Playwright storage state (cookies and `localStorage`) that is reused on the next run |
| `state.json` | The last observed value, so comparisons continue after a restart |
| `screenshots/failure-*.png` | Full-page screenshots taken when a poll fails |
| `monitor.log` | Run log: retry warnings, the failure reason and the screenshot path |

### `changes.jsonl` fields

Each line is a self-contained JSON object:

```json
{"timestamp": "2026-12-20T10:23:33+00:00", "event": "initial", "url": "http://127.0.0.1:8765/", "selector": "#metric-value", "old_value": null, "new_value": "100"}
{"timestamp": "2026-12-20T10:23:35+00:00", "event": "change", "url": "http://127.0.0.1:8765/", "selector": "#metric-value", "old_value": "100", "new_value": "250"}
```

| Field | Meaning |
| --- | --- |
| `timestamp` | When the change was observed, as an ISO 8601 timestamp in UTC |
| `event` | `initial` for the first value ever observed for this URL and selector, `change` for every later change |
| `url` | The page that was monitored |
| `selector` | The CSS selector that was read |
| `old_value` | The previous value, or `null` for an `initial` event |
| `new_value` | The new value |

## Command line

```bash
python monitor.py --once                                   # check once and exit; non-zero exit code means the read failed
python monitor.py --interval 30                            # poll every 30 seconds
python monitor.py --url http://127.0.0.1:8765/ --selector "#metric-value"
python monitor.py --retries 5                               # up to 5 attempts per poll
python monitor.py --config config.json                     # use your own configuration
python monitor.py --show-browser                           # show the browser window
```

| Option | Default (from `config.example.json`) | Description |
| --- | --- | --- |
| `--config` | `config.example.json` | Path to a JSON configuration file; relative paths in the file are resolved against the file's directory |
| `--url` | `http://127.0.0.1:8765/` | Page to monitor |
| `--selector` | `#metric-value` | CSS selector whose text is read |
| `--once` | off | Check a single time and exit |
| `--interval` | `10` seconds | Delay between polls |
| `--retries` | `3` | Maximum number of attempts per poll after a failed read |
| `--show-browser` | headless | Show the browser window |

## Pointing it at your own site

1. Copy the configuration: `cp config.example.json config.json` (`config.json` is ignored by `.gitignore` and will not be committed).
2. Edit `url`, `selector` and the account and field selectors in `login`:

```json
{
  "url": "https://example.com/dashboard",
  "selector": "#price",
  "login": {
    "url_includes": "/signin",
    "username": "your-account",
    "password": "your-password",
    "fields": { "username": "#email", "password": "#password", "submit": "button[type=submit]" }
  }
}
```

3. Set `login` to `null` if the page does not require a login.
4. Start it with `python monitor.py --config config.json --interval 60`.

The monitor decides that it is on the login page when the browser address contains `login.url_includes` after opening `url`. If the browser is still on the login page after submitting the form, the poll is treated as a failure and goes through the usual retries, screenshot and log.

The `browser` option selects the browser. By default the monitor uses the Chromium downloaded by `playwright install chromium`. Set `channel` to `"chrome"` or `"msedge"` to use a browser installed on the machine, and `args` to pass extra launch arguments (for example `["--no-sandbox"]` in some Linux containers).

## Tests and CI

```bash
pip install -r requirements.txt
python -m playwright install chromium
python -m pytest -v
```

The suite contains 47 tests:

| File | Tests | Needs a browser | Covers |
| --- | --- | --- | --- |
| `tests/test_diff.py` | 12 | no | Text normalisation and change detection |
| `tests/test_storage.py` | 7 | no | `state.json` and JSONL storage |
| `tests/test_runner.py` | 9 | no | Retries, failure screenshots and logging, change records, the polling loop (fake adapter) |
| `tests/test_config.py` | 7 | no | Configuration loading and command line overrides |
| `tests/test_demo_site.py` | 6 | no | The demo site's login, session and `/change` behaviour |
| `tests/test_integration.py` | 6 | yes | Real Chromium against the local demo site |

- The 41 unit tests use a fake adapter for the browser and run without one.
- The 6 integration tests start the demo site on `127.0.0.1` and drive it with real Playwright and Chromium. They cover logging in and saving the storage state, reusing that state without logging in again, logging in again after the session is invalidated, recording a change in `changes.jsonl`, and failure screenshots for a wrong password and a missing selector. When no browser is available they are skipped.
- CI (`.github/workflows/ci.yml`) runs on every push to `main` and on every pull request. It uses Python 3.12, installs `requirements.txt`, installs Chromium with `python -m playwright install --with-deps chromium` and runs `python -m pytest -v -rs` with `BROWSER_MONITOR_REQUIRE_BROWSER=1` set, so a skipped integration test fails the build instead of passing silently.
- All tests only talk to `127.0.0.1`. Nothing in the suite accesses the internet.

## Compliance

Use this project only on **sites you are authorised to automate**: your own systems, systems a client has hired you to work on in writing, or sites whose terms explicitly allow automation. Before you run it against a site, make sure that:

- you are allowed to log in to the site and access it automatically, and that doing so does not break its terms of service or its `robots` rules;
- your polling interval is reasonable and does not put extra load on the site;
- when a CAPTCHA, SMS code or QR-code check appears, the account owner completes it by hand. This project does not offer, and does not attempt, any way to bypass CAPTCHAs or anti-bot checks;
- the repository only contains the demo account (`demo` / `demo123`). Never commit real cookies, accounts, passwords, API keys or client data. `config.json` and `artifacts/` are ignored by `.gitignore`, but check your changes before committing anyway.

## Limitations

- It monitors the text of **one CSS selector on one URL**. Multiple pages or selectors, numeric thresholds and notification channels (email, webhooks) are not supported.
- A change is a difference between whitespace-normalised strings. Numbers are not compared as numbers.
- The login flow only supports a username, password and submit button form, and detects the login page by a URL fragment. CAPTCHAs, SSO and multi-step logins require extending `PlaywrightAdapter._login`.
- State and change records are stored in local files without concurrency control, so only one monitor process should use a configuration directory at a time.
- Only Chromium is used. Scheduling is an in-process polling loop; to keep it running long term, combine it with a system scheduler or a process supervisor.

## Project layout

```
monitor.py                     Command line entry point
config.example.json            Example configuration (demo account)
demo_site/server.py            Offline demo site built on the standard library
src/browser_monitor/
  config.py                    Configuration loading and path resolution
  diff.py                      Text normalisation and change detection
  runner.py                    Polling, retries, screenshots and change records
  playwright_adapter.py        Playwright adapter (saving and reusing the login state)
  storage.py                   Reading and writing state.json and JSONL files
tests/                         Unit tests and integration tests against the local demo site
```

## License

[MIT](LICENSE)
