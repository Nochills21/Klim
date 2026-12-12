"""Measure the match threshold on your own book.

The gate books someone when their best score against a person is at least
`match` (0.40 for KlimFaces, 0.42 and 0.52 for the lighter models), and nothing
in the product chose that number from data. This reads the exemplars already in
your face memory, scores every probe against its own person and against the best
other person, and prints what a given threshold would actually do:

  * the genuine and impostor score distributions,
  * the false-accept rate (FAR) and false-reject rate (FRR) at each threshold,
  * the equal-error rate, and
  * the lowest threshold that meets a false-accept rate you name.

It only reads: the book is copied to a temporary folder first, so the live
database and its WAL are never opened. No names are printed.

    python tools/calibrate_threshold.py
    python tools/calibrate_threshold.py --target-far 0.001 --json calibration.json
    python tools/calibrate_threshold.py --book "C:/path/to/memory.db"

What the numbers mean, and what they do not
  * A probe is one stored exemplar. Its genuine score is its best cosine to the
    same person's *other* exemplars (itself excluded); its impostor score is its
    best cosine to any other person - which is exactly the comparison the gate
    makes when it looks for the best person in the book.
  * FAR here is "of these impostor pairs, how many would be accepted". With a
    small book that estimate is coarse: the report also prints a 95% upper
    bound, so a 0/n result reads as "below 3/n", not "impossible".
  * The book is your staff, your camera and your lighting. A comfortable
    threshold on 5 people is not a promise about 500, and scores from another
    camera or model are not comparable.
  * Since the presentation check landed, a false accept must also move or blink,
    so the panel is an upper bound on bookable false accepts.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class CalibrationError(RuntimeError):
    """Not enough in the book to say anything useful."""


# --------------------------------------------------------------------- pairs
def score_matrix(vectors: np.ndarray, people: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Genuine and impostor score per probe.

    Both arrays hold one entry per probe (NaN when a probe has no counterpart):
    the best score against the same person's other exemplars, and the best score
    against any other person.
    """
    vectors = np.asarray(vectors, np.float64)
    people = np.asarray(people)
    n = len(vectors)
    if n == 0:
        raise CalibrationError("the book has no exemplars")
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    unit = vectors / norms
    sims = unit @ unit.T
    np.fill_diagonal(sims, -np.inf)

    genuine = np.full(n, np.nan)
    impostor = np.full(n, np.nan)
    for i in range(n):
        same = (people == people[i])
        same[i] = False
        if same.any():
            genuine[i] = float(sims[i, same].max())
        other = ~same
        other[i] = False
        if other.any():
            impostor[i] = float(sims[i, other].max())
    return genuine, impostor


def rates(genuine: np.ndarray, impostor: np.ndarray, threshold: float) -> dict:
    """FAR and FRR at one threshold, over the probes that have a counterpart."""
    g = genuine[~np.isnan(genuine)]
    i = impostor[~np.isnan(impostor)]
    false_accepts = int((i >= threshold).sum())
    false_rejects = int((g < threshold).sum())
    return {
        "threshold": float(threshold),
        "far": float(false_accepts / len(i)) if len(i) else float("nan"),
        "frr": float(false_rejects / len(g)) if len(g) else float("nan"),
        "false_accepts": false_accepts,
        "impostor_probes": int(len(i)),
        "false_rejects": false_rejects,
        "genuine_probes": int(len(g)),
    }


def sweep(genuine: np.ndarray, impostor: np.ndarray, thresholds) -> list[dict]:
    return [rates(genuine, impostor, t) for t in thresholds]


def equal_error(genuine: np.ndarray, impostor: np.ndarray, fine: int = 400) -> dict:
    """The threshold where FAR and FRR cross, and the rate there."""
    rows = sweep(genuine, impostor, np.linspace(0.0, 1.0, fine + 1))
    rows = [r for r in rows if not (np.isnan(r["far"]) or np.isnan(r["frr"]))]
    if not rows:
        raise CalibrationError("no threshold could be evaluated")
    best = min(rows, key=lambda r: abs(r["far"] - r["frr"]))
    return {"threshold": round(best["threshold"], 3), "eer": round((best["far"] + best["frr"]) / 2, 4),
            "far": best["far"], "frr": best["frr"]}


def choose_for_target(genuine: np.ndarray, impostor: np.ndarray, target_far: float,
                      step: float = 0.005) -> dict:
    """Lowest threshold whose measured FAR is at or below the target.

    Lowest, because FRR only grows as the threshold rises; ties go to the wider
    acceptance.
    """
    i = impostor[~np.isnan(impostor)]
    if not len(i):
        raise CalibrationError("no impostor pairs: enrol at least two people")
    rows = sweep(genuine, impostor, np.round(np.arange(step, 1.0 + step / 2, step), 4))
    meeting = [r for r in rows if not np.isnan(r["far"]) and r["far"] <= target_far]
    if not meeting:
        lowest = rows[-1]
        return {"threshold": 1.0, "far": 0.0, "frr": 1.0, "ok": False,
                "best_possible_far": min(r["far"] for r in rows), "impostor_probes": int(len(i)),
                "note": "not even 1.0 rejects every impostor pair" if lowest else ""}
    pick = dict(meeting[0])
    pick["method"] = "lowest threshold meeting the target"
    g = genuine[~np.isnan(genuine)]
    # When the two classes leave a gap, sit in the middle of it rather than just
    # above the worst impostor: same measured FAR, twice the margin.
    if pick["far"] == 0 and len(g) and i.max() < g.min():
        mid = (float(i.max()) + float(g.min())) / 2
        pick = dict(rates(genuine, impostor, mid))
        pick["method"] = "halfway between the worst impostor and the weakest genuine"
    pick["ok"] = True
    pick["gap_max_impostor"] = float(i.max())
    pick["gap_min_genuine"] = float(g.min()) if len(g) else float("nan")
    # rule of three: with zero false accepts the true rate is below ~3/n at 95%
    pick["far_upper_95"] = float(1 - 0.05 ** (1 / len(i)))
    return pick


def summarise(values: np.ndarray) -> dict:
    v = np.asarray(values, np.float64)
    v = v[~np.isnan(v)]
    if not len(v):
        return {}
    q = [0, 1, 5, 25, 50, 75, 95, 99, 100]
    return {"n": int(len(v)), "mean": float(v.mean()),
            **{"p%g" % p: float(np.percentile(v, p)) for p in q}}


# ---------------------------------------------------------------- the book
def _db_path(book: str | None) -> Path:
    if book:
        p = Path(book).expanduser()
        return p / "memory.db" if p.is_dir() else p
    from klim.memory.store import default_dir
    return default_dir() / "memory.db"


def copy_book(db: Path, into: Path) -> Path:
    """Copy the book (with any WAL) so the live one is only ever read by SQLite's own copy."""
    if not db.exists():
        raise CalibrationError("no book at %s - enrol some people in Klim first" % db)
    into.mkdir(parents=True, exist_ok=True)
    target = into / "memory.db"
    shutil.copy2(db, target)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db) + suffix)
        if side.exists():
            shutil.copy2(side, str(target) + suffix)
    return target


def exemplars_from(db: Path) -> tuple[np.ndarray, np.ndarray]:
    from klim.memory import secure
    try:
        con = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
        try:
            rows = con.execute("SELECT person_id, emb FROM exemplars").fetchall()
        finally:
            con.close()
    except sqlite3.Error as e:
        raise CalibrationError("cannot read %s: %s" % (db, e))
    vectors, people = [], []
    for pid, blob in rows:
        try:
            v = np.frombuffer(secure.unprotect(blob), np.float32)
        except Exception:
            continue
        if v.size and np.isfinite(v).all():
            vectors.append(v.astype(np.float64))
            people.append(int(pid))
    if not rows:
        raise CalibrationError("the book has no exemplars - enrol some people in Klim first")
    if not vectors:
        raise CalibrationError("none of the %d exemplars could be decrypted: was this book "
                               "written by a different Windows account?" % len(rows))
    lengths = {len(v) for v in vectors}
    if len(lengths) > 1:
        keep = max(lengths, key=lambda n: sum(1 for v in vectors if len(v) == n))
        pairs = [(v, p) for v, p in zip(vectors, people) if len(v) == keep]
        vectors = [v for v, _p in pairs]
        people = [p for _v, p in pairs]
    return np.array(vectors, np.float64), np.array(people, np.int64)


@dataclass
class Result:
    book: str
    model: str
    model_dim: int
    current_match: float
    people: int
    exemplars: int
    genuine: dict
    impostor: dict
    sweep: list
    eer: dict
    chosen: dict
    target_far: float


def calibrate(book: str | None, target_far: float, thresholds=None) -> Result:
    from klim.inference.models import recogniser_profile
    profile = recogniser_profile()
    db = _db_path(book)
    with tempfile.TemporaryDirectory(prefix="klim-calibration-") as tmp:
        copy = copy_book(db, Path(tmp))
        vectors, people = exemplars_from(copy)
    if len(set(people.tolist())) < 2:
        raise CalibrationError("the book has one person: impostor scores need at least two")

    genuine, impostor = score_matrix(vectors, people)
    if not np.isfinite(genuine).any():
        raise CalibrationError("no person has two exemplars: genuine scores need two views of someone")
    marks = [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]
    if thresholds:
        marks = sorted({round(float(t), 4) for t in list(marks) + list(thresholds)})
    return Result(
        book=str(db), model=profile.display, model_dim=int(profile.dim), current_match=float(profile.match),
        people=int(len(set(people.tolist()))), exemplars=int(len(vectors)),
        genuine=summarise(genuine), impostor=summarise(impostor),
        sweep=sweep(genuine, impostor, marks),
        eer=equal_error(genuine, impostor),
        chosen=choose_for_target(genuine, impostor, target_far),
        target_far=float(target_far),
    )


# ------------------------------------------------------------------ report
def report(r: Result) -> str:
    out = []
    out.append("Klim threshold calibration")
    out.append("  book       %s   (read from a temporary copy)" % r.book)
    out.append("  model      %s, dim %d, current match %.2f" % (r.model, r.model_dim, r.current_match))
    out.append("  data       %d people, %d exemplars" % (r.people, r.exemplars))

    def line(label, s):
        if not s:
            return "  %-8s (none)" % label
        return ("  %-8s n=%d  min %.3f  p1 %.3f  p5 %.3f  median %.3f  p95 %.3f  p99 %.3f  max %.3f"
                % (label, s["n"], s["p0"], s["p1"], s["p5"], s["p50"], s["p95"], s["p99"], s["p100"]))

    out.append(line("genuine", r.genuine))
    out.append(line("impostor", r.impostor))
    out.append("")
    out.append("  threshold   FAR          FRR          impostors accepted / genuine rejected")
    for row in r.sweep:
        mark = "  <- current" if abs(row["threshold"] - r.current_match) < 1e-9 else ""
        out.append("  %8.3f   %7.2f%%    %7.2f%%      %d/%d  %d/%d%s"
                   % (row["threshold"], row["far"] * 100, row["frr"] * 100,
                      row["false_accepts"], row["impostor_probes"],
                      row["false_rejects"], row["genuine_probes"], mark))
    out.append("")
    out.append("  equal error rate %.1f%% at threshold %.3f (FAR %.2f%%, FRR %.2f%%)"
               % (r.eer["eer"] * 100, r.eer["threshold"], r.eer["far"] * 100, r.eer["frr"] * 100))
    c = r.chosen
    if c.get("ok"):
        out.append("  target FAR %.3f%%: threshold %.3f gives FAR %.2f%% (95%% upper bound %.2f%%), FRR %.2f%%"
                   % (r.target_far * 100, c["threshold"], c["far"] * 100,
                      c.get("far_upper_95", 0) * 100, c["frr"] * 100))
        out.append("  picked as: %s; worst impostor %.3f, weakest genuine %.3f"
                   % (c.get("method", ""), c.get("gap_max_impostor", 0), c.get("gap_min_genuine", 0)))
    else:
        out.append("  target FAR %.3f%% not reachable on this book: lowest measured FAR is %.2f%%"
                   % (r.target_far * 100, (c.get("best_possible_far") or 0) * 100))
    out.append("")
    out.append("  Apply it in the console with :threshold %.3f (saved in the book, live at once),"
               " or in klim/inference/profiles.py (RecogniserProfile.match for %s)."
               % (c["threshold"], r.model))
    out.append("  A small book flatters the numbers: the upper bound is the honest part.")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Measure FAR/FRR of the match threshold on this machine's book.")
    ap.add_argument("--book", help="memory.db or its folder (default: the app's own book)")
    ap.add_argument("--target-far", type=float, default=0.001,
                    help="false-accept rate to meet, e.g. 0.001 (default) or 0.01")
    ap.add_argument("--threshold", type=float, action="append", dest="thresholds",
                    help="extra threshold to tabulate (repeatable)")
    ap.add_argument("--json", help="also write the numbers here")
    args = ap.parse_args(argv)

    try:
        result = calibrate(args.book, args.target_far, args.thresholds)
    except CalibrationError as e:
        print("Cannot calibrate: %s" % e, file=sys.stderr)
        return 2
    print(report(result))
    if args.json:
        Path(args.json).write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
        print("\nWrote %s" % args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
