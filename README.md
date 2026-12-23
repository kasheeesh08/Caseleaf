# Caseleaf

**A local workspace for reviewing synthetic referral packets.** Caseleaf helps a reviewer see which forms are missing, compare conflicting values and trace an answer back to the saved document that supports it.

![A synthetic case with referral and coverage forms present and the intake form missing](docs/images/documents.png)

## Try the workflow

1. Open **Cases → Kashish → Documents**. The sample packet contains a referral and a coverage form. The intake form is missing.
2. In **Assistant**, ask “Which clinic received the referral?” Open the citation and compare the answer with the saved line.
3. Ask “What documents are missing and when is the appointment?” Expect an intake reminder and a statement that the appointment date cannot be verified.
4. Run **Case Agent** and inspect its recommendation. Decisions are simulated. No referral is sent.
5. Review the document versions and activity history before making a change.

[Mobile assistant preview](docs/images/assistant.png) · [Architecture](docs/architecture.md) · [Evaluation and limitations](docs/evaluation.md)

## Run locally on Windows

Use Python 3.11. From the repository root, open PowerShell and run the following commands.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tests\check.py
.\.venv\Scripts\python.exe serve.py --demo .\demo.sqlite --host 127.0.0.1 --port 8001
```

Open [Caseleaf](http://127.0.0.1:8001/). The first demo launch creates a separate SQLite database. Later launches reuse it. Stop the server with Ctrl+C.

For the simplest demo, select **Retrieval only**. For local model assistance, start Ollama with the previously installed model and set `$env:CASELEAF_MODEL = "qwen2.5:7b"` before launching. Scans require Tesseract with English language data. Text documents work without OCR.

## What is included

| Component | Role |
| --- | --- |
| FastAPI and plain JavaScript | Serve the case workspace, uploads, review screens and assistant |
| PyMuPDF and optional Tesseract | Extract text from documents and scans for human review |
| SQLAlchemy and Alembic | Store cases, document versions, events and workflow runs |
| Evidence and planning modules | Select requested facts, validate sources and identify contradictions |
| Optional local Ollama model | Interpret uncertain questions within the application’s supported operations |

This portfolio edition keeps the application’s original module paths. It includes focused synthetic tests and excludes development archives, past evaluation runs and local databases. The evaluation history can therefore start empty.

**Use synthetic data only.** Keep the app on localhost. It is an administrative demonstration, with no clinical decision-making or production privacy assurance. Do not upload real patient records.
