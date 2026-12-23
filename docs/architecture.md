# How Caseleaf works

```mermaid
flowchart TD
    UI[Browser workspace] --> API[FastAPI]
    API --> Extract[Text extraction and OCR]
    Extract --> Review[Review text and case ID]
    Review --> Store[(Versioned records)]
    Store --> Evidence[Current case evidence]
    API --> Plan[Question planner]
    Plan -. uncertain clauses .-> Local[Optional local model]
    Local --> Guard[Validate proposal and field scope]
    Plan --> Guard
    Guard --> Answer[Verify claims against evidence]
    Evidence --> Answer
    Answer --> Display[Answer, citations and copy text]
    Display --> UI
    Evidence --> Agent[Case Agent recommendation]
    Agent --> Human[Human review and simulated decision]
```

## From upload to citation

The reviewer checks extracted text against the original document before saving. A reviewed upload can retain both extracted and reviewed versions. A citation identifies a document, version, page and line. The assistant displays generic document labels to reduce exposure through filenames.

When documents disagree, the reviewer needs to resolve the competing values. A complete checklist alone does not authorize a handoff. A requested consultation is evidence of a service request. It does not establish a scheduled appointment.

## Code map

| Files | Responsibility |
| --- | --- |
| `app.py`, `serve.py`, `static/product/` | API, local launch and case workspace |
| `document_processing.py`, `database.py`, `models.py`, `migrations/` | Extraction, persistence and schema changes |
| `case_evidence.py`, `agent_tools.py` | Case context, available facts and conflicts |
| `assistant_planning.py`, `query_plan.py`, `request_scope.py` | Request interpretation and planned operations |
| `assistant_policy.py`, `conversational.py`, `assistant_presentation.py` | Field restrictions, execution and presentation |
| `workflows.py` | Workflow state and decisions |
