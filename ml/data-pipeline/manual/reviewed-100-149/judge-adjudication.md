# Judge adjudication summary

The complete Lite screen produced 50/50 structured verdicts: 43 accepted and 7 rejected. All seven rejections came from
Gemini 3.1 Flash-Lite. A controlled cross-judge sent exactly those seven candidates to Gemini 3.5 Flash-Lite, which accepted
7/7. One earlier malformed warning path remains in the append-only failure history; its sample was retried and received a valid
verdict.

The initially disputed IDs were `sample_101`, `sample_111`, `sample_116`, `sample_117`, `sample_119`, `sample_120`, and
`sample_122`. Strong adjudication was attempted through Gemini 3.8, 3.7, 3.6 and 3.5 Flash. Despite 20 HTTP 503 responses,
Gemini 3.7 accepted `sample_101` and Gemini 3.8 accepted `sample_122`. The configured final text fallback then evaluated the
remaining five candidates as strict JSON; Gemma 4 26B accepted all five. Gemma 31B had one timeout, and one repeated non-JSON
26B response for `sample_122` remains in failure history; neither was treated as a verdict.

Current safe interpretation:

- 43 candidates passed their Lite screen without a contrary verdict.
- All 7 Lite disagreements have now been adjudicated and accepted: 2 by strong Flash and 5 by strict-JSON Gemma fallback.
- Final adjudication is 50 accepted, 0 rejected, 0 unresolved.
- No candidate is train-clean yet because deduplication and sampled human review have not run.

Evidence is immutable in `judge-v1/`, `judge-cross-v1/`, `judge-strong-v1/`, and `judge-fallback-v1/`. The machine-readable
roll-up is `adjudication.json`.
