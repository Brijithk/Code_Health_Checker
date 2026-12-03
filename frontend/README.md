# Code Health Checker: frontend

React + TypeScript + Vite + Tailwind CSS.

    npm install
    npm run dev        # http://localhost:5173
    npm run typecheck
    npm run build

The dev server proxies `/api` to the Django backend (default
`http://127.0.0.1:8000`, override with `VITE_API_PROXY_TARGET` in `.env`).
The app builds and starts without the backend; pages show an error state
until it is reachable.
