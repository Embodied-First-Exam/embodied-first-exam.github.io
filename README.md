# embodied-first-exam.github.io

The Embodied First Exam (EFE) is an agentic robotics benchmark that tests coding agents on 1,156 robot tasks in 35 suites with 47 robots, where the agent chooses to control the robot directly, write code to control it, or train a policy to control it.

The website of the **Embodied First Exam**: the first exam for code agents in the physical world. It shows the exam's
questions, its leaderboard, the benchmark suites it is made of, how a question is marked, and how to contribute.

Published at <https://www.embodied-first-exam.ai/> by GitHub Pages, straight from `main` (the `CNAME` file holds the
custom domain; <https://embodied-first-exam.ai/> and <https://embodied-first-exam.github.io/> redirect there). There is
no build step: the pages are static HTML, one stylesheet and one script, and everything they show comes from two data
files. The pictures and videos are not in this repository (GitHub Pages serves at most 1 GB per site): they are in the
public HF dataset [MLL-Lab/embodied-exam-data](https://huggingface.co/datasets/MLL-Lab/embodied-exam-data) under
`site/<suite>/`, and the data names each by its address there with its content hash (`scripts/media.py`).

Where the data lives, one role per place:

- [MLL-Lab/embodied-exam-data](https://huggingface.co/datasets/MLL-Lab/embodied-exam-data): site media only
  (`site/` that the pages load, `masters/`, `web/` and `blog/` that the blog posts link, `leaderboard/` downloads);
- [MLL-Lab/embodied-exam-runs](https://huggingface.co/datasets/MLL-Lab/embodied-exam-runs): every agent run the run
  viewer shows (`/run/`, the tasks' "Watch an agent" links, the blog's case links), read by `assets/app.js`
  (`RUNS_REMOTE`); nothing reads runs from anywhere else;
- `MLL-Lab/efe-raw-trials`: the encrypted archive of the raw trials the runs are built from (not read by the site).

```
index.html, leaderboard/, suites/, suite/, tasks/, how/, contribute/   the pages
assets/exam.css, assets/app.js                                        the look and the drawing of every page
data/exam.json, data/tasks.json                                       suites, results, the label map; every question
scripts/                                                              export.py, media.py, upload_media.py, stamp.py, check.py, intro_video/
CNAME                                                                 the custom domain, www.embodied-first-exam.ai
```

## Working on it

```bash
make serve                 # preview at http://127.0.0.1:8870/ (PORT=... to change)
make data SRC=<checkout>   # refresh data/ from the exam's source (its public mode); new or replaced media are made
                           #   into web copies in a local stage (MEDIA_DIR, default ~/.cache/efe-export/media)
make media                 # upload what make data listed as not on HF yet (needs an HF token with write access)
make release               # stamp the CSS and JS links, prerender the pages, then check every link, picture and video
git push                   # GitHub Pages publishes main within a minute or two
```

`make prerender` (part of `make release`) opens every page in headless Chrome and writes what `assets/app.js` draws
into the HTML, between `<!--pre:ID-->` and `<!--/pre:ID-->`, so readers that do not run JavaScript see the same text.
It also writes one page per suite, `suite/<id>/index.html`, from the template `suite/index.html` (edit the template,
not the copies). It needs Playwright for Python (`pip install playwright`, or `PRPY="uv run --with playwright python"`)
and Google Chrome. Run it after every `make data`, or the pages show the old numbers until the scripts have loaded.

`make check` also fails if any page or data file points at the internals of other sites (run logs, review pages,
private repositories): this site links only to its own pages and to public upstream projects.

## Runs from other harnesses

A run evaluated outside the exam's source (another team's harness, say) is added from its per-task table, one CSV per
mode, and a small JSON file that names it (model, harness, effort, kind, mode):

```bash
make runs TABLE=<table.csv> RUN=<run.json>    # check it against the core set, register it in scripts/external_runs/, merge
make runs                                     # merge every registered run again (`make data` does this too)
```

`scripts/import_external_run.py` describes both files. The run gets its results in `data/tasks.json` and its scores in
the views of the modes it has; it shows in Overall only if it has every core mode, and the All task set keeps showing
the exam's own runs. A run still going on (`"partial": true`) is scored on its finished tests and listed under Updating,
not ranked; `"default": true` makes it its model's default run. A table with per-task usage (tokens, estimated cost, seconds) also gives `usage` in tasks.json and
`views[<mode>].usage` in exam.json; a run already on the site can get the same from a usage-only table
(`"usage_only": true`), whose solved column must agree with its results.
`make release` merges the registered runs again first, and `scripts/check.py` fails if data/ is not what
scripts/external_runs/ gives, so a step that rewrites data/ some other way cannot drop them unnoticed.

The leaderboard has three views. All: each model's default run and, for each harness none of them uses, its best run
with results on every test of the setting. By model: the runs of one model at one reasoning effort, side by side with
their success, tokens, estimated cost and time per trial (cost on the tests every row has a cost for). By harness: the
same for every run of one harness, one row per model and effort. The lists offer every published model and harness; one
with no run in the setting shown moves the board to the first setting that has one. The home page shows All. No page or script needs a change for a new run.

## Intro video

The intro video (`site/blog/efe-intro.mp4` on HF, on the home page, the report and its card in `data/blogs.json`) has
no editable source project; its leaderboard slide (13.6 to 16.1 s) is re-rendered from HTML and spliced into the mp4.
To update its numbers, edit `ROWS` in `scripts/intro_video/lb9.py` (the leaderboard's Standard view) and run
`sh scripts/intro_video/run.sh <workdir>`: only the slide's group of pictures is re-encoded, and the script checks that
every other frame and the audio are bit-identical. Upload the result and set its `?v=` on those three pages.

## Task Atlas data

`data/atlas.json` (each question's summary, categories, keywords, objects, atomic steps, place on the task sphere and
related questions) and `data/search.json` (the index that `assets/search_core.js` searches) come from the EFE Task
Atlas package and cover exactly the questions in `data/tasks.json`. Rebuild both after every `make data`:

```bash
python3 scripts/export_atlas.py --atlas <Atlas package> --src ../tmp/2026-10-06_exam_site [--easy-set <easy_set.toml>]
```

- `--src` is the same source checkout as `make data`; its task inventory says which Atlas record each question is.
  Without it the record is found from the suite and the id.
- A question the Atlas has no record for is placed at the centre of its family (else its suite) on the sphere,
  marked `"est": 1`; rebuild the Atlas package to give it a summary and labels.
- `--easy-set` takes a newer easy-set list than the package's.
- The script writes only English, leaves out model results and task directory names, and refuses to write a file
  that contains Chinese text or anything `make check` forbids.

```js
import { makeSearch } from "/assets/search_core.js";
const S = makeSearch(await (await fetch("/data/search.json")).json());
const r = S.search("fold cloth");      // r.hits: indices into S.keys, best first; r.score[i] in 0..1
```
