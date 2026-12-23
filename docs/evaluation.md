# Evaluation notes

These are recorded results from a local Windows build with synthetic cases. The tests intentionally target known behavior. They do not measure clinical performance or guarantee general accuracy.

| Check | Recorded outcome | Scope |
| --- | --- | --- |
| Privacy repair | 21 disclosures before, 0 after on 31 probes | Specific unrequested synthetic identifiers |
| Assistant API | 30/30 | Single questions, mixed requests, corrections and unsupported claims |
| Edge | 5/5 | Answer text, selected fields and copied text |
| Responsive assistant | 4 widths | 320, 390, 1024 and 1440 CSS pixels in desktop Edge |
| Archived Smart replay | 98/100 original and 97/100 Holdout B | Validated rubric with safe source labels |

The validated replay score was **195/200**. Two refusals used wording outside the scorer’s accepted phrases. Three questions about form presence were scored against completeness. The reported scores retain all five misses. The original filename-dependent scorer and the validated rubric are different measures. These sets were used during iteration, so they are regression checks.

The broader historical 110-test run recorded three failures, one error and one skip. The differences involved older expectations for summary identifiers, related plan information and an email field. The focused tests packaged here cover a smaller scope. Full historical suites and traces remain in the development workspace.

## Repeat the focused checks

Run `python tests/check.py` from the repository root in the project’s Python 3.11 environment. The script creates a temporary SQLite database, checks the application and frontend assets, then exercises 31 privacy probes in retrieval mode and 30 Smart API prompts with the model disabled. The browser and 200-turn model replays are separate historical checks.

The assistant can misinterpret unfamiliar language. Questions can require clarification, and conservative filtering can withhold useful information. The demo has no claim of compliance, real-world deployment or authorization to process patient data.
