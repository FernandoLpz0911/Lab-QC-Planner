# Lab QC Planner

[![CI](https://github.com/FernandoLpz0911/Lab-QC-Planner/actions/workflows/ci.yml/badge.svg)](https://github.com/FernandoLpz0911/Lab-QC-Planner/actions/workflows/ci.yml)

Medical labs test control samples with a known value to make sure their machines still measure correctly. In a 2025 survey, a third of labs said a control was out of range every day. Half of them use the same tight limits for every test, which also stop about 1 in 11 good runs when two controls are used.

This app checks control results against the common rules, and works out which rules a test really needs.

![Potassium control results over four months, with the runs that broke a rule marked](docs/screenshot.png)

## What it does

- Imports control results from a CSV and marks the runs that break a rule, with the likely cause.
- Groups bad runs into problems. For each one you write down what was wrong, what you did and your initials, and the rules start over from there.
- Uses the mean and SD you enter for a lot, or its first 20 results until you do.
- Puts analyzers that run the same test side by side: how steady each one is, and how far they are apart.
- Compares 21 options for a test by false alarms, how well they catch a real problem, and how many patients can safely go between control runs. Then it names one.
- Tests how fast an average of patient results would notice a problem between control runs.
- Makes a monthly summary you can open in Tableau or Power BI.

The planner uses 50,000 simulated labs. I checked its math against published numbers: with the same assumptions as Westgard's calculator, it gives 75 and 40 patients between runs where his gives 74 and 39. [docs/design.md](docs/design.md) has the research, the math and the one difference I could not explain.

## Run it

You need Python 3.11 and Node 20 or newer.

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd frontend && npm ci && npm run build)
.venv/bin/uvicorn labqc.api:app
```

Open http://localhost:8000. It starts with made-up results that have a few problems added on purpose. To keep your own results, set a database file first: `export LABQC_DB=qc.db`.

The CSV needs the columns `test`, `level`, `lot`, `measured_at` and `value`. Add an `analyzer` column if a test runs on more than one. The page links to an example file. A targets file needs `test`, `level`, `lot`, `mean` and `sd`.

It also works without the page:

```bash
.venv/bin/labqc demo results.csv
.venv/bin/labqc check results.csv
.venv/bin/labqc check results.csv --targets targets.csv
.venv/bin/labqc plan --allowable 10 --bias 2 --cv 2
.venv/bin/labqc patients patients.csv --error 8
```

## Test it

```bash
.venv/bin/pytest && .venv/bin/ruff check .
cd frontend && npm test
```

## Limits

This is a learning project, not a medical device. All results in it are made up, and it has not been tested with data from a real lab. There are no accounts, so only run it on your own computer.

## License

[MIT](LICENSE)
