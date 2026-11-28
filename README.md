# Spin & Dare

A browser-based, real-time group dare game. The static frontend is designed for GitHub Pages; the Python API and WebSocket room server are configured for Render.

## How to play

1. The host creates a room and shares the six-character code.
2. Friends join with their names. At least two players are needed.
3. The host spins the wheel. The server randomly chooses one player for the round.
4. Everyone else can submit one dare. The host draws a random dare from the submissions.
5. The selected player does the dare if comfortable, then marks it done.
6. Every other player approves. Once everyone approves, the room returns to the lobby for another round.

Keep dares respectful and safe. Players can pass or leave at any time.

## Deploy the backend to Render

1. Push this project folder to a GitHub repository.
2. In Render, create a **Blueprint** from that repository and select `render.yaml`.
3. Wait for the `spin-and-dare-api` web service to finish deploying. Its health endpoint is `/health`.

The room state is held in the running process's memory. Rooms are temporary and will be lost if the service restarts or scales to multiple instances. Use a single instance for this starter version.

## Deploy the frontend to GitHub Pages

1. In the GitHub repository, open **Settings → Pages** and choose **GitHub Actions** as the build and deployment source.
2. Push to the `main` branch. The included workflow publishes the `frontend` folder.
3. Open the published site and enter your Render service URL (for example, `https://spin-and-dare-api.onrender.com`) in **Game server URL**. It is saved in that browser.

The Render service allows cross-origin requests by default to make first-time setup straightforward. For a restricted deployment, set its `CORS_ORIGINS` environment variable to the exact GitHub Pages origin, such as `https://your-user.github.io`.

## Run locally

In PowerShell, from this project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Set-Location backend
uvicorn main:app --reload
```

Open `frontend\index.html` in a browser and set **Game server URL** to `http://127.0.0.1:8000`. For cross-origin local development, set `CORS_ORIGINS=*` before starting the server.

To run the backend tests, install the test dependencies from the project root, then run them from the `backend` folder:

```powershell
pip install -r backend\requirements-dev.txt
Set-Location backend
python -m unittest
```
