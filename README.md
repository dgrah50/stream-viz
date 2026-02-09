# stream-viz

A real-time streaming SQL visualization tool. Write SQL queries against a [Timeplus Proton](https://github.com/timeplus-io/proton) streaming database and instantly see results rendered as live-updating data grids and charts powered by [Perspective](https://perspective.finos.org/).

The app provides a split-pane interface: a SQL editor on top (with table/column autocomplete) and a Perspective data viewer on the bottom. Run a streaming query and watch the results flow in and update in real time -- including support for tumbling window aggregations and filtered streams.

## Architecture

- **Backend** (Python/FastAPI): WebSocket server that executes streaming SQL queries against Timeplus/Proton, manages query lifecycle (start/stop/restart), and feeds results into Perspective tables over a second WebSocket channel.
- **Frontend** (React/TypeScript/Vite): CodeMirror-based SQL editor with schema-aware autocomplete, connected to Perspective viewers for live data grids and D3 charts. State managed with Zustand.

## Prerequisites

- Python 3.9+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- Node.js 18+
- A running [Timeplus Proton](https://github.com/timeplus-io/proton) instance

## Getting Started

### Timeplus Proton

Start a Proton instance with Docker:

```bash
docker run -d --name proton -p 8463:8463 -p 3218:3218 d.timeplus.com/timeplus-io/proton:latest
```

### Backend

```bash
# Install dependencies
uv sync

# Run the server
uv run python -m stream_viz.main
```

The backend runs on `http://localhost:8585` by default.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### Configuration

Create a `.env` file in the project root:

```env
TIMEPLUS_HOST=localhost
TIMEPLUS_PORT=8463
DEBUG=true
```

See `src/stream_viz/config.py` for all available settings.

## Development

```bash
# Install dev dependencies and pre-commit hooks
make install

# Run linting and type checks
make check

# Run tests
make test
```

## License

MIT
