# triaginator — desk-rejection helper for program chairs

*Inspired by [hallucinator](https://github.com/gianlucasb/hallucinator), for Round 0: it flags, the chairs decide.* triaginator never
desk-rejects anything by itself. It collects the evidence for each criterion so that the chairs can
decide faster, and it records their decisions.

> triaginator was born from [hallucinator](https://github.com/gianlucasb/hallucinator) by Gianluca Stringhini, a
> tool that detects potentially hallucinated or fabricated references in academic PDFs. It runs
> hallucinator on every submission, and it borrows its spirit, its name and the organisation of its
> terminal UI and configuration. See [Acknowledgments](#acknowledgments).

`triaginator-cli` analyses every PDF in a folder (or the zip downloaded from HotCRP) against the
rules of a conference *profile* (see [Conference profiles](#conference-profiles)), runs **hallucinator-cli** on the
references, and writes an **.xlsx** file (plus `;`-separated CSVs) to share among the chairs.
`triaginator-tui` does the same in an interactive terminal UI organised like `hallucinator-tui`,
where the decisions can be recorded too.

It is meant for program chairs, and for track or area chairs, who screen the submissions together
before reviewing starts. See [Working as a team of chairs](#working-as-a-team-of-chairs).

The output files have the `round0_` prefix (`round0_results/`, `round0_decisions.json`,
`round0_latest.xlsx`).

Everything runs locally, with no LLM and no other external service: the text of the papers never
leaves the machine (as most conferences' review guidelines require). The only exception is hallucinator, which sends
the **reference titles** over the network (OpenAlex, S2, arXiv, CrossRef…). With `--no-hallucinator`
nothing leaves the machine.

![Queue screen: one row per paper, with the outcome counts and the chair's decision](docs/queue.png)

![Paper screen: the outcome of each criterion, with its evidence](docs/paper.png)

*`triaginator-tui` on synthetic papers, with the `example` profile.*

## Install

Like hallucinator, it is installed once per machine, and the commands end up on the `PATH`
(`~/.local/bin`). With [uv](https://docs.astral.sh/uv/):

```bash
uv tool install git+https://github.com/brosds/triaginator   # or: uv tool install <local clone>
uv tool install --reinstall <local clone>                         # after a change
uv tool uninstall triaginator
```

(`pipx install …` works too.) Requires Python ≥ 3.11 and, for the references,
[hallucinator](https://github.com/gianlucasb/hallucinator) (`hallucinator-cli`).

## Usage

```bash
triaginator-cli ~/conf/pdf                       # folder with the PDFs (subfolders included)
triaginator-cli ~/Downloads/conf-paper.zip -o ~/conf/round0   # the zip downloaded from HotCRP
triaginator-cli <pdf-dir> --only 3,10,17         # only some papers
triaginator-cli <pdf-dir> --watch 900            # every 15' process new PDFs and rebuild the xlsx
triaginator-cli <pdf-dir> --retry-inconclusive   # re-run hallucinator where some DBs did not answer
triaginator-cli <pdf-dir> --no-hallucinator      # local checks only (fast, fully offline)
triaginator-cli <pdf-dir> --profile myconf.toml  # another conference profile

triaginator-tui <pdf-dir>                        # terminal UI (press r to start)
triaginator-tui <pdf-dir> --start --chair 2      # start at once; decisions go to "Chair 2 decision"
triaginator-tui <pdf-dir> --chairs 3 --chair 3   # three chairs, you are the third

triaginator-cli --show-config                    # effective configuration and where each value comes from
triaginator-cli --init-config --chair 2          # write the configuration file (here with chair = 2)
triaginator-cli --list-profiles                  # built-in profiles
triaginator-cli --dump-profile > myconf.toml     # copy a profile to customise it
triaginator-cli --version
```

Both commands accept the same options (`--help`).

## Working as a team of chairs

Every chair runs triaginator on their own machine and their own copy of the submissions, so the
papers never leave it. The xlsx has one *Chair N decision* column per chair:

- set `chairs` to how many you are (default 2) and `chair` to your number, once, with
  `triaginator-cli --init-config --chairs 3 --chair 2` (or in the Config screen);
- the decisions you take in the TUI go to your column only;
- share the xlsx files among you (not the PDFs) and fill in *Final decision* together, for example
  in a call or in a shared copy of the sheet;
- use the same profile, so that everyone gets the same outcomes; copy the profile file over a
  private channel, since it should not be public (see [Conference profiles](#conference-profiles)).

## Configuration

Handled as in hallucinator.

**Precedence** (each level overrides the previous one):
1. defaults;
2. the configuration file;
3. `TRIAGINATOR_<SECTION>_<KEY>` environment variables (e.g. `TRIAGINATOR_GENERAL_JOBS=4`);
4. command-line options.

**Configuration file**, the first that applies:
- `--config FILE`;
- `./.triaginator.toml` in the current directory;
- `~/.config/triaginator/config.toml` (`$XDG_CONFIG_HOME`).

**Sections:**

| Section | Settings |
|---|---|
| `[general]` | `profile` (built-in name or TOML file), `jobs`, `chairs` (how many), `chair` (yours) |
| `[hallucinator]` | `enabled`, `executable`, `num_workers`, `timeout`, `disable_dbs`, `retry_inconclusive`, `url_match`, `{dblp,acl,arxiv,openalex}_offline` |
| `[thresholds]` | the thresholds of *Overall quality*: `broken_refs_flag`, `fig_aspect_tol`, `fig_margin_tol`, `fig_page_frac`, `fig_text_min`, `fig_text_max_ratio`, `fig_low_dpi` |
| `[display]` | `show_activity`, `splash` (TUI) |

`--show-config` prints the effective values and where each one comes from (default/file/env/cli).
Unknown keys and invalid values are reported, and the default is used instead.

**In the TUI**, `,` or `c` opens the Config screen:
- one tab per section (`Tab` to switch);
- `Enter` edits a value, `Space` toggles on/off or cycles a choice;
- values set by `[cli]` or `[env]` are marked;
- the screen shows the path of the file;
- `Ctrl+S` saves and goes back;
- `Esc` with unsaved changes asks *y: save / n: discard / Esc: cancel*.

Changes apply to the next run (`r`); the activity panel changes at once. As in hallucinator, saving
rewrites the whole file with **all** the values, including those that came from the command line or
the environment.

Changing the keyword lists or the thresholds invalidates the cache: on the next run the papers are
analysed again (hallucinator is not re-run).

## Terminal UI (`triaginator-tui`)

Same layout and keys as `hallucinator-tui`:

- **Logo bar** with global counters (papers done, FLAG / CHECK / OK, decided) and rotating pro-tips.
- **Queue**: one row per paper with category, pages, OK / CHECK / FLAG counts, references flagged by
  hallucinator, automatic outcome and status. A progress bar with the elapsed time is shown above.
  - `r` starts or stops the analysis.
  - `Space` cycles the paper decision (Pass → Desk reject → Discuss), shown as `[PASS]` /
    `[REJECT]` / `[DISCUSS]` before the title.
  - `s` / `S` sort, `f` filter (problems, FLAG, undecided, decided), `/` search.
- **Paper** (`Enter`): the criteria with automatic outcome, manual outcome and evidence, followed by
  the references flagged by hallucinator. The *Evidence* box shows the full evidence of the selected row.
  - `Space` sets the manual outcome of a criterion (OK / Violation / Doubtful) or validates a
    reference (Real / Hallucinated / Parsing error / Doubtful).
  - `D` sets the paper decision.
- **Detail** (`Enter`): every evidence item of a criterion, or the citation, validation and
  databases of a reference.
- **Activity panel** (`Tab`): workers, papers in progress, decision counts, messages.
- **Config** (`,` / `c`): see [Configuration](#configuration).
- Everywhere: `n` note, `p` opens the PDF in the local viewer, `e` export, `?` help, `q` quit,
  `j/k g/G PgUp/PgDn` navigation, `Esc` back.

Results of a previous run are shown at once (from the cache). Decisions are saved immediately in
`round0_decisions.json`. They end up in the xlsx at the end of every run, on `e` and on quit:
- *Chair N decision* and *Rationale / notes* in Summary;
- *Manual outcome* and *Notes* in Details;
- *Manual validation* in References.

`triaginator-cli` reads the same file, so a later CLI run keeps the decisions.

## Conference profiles

What changes from one conference to another lives in a **profile**, a TOML file: the CFP rules
and the keyword lists the filters are built from.

The package ships only `example`, which shows the format with generic rules and deliberately
minimal lists: **make your own profile and keep it private**. Published keyword lists tell authors
exactly what to avoid, and would let them game the checks of a specific conference.

```bash
triaginator-cli --dump-profile example > ~/myconf/myconf.toml          # start from the example
triaginator-cli --init-config --profile ~/myconf/myconf.toml            # make it the default
triaginator-cli <pdf-dir> --profile ~/myconf/myconf.toml               # or choose it per run
```

While the example profile is in use, the tool warns about it at every start.

**Conference rules:**

| Section | What |
|---|---|
| `[conference]` | `name` (shown in the xlsx and TUI), `criteria` (the chairs' criteria document, shown in the Legend), `topic` (word used in the *Out of scope* evidence) |
| `[layout]` | `page_size`, `page_name`, `text_block`, `tolerance` (pt), `body_font` (min/max pt), `columns` (1 or 2), `description` |
| `[[categories]]` | one per category: `name`, `prefix` (`""` for the default one, exactly one), `pages`, `count` (`body`: refs/appendices excluded; `total`), `over_limit` (`FLAG`/`CHECK`), `blind` (anonymity required), `contrib` (`full`/`short`/`none`) |

**Keyword lists**, one section per criterion:

| Section | Lists |
|---|---|
| `[prefix]` | `wrong_prefixes` |
| `[scope]` | `topic_terms` |
| `[blind]` | `affiliations` (case-sensitive), `anonymous_markers`, `self_references`, `code_hosts`, `anonymous_repos`, `acknowledgments_headings`, `funding` |
| `[contrib]` | `eval_headings` |
| `[residue]` | `strong`, `weak`, `injection`, `hidden_suspicious` |
| `[quality]` | `broken_refs` |
| `[[required_sections]]` | sections that must be present (see below) |

- **Syntax:** every entry is a Python regex, and the entries of a list are ORed. Write them in
  single quotes (`'\bCVE-\d+'`: no escaping needed), or in `'''…'''` if they contain an apostrophe.
- **Headings:** for the `*_headings` lists the title text is enough; the script adds the section
  numbering and anchors the pattern to a line.
- **Validation:** the profile is checked at start-up. A missing list, a bad regex or an invalid
  rule stops the tool with an error naming the section and entry. The file is re-read at every `--watch` round and at
  every `r` in the TUI.
- **Cache:** when the file changes, the cache is invalidated and the papers are analysed again
  (hallucinator is not re-run).

### Required sections

Each `[[required_sections]]` table is a check, and therefore a column of the xlsx: a section with one
of the titles in `headings` must be present: e.g. an *Ethics* section, a *GenAI use* statement, or
an *Open Science* section, if the CFP asks for them.

```toml
[[required_sections]]
key = "genai"                       # identifier
name = "GenAI Use section"          # column title
headings = ['Generative AI Use', 'Use of (?:Generative )?AI']
where = "body"                      # "body" = before the References; "anywhere" = appendices count too
missing = "CHECK"                   # outcome when missing: CHECK or FLAG
```

The title can be numbered ("7.", "A."), and it can be on its own line or run-in at the start of a
paragraph (`\paragraph{Ethics considerations.} …`). If the section is present but after the References
while it must be in the body, the outcome is CHECK.

The numeric thresholds (e.g. how many `??` give a FLAG, the minimum text size in figures) are in
the `[thresholds]` section of the configuration.

## Output

Results go to `<pdf-dir>/round0_results/` (or `-o`):

| File | Content |
|---|---|
| `round0_<date>.xlsx`, `round0_latest.xlsx` | the file to share |
| `round0_<date>.csv` | the same summary, with the full evidence next to each outcome (up to 40 items per criterion) and the abstract (`;`, UTF-8 with BOM for Excel) |
| `round0_<date>_references.csv` | the references flagged by hallucinator (like the References sheet) |
| `round0_decisions.json` | decisions and notes taken in the TUI |
| `hallucinator/<paper>.json` | hallucinator results, which can be reopened with `hallucinator-tui --load` |
| `cache/` | per-paper analysis; an unchanged PDF is not analysed again (`--force` redoes everything) |

> Submissions are confidential: keep the PDF and results folders **outside cloud-synced folders**,
> and share only the xlsx.

### xlsx sheets

- **Summary**: one row per paper.
  - The outcome of each criterion (OK / CHECK / FLAG / MANUAL / N/A / ERROR, colour-coded).
  - The abstract, for the 10' read.
  - one *Chair N decision* column per chair, and *Final decision* (drop-down Pass / Desk reject /
    Discuss), and notes.
- **Details**: one row per paper × criterion, with the evidence (snippets, numbers) and *Manual
  outcome* (OK / Violation / Doubtful).
- **References**: the `not_found`, `author_mismatch`, `retracted` and `inconclusive` references.
  - Each row has the raw citation and the authors.
  - *Manual validation* takes Real / Hallucinated / Parsing error / Doubtful.
- **Legend**.

## What it checks

The rules (limits, prefixes, layout) and the keyword lists come from the profile.

| Criterion | How | Limits |
|---|---|---|
| Page limit | pages before "References" (or all pages, per category) vs the category's limit | if the "References" heading is not found → CHECK |
| Layout | page size, body font size, number of columns, text-block size | heuristic: A4 and single column are caught, slightly tweaked margins are not |
| Category prefix | title prefix vs the categories' prefixes; wrong or near-miss prefixes → FLAG; a short paper without a prefix → CHECK | the title is the line in the largest font on p. 1 |
| Double-blind | emails/affiliations before the abstract, PDF author metadata, first-person self-references, non-anonymous code repositories, acknowledgments/funding | does not catch badly done third-person self-citations |
| Originality | MANUAL (HotCRP, DBLP, arXiv, Google Scholar, by hand) | |
| Out of scope | density of the profile's topic terms in title, abstract and body | only a warning sign: read the abstract |
| Hallucinated refs | `hallucinator-cli`: many not found, retracted or problematic → FLAG; otherwise CHECK if anything is flagged | **always validate manually** |
| Prompt residue | text left over by generative-AI tools, instructions aimed at LLM reviewers, hidden (white or tiny) text | white text in figures can give false positives |
| Technical contribution | no evaluation/results section, few figures/tables and numbers, short text → CHECK; clear-cut case → FLAG "SUSPICIOUS" | only blatant cases |
| Required sections | one column per `[[required_sections]]` | only the section title counts, not its content |
| Overall quality | unresolved references and disproportionate figures (details below) | heatmaps (rasters inside a vector plot) are not checked for distortion; text inside raster images is not measured; some false positives remain, especially with unusual layouts |

**Overall quality** in detail:
- **Unresolved references:** `??` (`\ref` to a missing label), `[?]` / `[3, ?]` (`\cite` with a
  missing key), `? (?)` (natbib). From 1 → CHECK, from `broken_refs_flag` (default 3) → FLAG.
- **Disproportionate figures** (at most CHECK):
  - raster images distorted (aspect ratio off from the pixels' by more than 15%) or pixelated
    (< 75 dpi);
  - figures spilling into the side margins or over the other column's text;
  - figures filling > 85% of the page;
  - text in figures unreadable (< 4.5pt) or oversized (> 1.6× the body).

No desk reject should be decided on the automatic outcome alone: FLAG and CHECK say where to look.

## hallucinator

- **Install:** see the [hallucinator](https://github.com/gianlucasb/hallucinator) README. `hallucinator-tui`
  is useful to review the JSON files.
- **API keys** (OpenAlex, Semantic Scholar) are read from `~/.config/hallucinator/config.toml`.
- **Online DBLP is behind an anti-bot protection**, so references that only DBLP could verify come
  out `inconclusive`. The script uses the offline index in `~/.local/share/hallucinator/dblp.db` on
  its own, if it exists.
  - To (re)build it (about 1 GB download):
    `hallucinator-cli update-dblp ~/.local/share/hallucinator/dblp.db`.
  - If the download is blocked, get `https://dblp.uni-trier.de/xml/dblp.xml.gz` from the browser and
    add `--from-file <file>`.
  - Then re-run with `--retry-inconclusive`.
- **Europe PMC** (biomedical, slow: it times out and makes references `inconclusive`) is disabled by
  default; `--disable-dbs ""` re-enables it.
- **Other options passed to hallucinator:** `--num-workers`, `--disable-dbs`, `--url-match`,
  `--{acl,arxiv,openalex}-offline`, `--hallucinator-timeout`. They are also settable in the
  `[hallucinator]` section of the configuration.
- **API keys and the other hallucinator settings** stay in hallucinator's own
  `~/.config/hallucinator/config.toml`, which `hallucinator-cli` reads by itself.

## Acknowledgments

triaginator exists because of [hallucinator](https://github.com/gianlucasb/hallucinator) by Gianluca Stringhini
(AGPL-3.0): a tool that checks the references of academic papers against DBLP, OpenAlex, Semantic
Scholar, arXiv and other databases to spot hallucinated or fabricated citations. Running it on the
submissions of a conference was the starting point: triaginator grew around it to cover the other
desk-rejection criteria of a "Round 0".

From hallucinator it takes:
- the **reference check** itself: triaginator calls `hallucinator-cli` and does not reimplement it;
- the **name** (the *-inator*) and the idea of a helper that flags and leaves the decision to humans;
- the **organisation of the terminal UI** (Queue → Paper → Detail, activity panel, pro-tips, key
  bindings) and of the **configuration** (precedence defaults < file < env < CLI, the Config screen
  with tabs, Ctrl+S, the unsaved-changes prompt), reimplemented in Python with Textual.

No hallucinator code is included in this repository. hallucinator is a separate tool, to be installed
on its own.

## Development

```bash
git clone https://github.com/BrosDs/triaginator && cd triaginator
uv run triaginator-cli --help      # runs from the working tree
uv run --group dev pytest              # tests (synthetic PDFs, generated on the fly)
uv run --group dev ruff check . && uv run --group dev ruff format --check .
```

Source layout (`src/triaginator/`):

| Module | What |
|---|---|
| `cli.py` | `triaginator-cli`: options, batch run |
| `config.py` | configuration file, env vars, precedence |
| `profile.py`, `profiles/` | conference profiles: CFP rules and keyword lists |
| `document.py` | PDF parsing (PyMuPDF): title, abstract, references, layout |
| `checks.py` | the desk-rejection checks |
| `hallucinator.py` | `hallucinator-cli` integration |
| `processing.py` | per-paper analysis and cache |
| `export.py`, `persistence.py` | xlsx/CSV report, decisions taken in the TUI |
| `tui/` | `triaginator-tui` (Textual): one module per screen, as in hallucinator-tui |

Please do not add real keyword lists or conference-specific profiles to the repository.

## License

GNU Affero General Public License v3.0 or later: see [LICENSE](LICENSE). PyMuPDF, which
triaginator is built on, is AGPL-3.0 as well.
