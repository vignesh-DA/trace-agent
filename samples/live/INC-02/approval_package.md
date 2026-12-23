# TRACE Â· INC-02 Â· v1

ACTIVE / PENDING / VERIFIED

ACCESS_NETWORK / HIGH ? Peak failure signal 29 vs baseline 0, increase 29

EV-555b2c05c9eb48ea9edb398ae051c650 EV-66312ce5a4254ab388735e6d9d52cee4 EV-088518508a914e168941ffa57d72b21c EV-7bd87bb084864945b63c1c8c1a43c55e





## Diagnosis

worker-5012 removed route_328

Confidence 0.90

EV-6869a6408d1f45c7bba24eafb767001e EV-66312ce5a4254ab388735e6d9d52cee4 EV-7bd87bb084864945b63c1c8c1a43c55e

## Confirmed observations

- EV-555b2c05c9eb48ea9edb398ae051c650 worker-5012 failures 0.0

- EV-66312ce5a4254ab388735e6d9d52cee4 worker-5012 failures 14.0

- EV-088518508a914e168941ffa57d72b21c worker-5012 failures 29.0

- EV-7bd87bb084864945b63c1c8c1a43c55e worker-5012 unreachable route_328

## Advisory plan

- Observed impact on worker-5012, entity route_328, request unidentified. Peak failure signal 29 vs baseline 0, increase 29 (EV-66312ce5a4254ab388735e6d9d52cee4, EV-7bd87bb084864945b63c1c8c1a43c55e). Wider impact unknown.

- Mitigation for worker-5012: restore the last approved access path for route_328 in a limited canary. Risk: granting excessive access to unrelated callers. Evidence: worker-5012 removed route_328 (EV-6869a6408d1f45c7bba24eafb767001e).

- Permanent fix: reconcile worker-5012 with the approved worker-5012 revision for route_328. Add a regression check for &#x27;worker-5012 unreachable route_328&#x27; (EV-7bd87bb084864945b63c1c8c1a43c55e). Validate compatibility with other consumers before promotion.

- Validate read-only: compare effective permissions and failed connection counts for worker-5012/route_328. Compare worker-5012 failure counts against the baseline 0 (EV-555b2c05c9eb48ea9edb398ae051c650) and inspect matching logs.

- Rollback trigger: for worker-5012, if failures exceed 0 or the same error recurs, stop the canary, restore its previous approved worker-5012 revision and repeat validation.

## Investigation

- Read

- Read

- Classification

- Triage

- Model

- Hypothesis

- Read

- Check result

- Hypothesis

- Read

- Check result

- Tier A

- Tier B

- Model

- Model

- Challenger

- Decision

- Human review