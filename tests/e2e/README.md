# End-to-end tests (EVE-054)

Unit tests live next to their code (`server/tests`, `web/src/**/*.test.ts`). This folder holds the
Playwright suite that drives the real web app against a real Eve server.

| Piece | What it is |
|---|---|
| `stack/fake_ollama.py` | Deterministic stand-in for Ollama on 127.0.0.1:11434 (the real GPU host is EVE-064) |
| `stack/start-server.sh` | Wipes `.e2e/`, runs `stack/bootstrap.py` (key, migrations, test owner with TOTP), starts Eve on 127.0.0.1:8000 |
| `playwright.config.ts` | Starts the processes above and `vite preview` on 127.0.0.1:5173; projects `setup` → `app` → `mobile` → `logout` |
| `specs/` | Login + TOTP, language, chat, Second Brain, reminders/inbox, Kanban, learning, tools/channels panels, black-box security, phone layout, logout |

```bash
pip install -e ../../server          # or point EVE_PYTHON at a venv that has it
npm ci && npx playwright install chromium
npx playwright test                  # about 20 s after the first build
```

To test the real nginx front end instead of `vite preview`, start the `eve-web` image on the host
network so that it reaches the test server as `eve-server`, then:

```bash
docker run -d --name eve-web-e2e --network host --add-host eve-server:127.0.0.1 eve-web:local
E2E_BASE_URL=http://127.0.0.1:8080 npx playwright test
```

Never point `EVE_DATA_DIR` of the E2E server at real data: `bootstrap.py` refuses folders that do
not look like an E2E folder or that already hold a database.
