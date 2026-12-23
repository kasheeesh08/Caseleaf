<div align="center">

# Caseleaf

**Review a referral, trace each answer to its source, and catch conflicting paperwork before handoff.**

[**Try the interactive demo →**](https://caseleaf-kasheeesh08-demo.vercel.app/) · [Screenshots](#walkthrough) · [Architecture](docs/architecture.md) · [Test results](#verification) · [Local setup](#run-the-full-app)

</div>

A referral requests an **initial consultation**. Does that mean someone booked an appointment? Caseleaf can show the requested service and the document line behind it. When the packet contains no appointment date, it says so.

![Caseleaf referral workspace showing two saved documents and a missing intake form](docs/images/documents.png)

> **Try it in a minute.** In the [browser demo](https://caseleaf-kasheeesh08-demo.vercel.app/), open the clinic citation, add the sample intake form, then switch to the case with two insurance plans. The demo uses fixed synthetic examples. The [full application](#run-the-full-app) adds document uploads, OCR, free-text questions, persistent history and optional local model inference.

## Walkthrough

### 1 · Check the extracted facts

A reviewer can check the destination, requested service and coverage details against the saved packet. The checklist distinguishes a missing form from a form that is present but needs review.

![Structured case fields with links to the saved evidence](docs/images/fields.png)

### 2 · Challenge an assumption

A user asks whether the referral went to Sunrise Hospital. The saved referral says **Cedar Clinic**. Caseleaf corrects the premise and offers the source instead of agreeing.

![A verified answer correcting the proposed hospital and linking to the referral](docs/images/verified.png)

### 3 · Separate known facts from unanswered questions

The coverage plan and receiving clinic appear in the documents. The appointment date does not. The assistant answers the supported parts of the question together and identifies the gap.

![A partial answer giving Harbor Plus and Cedar Clinic while declining to invent an appointment date](docs/images/partial.png)

### 4 · Inspect the evidence

These examples use a separate synthetic test case. Open a citation to see the document version, page and highlighted line. If two sources disagree, inspect both before deciding which record needs correction.

| Trace a referral destination | Investigate conflicting identifiers |
| --- | --- |
| [![Referral source preview with a highlighted destination](docs/images/evidence.png)](docs/images/evidence.png) | [![Conflicting synthetic identifiers and highlighted coverage evidence](docs/images/disagreement.png)](docs/images/disagreement.png) |

### 5 · Review the packet on a narrow screen

| Document checklist | Assistant response | Activity history |
| :---: | :---: | :---: |
| ![Mobile document library and checklist](docs/images/phone-packet.png) | ![Mobile assistant refusing to invent a date](docs/images/assistant.png) | ![Mobile history of document additions](docs/images/timeline.png) |

## How it works

```mermaid
flowchart TD
    A[PDF, scan or text file] --> B[Extract text and review case ID]
    B --> C[Save a versioned document]
    C --> D[Build case evidence and checklist]
    Q[Question] --> P[Plan requested fields and actions]
    P -. Unresolved request .-> M[Optional local Qwen]
    M --> G[Validate scope and privacy]
    P --> G
    G --> V[Check claims against current evidence]
    D --> V
    V --> R[Cited answer, conflict or explicit limitation]
    D --> H[Case Agent recommendation]
    H --> I[Human review and simulated decision]
```

| Layer | Implementation |
| --- | --- |
| Workspace | FastAPI, HTML, CSS and JavaScript |
| Document processing | PyMuPDF, optional Tesseract OCR and human review |
| Evidence retrieval | Field-aware matching, lexical retrieval and optional semantic search |
| Assistant | Deterministic planning, optional Ollama inference and response validation |
| Storage | SQLite for the demo, optional PostgreSQL, SQLAlchemy and Alembic |

[Explore the architecture and module map](docs/architecture.md)

## Verification

| Check | Recorded result |
| --- | ---: |
| Clean installation with Python 3.11 | Passed |
| Synthetic identifier privacy probes | 31/31 |
| Focused assistant API checks | 30/30 |
| Edge answer and clipboard checks | 5/5 |
| Assistant layout checks | 320, 390, 1024 and 1440 px |
| Archived Smart regression suites | 98/100 + 97/100 |

**195/200** is the validated score on two previously used synthetic regression sets. It does not estimate accuracy on new patient records. The scorer flagged two refusal wordings and three form-presence answers. The broader historical unit run also recorded three failures, one error and one skip. [Read the evaluation notes and limitations](docs/evaluation.md).

## Run the full app

Use Python 3.11 and PowerShell on Windows. Start from a fresh folder.

```powershell
git clone https://github.com/kasheeesh08/Caseleaf.git
Set-Location Caseleaf
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tests\check.py
.\.venv\Scripts\python.exe serve.py --demo .\demo.sqlite --host 127.0.0.1 --port 8001
```

Open [localhost:8001](http://127.0.0.1:8001/) and select **Cases → Kashish**. The demo seeds ten synthetic cases on first launch and reuses the database on subsequent runs. Stop the server with Ctrl+C.

<details>
<summary><strong>Optional OCR, model and sample downloads</strong></summary>

- Select **Retrieval only** to use saved evidence without model inference.
- To try Smart mode with local inference, install and start Ollama with Qwen 2.5 7B. Set `$env:CASELEAF_MODEL = "qwen2.5:7b"` before starting the server.
- For scanned documents, install Tesseract with English language data. Start with the text sample if OCR is unavailable.
- In the Kashish case, add the [intake text](samples/Kashish-intake.txt) as **Intake**, then add the [conflicting intake](samples/Kashish-conflict.txt) under the same category. Compare the contact preferences. The [PDF](samples/Kashish-intake.pdf) and [scan](samples/Kashish-intake-scan.png) are alternative input formats.

</details>

## Scope

Use synthetic documents only. Caseleaf demonstrates administrative review and simulated decisions. It does not diagnose, prescribe, send referrals or authorize case closure. Keep the Python service local. The public demo has no upload endpoint, model connection or patient database.
