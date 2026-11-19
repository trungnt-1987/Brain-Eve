# Eve web

React 18 + Vite + TypeScript, i18next (vi/en, default vi). Node 22.12+.

```bash
npm ci
npm run dev        # http://127.0.0.1:5173, proxies /api to the server on 127.0.0.1:8000
npm run lint && npm run typecheck && npm test && npm run build
```

The dev origin `http://localhost:5173` / `http://127.0.0.1:5173` is in the server's default
`EVE_ALLOWED_ORIGINS`. Sessions use an HttpOnly cookie; state-changing calls send the
`X-CSRF-Token` returned by `/api/auth/login` and `/api/auth/session` (see `src/api.ts`).
