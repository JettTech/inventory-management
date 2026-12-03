# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Factory Inventory Management System Demo with GitHub integration - Full-stack application with Vue 3 frontend, Python FastAPI backend, and in-memory mock data (no database).

> ⚠️ **This repository and any fork you create are PUBLIC.** Do not commit credentials, internal hostnames, or private registry URLs. `client/.npmrc` pins the public npm registry and `client/package-lock.json` is gitignored to prevent locally-configured registries from leaking into commits — leave both in place.

## Critical Tool Usage Rules

### Subagents
Use the Task tool with these specialized subagents for appropriate tasks:

- **vue-expert**: Use for Vue 3 frontend features, UI components, styling, and client-side functionality
  - Examples: Creating components, fixing reactivity issues, performance optimization, complex state management
  - **MANDATORY RULE: ANY time you need to create or significantly modify a .vue file, you MUST delegate to vue-expert**
- **code-reviewer**: Use after writing significant code to review quality and best practices
- **Explore**: Use for understanding codebase structure, searching for patterns, or answering questions about how components work
- **general-purpose**: Use for complex multi-step tasks or when other agents don't fit

### Skills
- **backend-api-test** skill: Use when writing or modifying tests in `tests/backend` directory with pytest and FastAPI TestClient

### MCP Tools
- **ALWAYS use GitHub MCP tools** (`mcp__github__*`) for ALL GitHub operations
  - Exception: Local branches only - use `git checkout -b` instead of `mcp__github__create_branch`
- **ALWAYS use Playwright MCP tools** (`mcp__playwright__*`) for browser testing
  - Test against: `http://localhost:3000` (frontend), `http://localhost:8001` (API)

## Stack
- **Frontend**: Vue 3 + Composition API + Vite (port 3000)
- **Backend**: Python FastAPI (port 8001)
- **Data**: JSON files in `server/data/` loaded via `server/mock_data.py`

## Quick Start

```bash
# Backend
cd server
uv run python main.py

# Frontend
cd client
npm install && npm run dev

# Or both at once (macOS/Linux)
./scripts/start.sh   # ./scripts/stop.sh to stop
```

## Commands

```bash
# Backend tests: run from server/ (tests/ has no pyproject, so `cd tests && uv run pytest` fails)
cd server
uv run pytest -c ../tests/pytest.ini ../tests/backend
uv run pytest -c ../tests/pytest.ini ../tests/backend/test_inventory.py::TestInventoryEndpoints::test_get_all_inventory

# Frontend production build (output: client/dist/)
cd client && npm run build
```

No linter, type checker, or frontend test runner is configured. `tests/backend/conftest.py` adds `server/` to `sys.path` and imports `app` from `main`.

## Key Patterns

**Filter System**: 4 filters (Time Period, Warehouse, Category, Order Status) apply to all data via query params
**Data Flow**: Vue filters → `client/src/api.js` → FastAPI → In-memory filtering → Pydantic validation → Computed properties
**Reactivity**: Raw data in refs (`allOrders`, `inventoryItems`), derived data in computed properties
**Filter state**: `client/src/composables/useFilters.js` holds module-level refs, so all views share one filter state. `'all'` means "no filter" on both client and server
**Server filtering** (`server/main.py`): `apply_filters` matches warehouse exactly (case-sensitive) but category/status case-insensitively. `filter_by_month` takes `YYYY-MM` or a quarter key like `Q1-2025` (see `QUARTER_MAP`, 2025 only) and does a substring match on `order_date`
**Derived fields**: `/api/backlog` computes `has_purchase_order` at request time by joining `backlog_items` against `purchase_orders.json`
**i18n & currency**: `useI18n.js` supports `en`/`ja` (persisted in `localStorage` as `app-locale`, falls back to English for missing keys). Locale drives currency: `ja` displays JPY, converted client-side in `client/src/utils/currency.js` at a fixed 150 rate. The API always returns USD
**Routing**: Routes are registered in `client/src/main.js`
**Mock data**: `server/generate_data.py` regenerates only `data/orders.json` (run it from `server/`). Data is loaded once at import and the server has no auto-reload, so restart it after editing JSON

More detailed conventions are in `client/CLAUDE.md` and `server/CLAUDE.md`.

## Code Style
- Always document non-obvious logic changes with comments

## API Endpoints
- `GET /api/inventory` - Filters: warehouse, category (also `/api/inventory/{id}`)
- `GET /api/orders` - Filters: warehouse, category, status, month (also `/api/orders/{id}`)
- `GET /api/dashboard/summary` - All filters
- `GET /api/demand`, `/api/backlog` - No filters
- `GET /api/spending/*` - Summary, monthly, categories, transactions
- `GET /api/reports/quarterly`, `/api/reports/monthly-trends` - No filters

## Common Issues
1. Use unique keys in v-for (not `index`) - use `sku`, `month`, etc.
2. Validate dates before `.getMonth()` calls
3. Update Pydantic models when changing JSON data structure
4. Inventory filters don't support month (no time dimension)
5. Revenue goals: $800K/month single, $9.6M YTD all months

## File Locations
- Views: `client/src/views/*.vue`
- API Client: `client/src/api.js`
- Backend: `server/main.py`, `server/mock_data.py`
- Data: `server/data/*.json`
- Styles: `client/src/App.vue`

## Design System
- Colors: Slate/gray (#0f172a, #64748b, #e2e8f0)
- Status: green/blue/yellow/red
- Charts: Custom SVG, CSS Grid for layouts
- No emojis in UI
