# AI Research Assistant

Enter a topic, follow the researcher, analyst and writer, and download the finished report as Markdown. The React interface connects to a FastAPI backend over Server-Sent Events.

Demo mode runs locally and produces a sample research outline. Set an OpenRouter key to generate a model-written brief with findings, uncertainties and next steps. Live mode uses the model’s knowledge and the outputs of the preceding agents. Verify factual claims against primary sources before using a report.

## Run locally

Use Python 3.11+ and a Node.js version supported by the frontend build (20.19+ on the 20.x line, or 22.12+). Run each block in a separate terminal, starting from the repository root.

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. The backend opens the interactive API documentation at [localhost:8000](http://localhost:8000). The [health endpoint](http://localhost:8000/health) returns `{"status":"ok"}`.

### Frontend

```bash
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). Enter a topic of up to 300 characters and select **Generate report**. Select **Download .md** to save the result. A brief connection interruption resumes from the last received update while the page remains open.

### Enable live reports

Copy `backend/.env.example` to `backend/.env`, set `OPENROUTER_API_KEY`, and restart the backend. Leave the key empty for demo mode. Keep credentials in the backend environment.

| Variable | Where to set it | Purpose |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | Backend | Enables live generation. |
| `OPENROUTER_MODEL` | Backend | Model ID. Defaults to `openrouter/free`. |
| `ALLOWED_ORIGINS` | Backend | Comma-separated frontend origins. Defaults to localhost and 127.0.0.1 on port 5173. |
| `VITE_API_URL` | Frontend | Backend URL. Defaults to `http://localhost:8000`. Set before building or starting Vite. |

## Verify changes

With the backend environment active, run `python -m unittest discover -s backend` from the repository root. Tests exercise demo mode, a simulated provider, failed requests and stream replay. From `frontend`, run `npm run lint` and `npm run build`.

## Deployment

Serve the contents of `frontend/dist` after running `npm ci && npm run build` in the frontend directory. Set `VITE_API_URL` to the public backend URL before building. Set `ALLOWED_ORIGINS` to the deployed frontend origin.

Start the backend from `backend` with `python -m uvicorn main:app --host 0.0.0.0 --port "$PORT"`. Use one worker because active jobs and replayable events live in process memory. A restart clears them. The server accepts eight concurrent jobs, and keeps completed runs available for reconnection for up to ten minutes, subject to a 100-job capacity.
