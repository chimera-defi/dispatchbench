# dispatchbench
This benchmark compares model and effort settings on Python problems and small repository tasks.
Run `python3 -m pytest -q tests` and `make audit`.
Edit `docs/*.tmpl.md` rather than generated pages (`README.md`, `docs/REPORT.md`, `results/report/`). `results/README.md` and the generated tables in `docs/SETUP.md` come from `python3 -m analysis.docs_index`.
Use `make report` to rebuild from cached data without model calls.
Keep grading separate from report generation so historical result rows stay intact.
