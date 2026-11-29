# Phase 8 web benchmark protocol

## Purpose

The summary utility reports repeated-run variability for a single dataset case, engine, input artifact and configuration. It is a descriptive analysis helper, not an execution scheduler and not a source of measured results.

## Identity and provenance

Every input JSON must declare:
- `dataset_id` and `dataset_version`;
- `engine_id`;
- SHA-256 of the exact input artifact;
- SHA-256 of the normalized engine configuration;
- unique run IDs;
- status, wall duration and output bytes for each run;
- optional verified precision/recall/F1 values and canonical observation keys;
- cache policy and hardware profile metadata where available.

Do not combine different input hashes, engine versions, analyzer configurations or dataset versions into one summary. Create separate summaries instead. The supplied configuration hash should bind tool version, adapter version, options, runtime image digest and relevant environment configuration.

## Repetitions and exclusions

- At least three successful independent repetitions are required.
- Failed, timed-out, incompatible or cancelled runs remain listed under `excluded_runs`, but they are not included in numeric summaries.
- Run IDs must be non-empty and unique.
- The utility rejects negative/non-finite duration and output metrics.
- Do not treat retries of the same output directory as independent repetitions; each attempt must have a fresh run ID and isolated output.
- For performance claims, use at least five repetitions where practical and report the environment and known sources of variance.

## Statistics

For duration, output footprint and any supplied accuracy metric, the summary reports:
- sample count, median, minimum and maximum;
- first and third quartiles using linear interpolation;
- median absolute deviation and sample standard deviation;
- deterministic percentile-bootstrap 95% confidence interval for the median (2,000 resamples, deterministic seed derived from dataset/engine/input/configuration identity).

Observation stability is the mean pairwise Jaccard similarity of canonical observation-key sets. It is null when fewer than two sets are supplied or any supplied set is empty; empty observations are not silently treated as perfect agreement.

Precision, recall and F1 remain null when the input data has no verified metric values. Do not convert missing ground truth into zero. Any non-null accuracy values must have been independently reviewed against capability-compatible expected labels.

## Cache and hardware controls

The summary records cache policy and hardware profile exactly as supplied. It does not flush filesystem caches, pin CPU frequency, disable turbo, isolate CPU cores, normalize thermal state or control network conditions. Use `not_controlled` when the laboratory did not control these factors. Do not compare cross-machine runs as if hardware were identical.

For a controlled cold/warm study, run separate experiment groups with documented cache protocol and retain the exact run manifests. The current tool does not schedule that protocol.

## Run

```bash
python scripts/summarize_web_benchmarks.py \
  --input path/to/repeated-runs.json \
  --output path/to/summary.json
```

See [implementation notes](IMPLEMENTATION.md) and [testing guide](TESTING.md). The in-repository fictional Conduit Mini fixture is for pipeline/contract testing only; it must not be used to claim representative website reconstruction accuracy.
