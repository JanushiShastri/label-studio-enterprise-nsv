"""
Inter-rater agreement metrics.

Three primary metrics:

  cohens_kappa(a, b)                      — 2 raters, categorical labels
  fleiss_kappa(matrix)                    — N raters, categorical labels
  mean_pairwise_iou(spans_per_rater)      — span-based, e.g. TimeSeriesLabels

Plus a project-level entry point `compute_project_agreement(project)` that
inspects the project's labeling config, pulls the relevant annotations,
and returns the most appropriate metric.

Pure-numpy implementations — no scipy / statsmodels dependency. Math
follows the standard textbook definitions; references in each function's
docstring.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable

import numpy as np


# ===========================================================================
# Cohen's kappa (two raters, categorical)
# ===========================================================================

def cohens_kappa(rater_a, rater_b) -> dict:
    """
    Cohen's kappa for two raters labelling the same items with categorical
    labels.

    rater_a, rater_b: equal-length sequences of hashable labels.

    Returns: {"kappa": float, "n_items": int, "n_categories": int,
              "observed_agreement": float, "expected_agreement": float}.

    Reference: Cohen, J. (1960). A coefficient of agreement for nominal
    scales. Educational and Psychological Measurement, 20, 37-46.
    """
    a = list(rater_a)
    b = list(rater_b)
    if len(a) != len(b):
        raise ValueError("rater_a and rater_b must be the same length")
    if not a:
        return {"kappa": float("nan"), "n_items": 0, "n_categories": 0,
                "observed_agreement": float("nan"),
                "expected_agreement": float("nan")}

    categories = sorted({*a, *b}, key=lambda x: str(x))
    cat_index = {c: i for i, c in enumerate(categories)}
    k = len(categories)
    n = len(a)

    confusion = np.zeros((k, k), dtype=np.int64)
    for x, y in zip(a, b):
        confusion[cat_index[x], cat_index[y]] += 1

    po = np.trace(confusion) / n
    row_sums = confusion.sum(axis=1) / n
    col_sums = confusion.sum(axis=0) / n
    pe = float(np.sum(row_sums * col_sums))

    if pe == 1.0:
        kappa = 1.0  # both raters agreed on every item with one category
    else:
        kappa = (po - pe) / (1 - pe)

    return {
        "kappa": float(kappa),
        "n_items": n,
        "n_categories": k,
        "observed_agreement": float(po),
        "expected_agreement": float(pe),
    }


# ===========================================================================
# Fleiss' kappa (N raters, categorical)
# ===========================================================================

def fleiss_kappa(rating_matrix) -> dict:
    """
    Fleiss' kappa for N raters labelling the same items with categorical
    labels.

    rating_matrix: array of shape (n_items, n_categories) where cell [i,j]
    is the *count* of raters who assigned category j to item i.
    Each row should sum to the total number of raters who rated that
    item; rows are allowed to vary if not every rater rated every item,
    but the implementation below assumes constant n_raters per row
    (the standard Fleiss formulation).

    Returns: {"kappa": float, "n_items": int, "n_categories": int,
              "n_raters_per_item": int, "p_bar": float, "pe_bar": float}.

    Reference: Fleiss, J. L. (1971). Measuring nominal scale agreement
    among many raters. Psychological Bulletin, 76(5), 378–382.
    """
    M = np.asarray(rating_matrix, dtype=np.float64)
    if M.ndim != 2:
        raise ValueError("rating_matrix must be 2-dimensional")

    n_items, n_categories = M.shape
    if n_items == 0:
        return {"kappa": float("nan"), "n_items": 0,
                "n_categories": n_categories, "n_raters_per_item": 0,
                "p_bar": float("nan"), "pe_bar": float("nan")}

    n_raters = int(M[0].sum())
    if n_raters < 2:
        return {"kappa": float("nan"), "n_items": n_items,
                "n_categories": n_categories, "n_raters_per_item": n_raters,
                "p_bar": float("nan"), "pe_bar": float("nan")}

    # Per-item agreement P_i = ( sum_j n_ij^2 - n_raters ) / ( n_raters * (n_raters-1) )
    numer = (M ** 2).sum(axis=1) - n_raters
    denom = n_raters * (n_raters - 1)
    P_i = numer / denom

    P_bar = float(P_i.mean())

    # Per-category proportion p_j = (1 / (N * n_raters)) * sum_i n_ij
    p_j = M.sum(axis=0) / (n_items * n_raters)
    Pe_bar = float((p_j ** 2).sum())

    if Pe_bar == 1.0:
        kappa = 1.0
    else:
        kappa = (P_bar - Pe_bar) / (1 - Pe_bar)

    return {
        "kappa": float(kappa),
        "n_items": n_items,
        "n_categories": n_categories,
        "n_raters_per_item": n_raters,
        "p_bar": P_bar,
        "pe_bar": Pe_bar,
    }


# ===========================================================================
# Span-level (temporal) agreement for TimeSeriesLabels
# ===========================================================================

def temporal_iou(span_a, span_b) -> float:
    """
    Intersection-over-union for two 1-D spans.

    span_a, span_b: (start, end) tuples (numbers; same units).
    Returns IoU in [0, 1]. Disjoint -> 0.
    """
    a_start, a_end = span_a
    b_start, b_end = span_b
    if a_end < a_start or b_end < b_start:
        raise ValueError("span end must be >= span start")
    intersection = max(0.0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    if union <= 0:
        return 0.0
    return float(intersection / union)


def _match_spans(a_spans, b_spans, iou_threshold: float = 0.5):
    """
    Greedy matching of two span sets by IoU, restricted to spans with the
    same label. Returns: list of (a_index, b_index, iou). Each span is
    matched at most once.
    """
    matches = []
    used_b = set()
    # Sort A spans by length descending so longer spans are matched first.
    a_order = sorted(
        range(len(a_spans)),
        key=lambda i: -(a_spans[i]["end"] - a_spans[i]["start"]),
    )
    for ai in a_order:
        a = a_spans[ai]
        best_j, best_iou = None, iou_threshold
        for bj, b in enumerate(b_spans):
            if bj in used_b:
                continue
            if a["label"] != b["label"]:
                continue
            iou = temporal_iou((a["start"], a["end"]), (b["start"], b["end"]))
            if iou >= best_iou:
                best_j, best_iou = bj, iou
        if best_j is not None:
            matches.append((ai, best_j, best_iou))
            used_b.add(best_j)
    return matches


def mean_pairwise_iou(spans_per_rater, iou_threshold: float = 0.5) -> dict:
    """
    Compute span-level agreement across N raters who each annotated the
    same time-series item.

    spans_per_rater: list of length N. Each element is a list of dicts
        {"start": float, "end": float, "label": str}.

    Returns:
        mean_iou:     average IoU across all matched span pairs
        match_rate:   fraction of spans (across raters) that found a match
                      with at least one other rater above iou_threshold
        n_pairs:      number of pairwise comparisons made
        n_matches:    count of matched pairs across all comparisons
    """
    n_raters = len(spans_per_rater)
    if n_raters < 2:
        return {"mean_iou": float("nan"), "match_rate": float("nan"),
                "n_pairs": 0, "n_matches": 0}

    iou_values = []
    total_spans = sum(len(s) for s in spans_per_rater)
    matched_span_indices = set()  # (rater_idx, span_idx)

    n_pairs = 0
    for i in range(n_raters):
        for j in range(i + 1, n_raters):
            n_pairs += 1
            matches = _match_spans(
                spans_per_rater[i], spans_per_rater[j], iou_threshold
            )
            for ai, bj, iou in matches:
                iou_values.append(iou)
                matched_span_indices.add((i, ai))
                matched_span_indices.add((j, bj))

    mean_iou = float(np.mean(iou_values)) if iou_values else 0.0
    match_rate = (
        len(matched_span_indices) / total_spans if total_spans else 0.0
    )
    return {
        "mean_iou": mean_iou,
        "match_rate": float(match_rate),
        "n_pairs": n_pairs,
        "n_matches": len(iou_values),
    }


# ===========================================================================
# Annotation-result extraction helpers
# ===========================================================================
# Label Studio annotations come back as a `result` array of dicts. The
# shape varies by tag type. We support the two most common cases below.

def extract_choices_label(annotation_result) -> str | None:
    """
    For Choices / Labels tags. Returns the first choice value found, or
    None if the annotation has no categorical answer.
    """
    if not annotation_result:
        return None
    for item in annotation_result:
        v = item.get("value", {})
        if "choices" in v and v["choices"]:
            return str(v["choices"][0])
        if "labels" in v and v["labels"]:
            return str(v["labels"][0])
    return None


def extract_timeseries_spans(annotation_result) -> list[dict]:
    """
    For TimeSeriesLabels tags. Returns a list of span dicts:
        {"start": float, "end": float, "label": str}
    """
    spans = []
    for item in annotation_result or []:
        v = item.get("value", {})
        if "timeserieslabels" in v and "start" in v and "end" in v:
            for label in v["timeserieslabels"]:
                spans.append({
                    "start": float(v["start"]),
                    "end": float(v["end"]),
                    "label": str(label),
                })
    return spans


# ===========================================================================
# Project-level entry point
# ===========================================================================

def compute_project_agreement(project, iou_threshold: float = 0.5) -> dict:
    """
    Inspect the project, choose the appropriate metric, and run it.

    Returns a dict with keys:
      kind: which metric was applied ("cohen", "fleiss", "iou", "none")
      result: the metric output dict, or {"reason": "..."} if not applicable
      n_tasks_evaluated: how many tasks contributed
    """
    from tasks.models import Annotation, Task  # late import

    # Group annotations by task, only completed (not cancelled).
    tasks_with_annotations = defaultdict(list)
    qs = Annotation.objects.filter(
        task__project=project, was_cancelled=False
    ).only("task_id", "completed_by_id", "result")
    for anno in qs.iterator():
        tasks_with_annotations[anno.task_id].append(anno)

    # Keep only tasks with >= 2 annotators.
    multi_annotated = {
        tid: annos for tid, annos in tasks_with_annotations.items()
        if len({a.completed_by_id for a in annos if a.completed_by_id}) >= 2
    }
    if not multi_annotated:
        return {
            "kind": "none",
            "result": {"reason": "No tasks have 2+ distinct annotators yet."},
            "n_tasks_evaluated": 0,
        }

    # Decide which metric based on what the annotations look like.
    sample = next(iter(multi_annotated.values()))
    has_spans = any(extract_timeseries_spans(a.result) for a in sample)
    has_choices = any(extract_choices_label(a.result) for a in sample)

    n_evaluated = len(multi_annotated)

    if has_spans:
        per_task_results = []
        for annos in multi_annotated.values():
            spans_per_rater = [extract_timeseries_spans(a.result) for a in annos]
            spans_per_rater = [s for s in spans_per_rater if s]
            if len(spans_per_rater) >= 2:
                per_task_results.append(
                    mean_pairwise_iou(spans_per_rater, iou_threshold)
                )
        if not per_task_results:
            return {
                "kind": "none",
                "result": {"reason": "Spans found but no comparable pairs."},
                "n_tasks_evaluated": 0,
            }
        # Aggregate: weighted means.
        ious = [r["mean_iou"] for r in per_task_results if r["n_matches"]]
        rates = [r["match_rate"] for r in per_task_results]
        return {
            "kind": "iou",
            "result": {
                "mean_iou_across_tasks": float(np.mean(ious)) if ious else 0.0,
                "mean_match_rate": float(np.mean(rates)),
                "iou_threshold": iou_threshold,
            },
            "n_tasks_evaluated": len(per_task_results),
        }

    if has_choices:
        # Build the Fleiss matrix: rows = items (tasks), cols = categories.
        # Find the global category set, picking the first non-null choice
        # per (task, rater) pair as the rater's vote.
        votes_per_task: list[list[str]] = []
        all_categories = set()

        for annos in multi_annotated.values():
            # Collapse multiple annotations from the same rater (rare).
            per_rater_choice: dict[int, str] = {}
            for a in annos:
                ch = extract_choices_label(a.result)
                if ch is None:
                    continue
                per_rater_choice.setdefault(a.completed_by_id, ch)
            if len(per_rater_choice) >= 2:
                votes_per_task.append(list(per_rater_choice.values()))
                all_categories.update(per_rater_choice.values())

        if not votes_per_task:
            return {
                "kind": "none",
                "result": {"reason": "Choices found but no comparable pairs."},
                "n_tasks_evaluated": 0,
            }

        cats = sorted(all_categories)
        cat_index = {c: i for i, c in enumerate(cats)}

        # Constant n_raters Fleiss requires every row to have the same
        # rater count. We enforce that by using only the most common count.
        from collections import Counter
        rater_counts = Counter(len(v) for v in votes_per_task)
        n_raters_target = rater_counts.most_common(1)[0][0]
        votes_per_task = [v for v in votes_per_task if len(v) == n_raters_target]
        if n_raters_target < 2 or not votes_per_task:
            return {
                "kind": "none",
                "result": {"reason": "Need at least 2 raters per task for Fleiss."},
                "n_tasks_evaluated": 0,
            }

        # If there are exactly two raters, prefer Cohen's kappa.
        if n_raters_target == 2:
            a_list, b_list = [], []
            for v in votes_per_task:
                a_list.append(v[0])
                b_list.append(v[1])
            return {
                "kind": "cohen",
                "result": cohens_kappa(a_list, b_list),
                "n_tasks_evaluated": len(votes_per_task),
            }

        # Otherwise Fleiss.
        matrix = np.zeros((len(votes_per_task), len(cats)), dtype=np.int64)
        for i, votes in enumerate(votes_per_task):
            for v in votes:
                matrix[i, cat_index[v]] += 1
        return {
            "kind": "fleiss",
            "result": fleiss_kappa(matrix),
            "n_tasks_evaluated": len(votes_per_task),
        }

    return {
        "kind": "none",
        "result": {
            "reason": "Annotations don't contain Choices/Labels or "
                      "TimeSeriesLabels — extend agreement.py with an "
                      "extractor for your tag type."
        },
        "n_tasks_evaluated": n_evaluated,
    }
