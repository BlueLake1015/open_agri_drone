<!-- Conventional-commit style title, e.g. "feat: add lidar mount attachment" -->

## What & why

## Checklist

- [ ] `python -m pytest` passes — it runs the aircraft and spray suites
      together (update baselines in `src/tests/test_assembly.py` if the design
      deliberately changed, and in `verification/baselines/` if a check record did)
- [ ] New vendor STEP files were run through `src/tools/simplify_step.py`
      before committing
- [ ] Docs/links updated where paths changed
