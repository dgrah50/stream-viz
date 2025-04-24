# Monorepo Migration Plan: Turborepo-Driven Approach

This plan outlines the steps to migrate your existing React frontend and Python (`uv`-based) backend into a monorepo managed primarily by Turborepo.

**Assumptions:**

*   You have `node`, `npm`/`yarn`/`pnpm`, and `uv` installed.
*   We'll use `pnpm` for JS package management in this example, but `yarn` or `npm` workspaces can be substituted.
*   Your current projects are in separate directories, let's call them `current-frontend/` and `current-backend/`.

**Steps:**

1.  **Initialize Monorepo Root:**
    *   Create a new root directory for your monorepo (e.g., `my-monorepo/`).
    *   Navigate into the root directory: `cd my-monorepo`.
    *   Initialize a `package.json`: `pnpm init` (or `npm init -y` / `yarn init -y`).
    *   Install Turborepo as a root dev dependency: `pnpm add turbo --save-dev -W` (the `-W` flag tells `pnpm` to install it in the root workspace).
    *   Create a workspace configuration file (`pnpm-workspace.yaml`):
        ```yaml
        packages:
          - 'apps/*'
          - 'packages/*' # Optional: if you plan to have shared packages
        ```
    *   Create a basic `turbo.json` file at the root:
        ```json
        {
          "$schema": "https://turbo.build/schema.json",
          "pipeline": {
            "build": {
              "dependsOn": ["^build"],
              "outputs": ["dist/**", ".next/**", "build/**"]
            },
            "lint": {},
            "dev": {
              "cache": false,
              "persistent": true
            },
            "test": {
               "dependsOn": ["build"], // Optional: if tests need build artifacts
               "outputs": ["coverage/**"]
            },
            "clean": {
              "cache": false
            }
          }
        }
        ```
    *   Create the application directory: `mkdir apps`.

2.  **Move Frontend Project:**
    *   Copy the contents of `current-frontend/` into `my-monorepo/apps/frontend/`.
    *   Ensure `apps/frontend/package.json` has a unique `name` (e.g., `"@my-monorepo/frontend"`).
    *   Review scripts in `apps/frontend/package.json`. Ensure they are runnable from the root (e.g., paths might need adjusting if they were relative to the old project root). Standard `react-scripts` or Vite commands should generally work fine.

3.  **Move Backend Project:**
    *   Copy the contents of `current-backend/` into `my-monorepo/apps/backend/`.
    *   Keep the existing `apps/backend/pyproject.toml` as this is managed by `uv`.
    *   Create a `package.json` inside `apps/backend/`:
        ```bash
        cd apps/backend
        pnpm init # Or npm/yarn init
        # Make sure the name is unique, e.g., "@my-monorepo/backend"
        cd ../.. # Back to root
        ```
    *   Add scripts to `apps/backend/package.json` to wrap `uv` commands. Example:
        ```json
        {
          "name": "@my-monorepo/backend",
          "version": "1.0.0",
          "scripts": {
            "dev": "uv run python src/main.py", // Adjust path as needed
            "build": "echo 'No backend build step defined' && exit 0", // Add build command if needed
            "test": "uv run pytest", // Assuming pytest is used
            "lint": "uv run ruff check . && uv run mypy .", // Example linters
            "sync": "uv sync", // Script to install/sync Python deps
            "clean": "rm -rf .venv build dist *.egg-info .pytest_cache .mypy_cache"
          },
          // Add other fields like license, etc.
        }
        ```
        *Note: Adjust the actual commands based on your backend's structure and needs.*

4.  **Install Dependencies:**
    *   From the monorepo root (`my-monorepo/`), install all JavaScript dependencies: `pnpm install`.
    *   Install Python dependencies for the backend. You can do this manually first or use the Turbo task (see next step):
        ```bash
        cd apps/backend
        uv sync # Or uv pip install -r requirements.txt if using that
        cd ../..
        ```

5.  **Refine `turbo.json` Pipeline:**
    *   Update `turbo.json` to reflect dependencies and potentially add the Python `sync` task.
    *   Example refinements:
        ```json
        {
          "$schema": "https://turbo.build/schema.json",
          "globalDependencies": ["uv.lock"], // Trigger backend tasks if lockfile changes
          "pipeline": {
            "backend#sync": {
              "cache": false // Don't cache dependency installation
            },
            "backend#build": {
              // If backend build depends on uv sync completion
              "dependsOn": ["backend#sync"],
              "outputs": ["apps/backend/build/**", "apps/backend/dist/**"]
            },
            "frontend#build": {
              // If frontend needs backend artifacts, add dependency
              // "dependsOn": ["backend#build", "^build"],
              "dependsOn": ["^build"],
              "outputs": ["apps/frontend/.next/**", "apps/frontend/dist/**", "apps/frontend/build/**"]
            },
            "build": {
              // General build depends on workspace builds
              "dependsOn": ["^build"],
              "outputs": [] // Root build doesn't output anything itself usually
            },
            "lint": {
              // Add specific outputs if linters generate reports
               "outputs": ["lint-report.txt"]
            },
            "test": {
               "dependsOn": ["build"],
               "outputs": ["coverage/**"]
            },
            "dev": {
              "cache": false,
              "persistent": true
            },
            "clean": {
              "cache": false
            }
          }
        }
        ```
    *   *Important:* Adjust `outputs` arrays in `turbo.json` precisely to match the actual build artifact locations for *each* project (`frontend` and `backend`) to ensure caching works correctly.

6.  **Test the Setup:**
    *   From the root (`my-monorepo/`), run tasks using Turborepo:
        *   `turbo run sync` (Will run `uv sync` in `apps/backend`)
        *   `turbo run lint` (Will run lint scripts in both `frontend` and `backend`)
        *   `turbo run build` (Will build both projects, respecting dependencies)
        *   `turbo run test`
        *   `turbo run dev` (Will start dev servers for both, likely concurrently)
        *   `turbo run clean` (Will run clean scripts in all apps)
    *   Verify that caching works by running a task (like `build`) twice. The second run should be much faster and indicate `FULL TURBO`.

7.  **Configure CI/CD:**
    *   Update your CI/CD pipeline to use Turborepo commands (`turbo run build`, `turbo run test`, etc.) executed from the monorepo root.
    *   Ensure your CI environment caches the appropriate directories (root `node_modules`, project-specific `node_modules`, `dist`/`build` folders specified in `turbo.json`, potentially the `uv` cache).

This provides a solid foundation. You can further customize shared packages (`packages/`), environment variable handling, and specific task configurations as needed. 