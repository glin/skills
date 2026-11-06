# Repeated-regression diagnosis

Read this when two consecutive correction rounds introduce accepted regressions.

When two consecutive correction rounds introduce accepted regressions caused by their preceding corrections, diagnose before another patch. Classify causation from each fix delta and the exact findings. Touching the same file alone proves nothing. Record the triggering findings in the existing round notes. Ask a fresh read-only strong reviewer, under a stated tool-call budget, for the faulty assumption, affected states and transitions, competing repairs, discriminating checks and an updated brief. That reviewer writes no product code. The diagnosis supplies the required replan, not authority for another fix. An explicit grant for continued rounds permits work after diagnosis within the existing scope and other limits.
