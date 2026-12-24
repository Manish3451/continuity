# Learn this (from Continuity)

Time: about 4 hours in total. 1 h reading code, 1.5 h papers and blogs, 1 h videos, 30 min for
the exercise and the questions. Split it over 2 days if you like.

## Concepts, most important first

1. **AI reads, code decides.** An LLM may read a messy POD, but whether $350 detention is allowed
   is arithmetic: 6 h at the receiver - 2 h free = 4 h x $75 = $300. That lives in plain Python,
   `backend/app/rules.py`, so it gives the same answer every time and you can explain it.
2. **Evidence for every value (grounding).** Every field keeps its page, line and quote. If the
   quote is not in the paper, or does not hold the value, the value is thrown away
   (`backend/app/extraction/verify.py`). This is how you stop a model from inventing a number.
3. **Evals with hand-written answers.** `EVAL.md` lists 10 loads with the answer worked out by
   hand *before* running the code. A load passes only if all four things match. The eval found
   two real bugs (a comma read as a dot; the wrong paper type), and both failed safe: money held.
4. **Cheap first, fall back when needed.** The parser chain tries pypdf (free, exact), then local
   OCR (free), then a paid vision model (`backend/app/extraction/parsers.py`). Most papers never
   reach the paid step.
5. **An agent is a loop with guards.** The call agent thinks, calls a tool, gets a result, and
   talks (`backend/app/calls/session.py`). The guards in `tools.py` refuse a confirmation unless
   the carrier's exact words are in the transcript. Same guards for the free and the LLM brain.
6. **Privacy by placeholders.** Before real papers are used, `backend/scripts/redact.py` swaps
   names for stable placeholders ("Carrier A" everywhere), keeps the numbers, and keeps the real
   names in a map file that never leaves the laptop.

```
 paper ──▶ read (OCR / LLM) ──▶ value + quote ──▶ verify ──▶ rules ──▶ held or ready
            can be wrong          proof            code        code      safe by default
```

## Papers

- *LayoutLM: Pre-training of Text and Layout for Document Image Understanding*, Xu et al., 2020.
  Read the abstract and Figure 1. It shows why a word's position on the page (its box) matters
  as much as the word itself. Our OCR keeps boxes for the same reason.
- *ReAct: Synergizing Reasoning and Acting in Language Models*, Yao et al., 2022. Read the
  abstract and Figure 1. It is the think → act → observe loop that `calls/session.py` follows.

## Blogs

- Anthropic, "Building effective agents". Its main advice: use the simplest thing that works,
  and add an agent only when you need one. Continuity uses a fixed pipeline for papers and an
  agent only for the call.
- Hamel Husain, "Your AI Product Needs Evals". It explains why you look at real failures and
  write tests for them. Compare it with the B2 story in `EVAL.md`.
- Eugene Yan, "Patterns for Building LLM-based Systems & Products". Read the parts on evals and
  guardrails.

## Videos

- Andrej Karpathy, "Intro to Large Language Models" (YouTube, about 1 hour). What an LLM is, and
  why it can sound sure and still be wrong.
- 3Blue1Brown, "But what is a neural network?" (YouTube). The OCR model in this project is a
  small neural network. This shows what that means.

## Insights you would not easily find

- **A key in `.env` is not permission to spend.** Every paid feature here needs a second switch
  (`CALL_BRAIN=llm`, `VLM_ENABLED=1`). A forgotten key can never cost you money by itself.
- **Test the whole path, not one step.** The extraction eval said "LLM 22/22", but it handed the
  LLM the paper type. The full-path eval scored 0/10 at first, because the step *before* the LLM
  was wrong.
- **Fail safe beats fail loud.** When a check fails, the money is held. A wrong "ready to bill"
  costs real money; a wrong "held" costs a human a minute.
- **OCR glues columns.** "Chris Malone  (555) 010-4477" can come out as "Chris Malone(555)
  010-4477". Regexes written for clean text break on that. The redaction tests check for it.
- **Placeholders must be stable.** If "Acme LLC" were "Carrier A" in one paper and "Carrier B" in
  the next, the load-matching and the evals would break on the redacted copies.

## Roadmap steps covered (learning/ROADMAP.md)

5 (FastAPI), 6 (LLM APIs), 10 (evals), 11 (SQLite store), 12 (deploy prep), 13 (security:
secrets, redaction), 14 (agents and tool use), 16 (testing).

## Check yourself

1. The carrier says on the call: "Fine, $325 for detention." The rate con allows $300. What does
   Continuity do, and which file decides it?
2. Why is a value thrown away when its quote is "Detention charge: $350.00" but the value is 300?
3. Why does the redaction script switch off the vision LLM before it reads anything?

Tiny exercise (20 min): in `backend/tests/test_redact.py`, add a test that a line
`Driver: Sam Fox  Cell: 555.010.7788` becomes `Driver: Person A  Cell: (555) 000-0001`.
Run `cd backend && uv run pytest -q tests/test_redact.py`. If it fails, read the regex for
phones in `backend/scripts/redact.py` and find out why.
