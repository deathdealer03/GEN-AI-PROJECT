# AI Learning Studio

AI Learning Studio converts PDF, TXT, and Markdown study materials into searchable learning courses with lessons, a source-grounded tutor, quizzes, topic mastery, and next-step recommendations.

## Architecture

- Next.js + TypeScript frontend
- FastAPI backend with Supabase Auth JWT validation
- PostgreSQL with pgvector cosine search
- Gemini for embeddings and generation
- FastAPI `BackgroundTasks` for document processing

Document ingestion keeps the existing processing pipeline: upload and persist the document, extract text, chunk it, generate Gemini embeddings, store chunks in PostgreSQL/pgvector, and update document status. The background task opens and closes its own SQLAlchemy session. Documents use `queued`, `processing`, `completed`, and `failed` statuses; failed documents can be retried from the library.

`BackgroundTasks` runs in the FastAPI process and is suitable for this solo capstone. It is not a durable job queue: a process shutdown during indexing can interrupt an in-flight task, and a restart does not resume it automatically. Exceptions during normal processing are recorded as failed and can be retried from the library.

## Run locally on Windows

### Prerequisites

- Python 3.12
- Node.js and npm
- PostgreSQL with the pgvector extension installed
- Supabase project credentials for real authentication
- Gemini API key for embeddings and AI generation

The application runs directly as local Python and Node.js processes.

### Configure environment

Copy `backend/.env.example` to `backend/.env` and `frontend/.env.local.example` to `frontend/.env.local`. Fill in the local PostgreSQL URL and the Supabase/Gemini values directly in those local files. Do not commit them. Keep Supabase service-role keys out of the frontend; the frontend uses the public anon key.

Set these backend values for real integration:

- `DATABASE_URL`: `postgresql+psycopg://<user>:<password>@localhost:5432/<database>`
- `DEBUG=false`
- `ALLOW_MOCK_AUTH=false`
- `ALLOW_MOCK_AI=false`
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `GEMINI_API_KEY`

The backend validates Supabase JWTs using `SUPABASE_URL` and its JWKS endpoint. `SUPABASE_JWT_SECRET` is optional for legacy HS256 tokens. The issuer defaults to `<SUPABASE_URL>/auth/v1`; the audience defaults to `authenticated`.

The frontend needs `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, and `NEXT_PUBLIC_API_URL=http://localhost:8000`. The backend CORS default permits `http://localhost:3000`.

### Install dependencies and migrate

From the repository root in PowerShell:

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
python -m alembic -c backend\alembic.ini upgrade head
```

The migrations enable pgvector and create the application schema, vector column/index, and lesson ordering fields. The PostgreSQL account must be able to create the `vector` extension in the target database.

### Start the backend

From the repository root, with the backend virtual environment activated:

```powershell
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs: <http://localhost:8000/docs>

### Start the frontend

In another PowerShell terminal:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Frontend: <http://localhost:3000>

## Authentication and AI

Registration, login, and logout use Supabase Auth. Mock auth and mock AI are disabled by default. For isolated tests only, mock auth requires `DEBUG=true`, `ALLOW_MOCK_AUTH=true`, and the frontend development flag; mock generation requires `DEBUG=true` and `ALLOW_MOCK_AI=true`. Mock AI does not provide fake vector embeddings.

Uploads are limited to 25 MB by default (`MAX_UPLOAD_SIZE_MB`). Supported document types are PDF, TXT, and Markdown. Upload processing status includes queued, processing, completed, or failed; failed items can be retried from the library.

## Tests and checks

From the repository root:

```powershell
python -m pytest -q
```

The regular backend suite uses isolated SQLite fixtures and mocks external AI/vector operations. It does not verify a real PostgreSQL/pgvector/Gemini ingestion or search run. A 22-question RAG evaluation case file is in `backend/tests/rag_evaluation.json`; expected pages and grounded answers need a selected document fixture for meaningful scoring.

Frontend checks:

```powershell
Set-Location frontend
npx tsc --noEmit
npm run lint
npm run build
```

## MVP scope

The system supports document ingestion/search, generated outlines and lessons, page-cited tutor responses, five-question minimum quizzes, EMA mastery, and recommendations. Video ingestion, graph databases, custom training, proctoring, and multi-tenant enterprise features are deferred per the solo-project specification.

Deployment and hosting are intentionally deferred. The current project is designed to run locally as separate Python and Node.js processes.
