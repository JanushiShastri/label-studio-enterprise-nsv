# Agreement Metrics

Inter-rater agreement is the question: when two or more people
annotate the same item, how often do they agree? It's the headline
quality signal for a multi-annotator project, and it's what
`/api/enterprise/projects/<pid>/agreement/` returns.

The endpoint dispatches to one of three implementations based on the
shape of your annotations. All three are in
`enterprise_features/agreement.py`, in pure numpy.

---

## Cohen's kappa — 2 raters, categorical labels

Used when exactly two distinct annotators have submitted on the
project's tasks and each annotation reduces to a single category
(`Choices` or `Labels` tag).

The math:

> κ = (Po − Pe) / (1 − Pe)

where `Po` is the observed agreement rate (fraction of items the two
raters agreed on) and `Pe` is the chance-agreement rate (computed
from each rater's marginal label distribution).

Interpretation (Landis & Koch, 1977 — these cutoffs are widely cited
but informal):

| κ          | Strength       |
|------------|----------------|
| < 0        | Worse than chance |
| 0.00–0.20  | Slight         |
| 0.21–0.40  | Fair           |
| 0.41–0.60  | Moderate       |
| 0.61–0.80  | Substantial    |
| 0.81–1.00  | Almost perfect |

For a clinical labelling task you want **at least 0.6**, ideally
0.7+. Below 0.4 you have a labelling-guideline problem, not an
annotator problem — go fix the rubric.

---

## Fleiss' kappa — 3+ raters, categorical labels

Used when 3 or more raters labelled the same items. Needs a fixed
number of raters per item to be well-defined; the implementation
filters down to the most common rater count automatically and tells
you `n_raters_per_item` in the response.

Math is the multi-rater analogue of Cohen's. Same interpretation
table applies.

If exactly 2 raters per item, the endpoint prefers Cohen's (more
familiar, identical answer for the 2-rater case).

---

## Span IoU — TimeSeriesLabels

This is the case I built for time-series tasks (ECG, EEG, etc.).
Cohen's and Fleiss' don't fit, because each annotation is a *list of
spans* — annotators can disagree on whether a region is interesting
*and* on its boundaries.

For each task with N raters, we compare every pair of raters. For
each pair:

1. **Greedy match**: longest spans first, only matching spans with
   the same label, only above the IoU threshold (default 0.5).
   Each span is matched at most once.
2. Compute IoU for each matched pair.
3. Track which spans were matched at all (used for `match_rate`).

Then aggregate across pairs and tasks:

- **`mean_iou_across_tasks`**: average IoU of matched span pairs.
  This says "when annotators agree a region is interesting, how
  closely do their boundaries line up?" Higher is better; 1.0 is
  pixel-perfect.
- **`mean_match_rate`**: fraction of all spans (across raters) that
  found a match with at least one other rater. This says "how often
  do annotators agree something is even *there*?" Lower means
  raters are flagging different events entirely.

For ECG-style annotation work, both numbers matter:

| Scenario | mean_iou | match_rate | Diagnosis |
|----------|----------|------------|-----------|
| Annotators agree on events but disagree on boundaries | High (~0.9+) | High (~0.9+) | Healthy |
| Annotators agree some events exist, drift on boundaries | Medium (0.5–0.7) | High | Boundary-rule ambiguity — refine the rubric |
| Annotators disagree on whether events are present | n/a | Low | Detection threshold ambiguity — bigger problem |
| Annotators agree on events but boundaries are way off | Low (<0.5) | Low | The IoU threshold may be filtering most pairs out — try `?iou_threshold=0.3` |

The endpoint accepts `?iou_threshold=0.5` to tune the matching
sensitivity.

---

## "kind: none"

You'll get this when:

- Fewer than 2 distinct annotators on any task — you don't have
  multi-annotation data yet
- The project has multi-annotated tasks but the annotation `result`
  arrays don't contain `Choices`, `Labels`, or `TimeSeriesLabels`
  values

For the second case, you need to extend `agreement.py`. Add an
extractor function that pulls the comparable signal out of your
specific tag's `result` shape, then add a branch in
`compute_project_agreement`. The two existing extractors
(`extract_choices_label`, `extract_timeseries_spans`) are short
enough to use as a template.

---

## Caveats

- **Not Krippendorff's alpha.** Krippendorff handles missing data
  and arbitrary level-of-measurement, but pure-numpy implementations
  are more involved. If you need it, `nltk.metrics.agreement` has a
  reasonable one — pip install nltk and call it from a small wrapper.
- **No bootstrapped confidence intervals.** The endpoint returns
  point estimates only. For paper-grade reporting, bootstrap your
  own by resampling tasks with replacement.
- **Tasks are weighted equally.** A task with 5 raters contributes
  the same to the mean as a task with 2. If you want per-rater-pair
  weighting, the `agreement.py` functions return enough detail to
  do it client-side.
