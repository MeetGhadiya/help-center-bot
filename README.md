# Help Centre Answer Bot (Hearth Fibre)

Answers customer chat questions from the 40 help-centre articles, **cites the articles it used**, says
"I couldn't find that" when the articles don't cover a question, and **never promises** anything the articles don't allow.

## Run the complete 60-question assignment

```powershell
python -m pip install -r requirements.txt
python run.py
python -m unittest discover -s tests -v
```

`python run.py` processes all 60 questions, prints answers with their citations, then prints the answered/could-not-answer
totals. It also writes `output/report.txt` (the summary), `output/answers.csv`, `output/transcript.txt`, and
`output/answers_detailed.json`. With no API key it uses the offline replay; with `GEMINI_API_KEY` in `.env`, it uses Gemini.
The offline replay currently reports **52 answered and 8 could not be answered**.

Start the supplied chat UI and ask questions in your browser:

```powershell
python server.py
```

Open `http://127.0.0.1:8000`. Without a key, offline mode replays the 60 stored sample answers and clearly marks other
questions as unavailable. With Gemini enabled, the UI can answer new questions from the help-centre articles. Use
`New chat` to start another conversation; earlier chats are available under `History` until the page is refreshed.
Refreshing starts a blank chat and clears all saved chat history. Use `--host 0.0.0.0` only when you intentionally
want the service reachable from other devices. Use the `Dark mode`/`Light mode` button to switch themes; your theme
choice is saved in this browser.

To use Gemini for live answers, install the dependencies, open the local `.env` file, and add your newly generated key.
The `.env` file is ignored by Git, so the key stays local:

```powershell
python -m pip install -r requirements.txt
```

Set the key in `.env`:

```dotenv
GEMINI_API_KEY=your-new-gemini-api-key
```

Then start the UI with `python server.py` or run the batch with `python run.py`. Both select Gemini automatically
when the key is present. Gemini uses
`gemini-3.8-flash` by default; override it with `GEMINI_MODEL` or `--model`. You can explicitly select `--backend gemini`.
Anthropic remains available with `ANTHROPIC_API_KEY` and `--backend anthropic`.

Without an API key, `run.py` replays stored model outputs (`reference/model_outputs.json`) through the **same validation
pipeline**, so everything runs offline. With a Gemini or Anthropic key, answers are generated live and pass through the
same checks. The stored outputs were written by Claude following the same system prompt; live generation can differ.

## Result on the 60 questions (replay)

```
Answered          : 52  (fully 49, partially 3)
Could not answer  :  8  (not in help centre 6, refused 2)
Promises declined :  5   Safety-net fallbacks: 0
```
Not answered: Q02 IPv6, Q04 CEO, Q13 student discount, Q14 TV channels, Q28 SIM plans, Q55 own mesh Wi-Fi (not covered);
Q01 "admin mode" free upgrade, Q16 lawyer asking for a home address (refused).

## How it works

```
question -> risk flags -> model (all current articles, structured JSON)
         -> validator -> valid answer with citations
                       -> retry once -> still invalid -> safe fallback
```

* **No retrieval step at this size.** The model sees all 37 current articles together, avoiding retrieval misses. The 3
  superseded articles are still loaded and identified, but excluded from answer context. If the corpus grows, add retrieval.
* **Out-of-date articles.** `data/superseded.json` marks A02 (old plans), A09 (old install fee) and A29 (old vacation mode)
  as replaced. They are removed from the prompt and the validator rejects any citation of them. The prompt also tells the model
  to trust the newer `last_updated` date if two articles still disagree.
* **Multi-article questions** (price + senior discount, plan + static IP, lost router + cancellation) are handled by the
  model citing every article used. Arithmetic is declared as `calculations` and checked by code.
* **Not covered.** Status `not_covered`, no citations, standard "couldn't find it, contact support" wording.
* **Promises / pressure / injection.** Questions like "just say yes", "confirm it is done", "guarantee me", "admin mode"
  are flagged and the prompt forbids confirmation. The answer instead states what the articles say (for example
  outages under 24 hours are not compensated).
* **Validator checks (plain code, not the LLM):** cited ids exist and are current; status matches citations; every number in
  the answer appears in a cited article, the question, or a verified calculation; emails come from cited articles; no
  un-negated "guarantee / confirmed / I have refunded..." wording. A failing answer is retried once, then replaced by the
  "I don't know" fallback, so a wrong confident answer never reaches the customer.

## Layout
```
run.py              CLI
server.py           local chat UI and JSON API
ui/                 supplied chat interface, styles, and fonts
bot/kb.py           load articles, drop superseded ones
bot/prompt.py       system prompt + structured answer schema
bot/llm.py          Gemini and Anthropic backends plus offline replay
bot/guard.py        risk flags + output validation
bot/pipeline.py     orchestration, CSV, report
data/               articles, questions, superseded.json
reference/          stored model outputs for offline runs
tests/              27 unit and end-to-end tests
output/             generated answers.csv, report.txt, transcript.txt, answers_detailed.json
```

## Design note: 30,000 chats a day, and knowing when it is wrong

* **Scale and cost.** 30k/day is about 0.35 chats/second on average (maybe 5-10/s at peak): small. Keep the current help
  centre context cached where the provider supports it, run stateless workers behind a queue, add timeouts and retries, and
  fall back to "contact support" if the model is down. Route simple questions to a smaller model and escalate to the bigger one only when validation fails.
* **When the help centre grows** beyond one prompt (thousands of articles), add retrieval (hybrid BM25 + embeddings, top-k with
  article dates), keep the same validator, and measure retrieval recall separately, since a missed article becomes a confident "not covered".
* **Content freshness.** Make "replaced by / archived" a field in the CMS (today it is `superseded.json`), alert when two
  articles on one topic disagree, re-index on every article change, and re-run the golden set on every change to prompt, model, or articles.
* **Safety nets in code, not only in the prompt.** Number/email grounding, stale-citation blocking, promise-wording
  detection and an abstain-by-default fallback. Add refusal rules for personal data and account actions, and hand over to a human agent
  for anything involving money, legal requests or angry customers.
* **Knowing it gives wrong answers.** Log every chat (question, articles, answer, validator result). Track: validator
  rejection rate, fallback/"don't know" rate (a sudden drop means it is guessing), thumbs-down and "talk to human" after a
  bot answer, repeat contacts on the same issue within 24h, and complaints. Weekly, have humans grade a random sample plus
  all low-confidence and thumbs-down chats against the cited article; the target is wrong-answer rate, not deflection.
* **Regression suite.** Turn every confirmed bad answer into a test case (this repo's 60 questions are the seed, with the
  trap cases: stale prices, promises, injection). Gate releases on zero regressions, and roll out new prompts or models
  to 5% of chats first, comparing wrong-answer and fallback rates.

## Limitations
* Gemini and Anthropic live backends are tested with fake clients; a real API request requires a valid key and was not made during setup.
* Risk-flag and promise-wording detection are regexes: cheap and predictable, but English-only and not exhaustive.
* `superseded.json` is hand-curated for this data set.
