# dispatchbench
This benchmark compares model and effort settings on Python problems and small repository tasks.
Run `python3 -m pytest -q tests` and `make audit`.
Edit `docs/*.tmpl.md` rather than the generated pages in `results/report/`.
Use `make report` to rebuild from cached data without model calls.
Keep grading separate from report generation so historical result rows stay intact.
