# Security

This is a public repository that trades on an exchange account.
The keys can move money; the repository is read by strangers and by cloud LLMs.

## 1. The rules

| # | Rule |
|---|---|
| 1 | Secrets live only in `.env` on the host. Never in code, `compose.yaml`, the image, a test, a log, a prompt or a commit. |
| 2 | **An AI agent never reads `.env`** or a container's environment (`docker inspect`, `docker exec … env`, `/proc/*/environ`). Use `.env.example` to learn the names. |
| 3 | Secrets are `SecretStr` in `config.Settings` and leave it only with `.get_secret_value()` at the one call that needs them. |
| 4 | Each process gets the least key it needs: the bot the testnet trading key; the monitor read-only keys; the recorders none. |
| 5 | The order client trades **testnet only**. Mainnet trading is the owner's alone. |
| 6 | Servers listen on loopback. An endpoint that changes anything checks a token and the `Origin`. |
| 7 | No personal data, balances, account ids or keys in requests to outside services, LLM providers included. |
| 8 | New dependencies are few, pinned to a floor, from known projects, and justified in the pull request. |

## 2. Secrets

✅ Right: keys are `SecretStr`, under the provider's own variable names (`src/agentic_daytrade_lab/config.py`):

```python
google_api_key: SecretStr | None = Field(
    default=None, validation_alias=AliasChoices("GOOGLE_API_KEY", "ADL_GOOGLE_API_KEY")
)
deribit_client_id: SecretStr | None = Field(default=None, validation_alias="DERIBIT_CLIENT_ID")
```

`SecretStr` prints as `**********`, so a log of the settings or an exception never shows the key.

✅ Right: keys reach a child process through the environment, never the command line (`src/agentic_daytrade_lab/orchestrator/board.py`, `run`):

> `env` adds variables (API keys) through the process environment, never the command line, so they don't show in `ps` or in an error message.

✅ Right: a token stays in its process (`monitor/account.py`): "The access token stays in this process: never logged, never sent to the browser." Errors keep "The class and Deribit's message only: never the request, which holds the token."

❌ Wrong:

```python
log.info("auth with %s / %s", settings.deribit_client_id.get_secret_value(), secret)
subprocess.run(["aider", "--api-key", key, ...])  # visible in ps and in errors
raise RuntimeError(f"auth failed: {request}")  # the request holds the secret
API_KEY = "gsk_live_..."  # committed forever
```

`.gitignore` ignores `.env` and `.env.*` (except `.env.example`), `.adl/`, `/data/` and `/research-data/`. Never force-add them.

## 3. Keys and environments

| Key (in `.env`) | Scope | Who reads it | Guard in code |
|---|---|---|---|
| `DERIBIT_CLIENT_ID` / `_SECRET` | testnet `trade:read_write`, the bot's own sub-account | the execution client only | `execution/client.py`: `DERIBIT_ENV` must be `testnet` and the host test.deribit.com, else `NotTestnet` before any connection |
| `DERIBIT_READ_CLIENT_ID` / `_SECRET` | testnet `account:read` | the monitor's top bar | `monitor/account.py`: a token with any `read_write` scope is refused |
| `DERIBIT_MAINNET_READ_CLIENT_ID` / `_SECRET` | mainnet, read-only | the monitor's raw flow (`ADL_FLOW_RAW=true`) | `read_write` refused; never the testnet key |
| `GOOGLE_API_KEY` | Gemini's free tier | the orchestrator (`llm.py`), Aider through the environment (`GEMINI_API_KEY`) | a provider without a key is left out (ADR 0004); free tiers only (ADR 0011) |
| `ADL_LANGFUSE_*` | traces | `orchestrator/tracing.py` | unset: nothing is sent |

There is no mainnet trading key, and no code path should need one. Anything that would trade real money is the owner's decision (docs/process.md, "Deploying").

## 4. The monitor: loopback, token, Origin

The monitor has no login. Its safety is that only this machine can reach it.

| Layer | Where |
|---|---|
| Binds `127.0.0.1` by default | `monitor/cli.py`: `--host` default `"127.0.0.1"`, "no login yet: keep it local" |
| Published on loopback only | `compose.yaml`: `"127.0.0.1:${ADL_MONITOR_PORT:-8000}:8000"` |
| Data mounted read-only | `compose.yaml`: `${ADL_DATA_DIR:-data}:/app/data:ro` |
| Every POST needs a per-page token | `monitor/manual.py`: header `X-ADL-Token`, from `GET /api/manual/session`, compared with `secrets.compare_digest`; every non-GET under `GUARDED`: `/api/manual/`, `/api/bot/`, `/api/flow-labels`, `/api/settings/trading-mode`, `/api/cases` (#370) |
| Every POST needs the monitor's own `Origin` and a loopback `Host` | `monitor/manual.py`: `LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})`; else 403 |
| No CORS headers | another origin cannot read a token |
| The monitor never holds the trading key | a POST writes a command file; the bot executes it (`bot/manual_channel.py`) |

✅ Right: a new endpoint that changes state reuses the checks in `monitor/manual.py`.

❌ Wrong:

```python
@app.post("/api/settings/thing")
def set_thing(body: dict[str, Any]) -> None:  # no token, no Origin, untyped body
    Path("/app/settings/thing.json").write_text(json.dumps(body))
```

```python
app.add_middleware(CORSMiddleware, allow_origins=["*"])  # any web page can now call it
```

```yaml
ports:
  - "8000:8000"          # every interface: the LAN, a café's Wi-Fi
```

## 5. Outside services and personal data

- Prompts to LLMs are built from this public repository's issues, code and diffs only (ADR 0004). Gemini's free tier may train on prompts.
- Never put in a prompt, an HTTP header, a URL or a payload: the owner's name or email, balances, account ids, positions, the contents of `.env`, the journal's P&L.
- The orchestrator sends no telemetry unless `ADL_LANGFUSE_*` is set; tests check that nothing is sent without it.
- A client that needs a User-Agent uses a generic name, not a person's.
- Public repository: no balances beyond the PRD's example figures, no keys, no account ids (the product-manager skill's rule).

## 6. The coding agent's sandbox

`src/agentic_daytrade_lab/orchestrator/coding.py` limits the premium coder to the worktree and to the checks:

```python
ALLOWED_COMMANDS = (
    ".venv/bin/pip install -q -e '.[dev]'",
    ".venv/bin/ruff *",
    ".venv/bin/mypy *",
    ".venv/bin/pytest *",
    "git status *",
    "git diff *",
)
DENIED_TOOLS = ("WebFetch", "WebSearch", "Task", "NotebookEdit")
```

No push, no `gh`, no network: the orchestrator commits, pushes and opens the pull request itself.
`pip` may install only the repository's own package, because installing a package runs its code.
Do not widen these lists in a feature pull request. A change here is a security change and says so in its title.

## 7. Dependency hygiene

- Add a dependency only when the standard library or an existing one cannot do it in a few lines.
- Put it in the narrowest extra (`dev`, `monitor`, `rag`, `ml`, …), with a floor version and a comment saying why (`pyproject.toml`).
- Prefer well-known, maintained projects. Check the name: typosquats look one letter off.
- Never `pip install` an arbitrary package from a test or a script at run time.
- Frontend: `npm ci` from `package-lock.json`; commit the lock file with any change to `package.json`.

## 8. Security checklist for a pull request

- [ ] No secret, token, `.env` content or account id in the diff, the tests, the logs or the PR text.
- [ ] Any new key is a `SecretStr` in `config.py` and a blank line in `.env.example`, with its scope in a comment.
- [ ] Any new server binds loopback; any new writing endpoint has the token and `Origin` checks.
- [ ] Any new outside call sends no personal data, and says in a comment what it sends.
- [ ] Any new dependency is justified, in the narrowest extra.
- [ ] Nothing widens `ALLOWED_COMMANDS`, `DENIED_TOOLS` or the testnet guard.
