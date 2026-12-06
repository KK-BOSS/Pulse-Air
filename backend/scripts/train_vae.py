"""Train and evaluate the VAE fault detector on CPCB Anand Vihar hourly data.

    python scripts/train_vae.py --db-dir ..\\Database            (run from the backend folder)

Steps: correlation analysis -> choose parameters -> 24 h windows, chronological split (train 2020-2023,
validation 2024, test 2025-2026) -> scaler on train only -> train VAE -> thresholds from validation
-> calibrate rule thresholds on validation -> evaluate on test: clean windows and SYNTHETIC faults
(labelled synthetic; injected by this script, they are not real faults).
Outputs: ml/artifacts/{vae.pt,config.json} and reports/vae/{metrics.json,VAE_RESULTS.md,*.png}.
"""
import argparse
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from ml import fault_rules as rules                                    # noqa: E402
from ml.correlation import analyse                                      # noqa: E402
from ml.fault_data import SPLITS, Scaler, load_station, make_windows, save_json  # noqa: E402
from ml.fault_detector import ARTIFACT_DIR, FaultDetector              # noqa: E402
from ml.vae_model import VAE, BETA, scores, train, window_scores                       # noqa: E402

FAULT_TYPES = ("stuck", "spike", "drift")


def auroc(neg, pos):
    """Probability that a random faulty window scores higher than a random clean one."""
    allv = np.concatenate([neg, pos])
    ranks = allv.argsort().argsort() + 1
    return float((ranks[len(neg):].sum() - len(pos) * (len(pos) + 1) / 2) / (len(neg) * len(pos)))


def inject(X, features, kind, rng):
    """Return a faulted copy of raw windows X (N,24,F). One random parameter per window is faulted."""
    Y = X.copy()
    for i in range(len(Y)):
        j = int(rng.integers(len(features)))
        f = features[j]
        pollutant = f != "temperature"
        if kind == "stuck":                                  # sensor freezes for the last 8-12 hours
            n = int(rng.integers(8, 13))
            Y[i, -n:, j] = Y[i, -n - 1, j]
        elif kind == "spike":                                # one reading is far off in the last 8 hours
            t = int(rng.integers(16, 23))
            Y[i, t, j] = Y[i, t, j] * float(rng.uniform(3, 6)) if pollutant else Y[i, t, j] + float(rng.choice([-1, 1]) * rng.uniform(10, 15))
        elif kind == "drift":                                # growing offset over the last 12 hours
            ramp = np.linspace(0, 1, 12)
            if pollutant:
                Y[i, -12:, j] = Y[i, -12:, j] * (1 + float(rng.uniform(0.8, 1.5)) * ramp)
            else:
                Y[i, -12:, j] = Y[i, -12:, j] + float(rng.choice([-1, 1]) * rng.uniform(6, 10)) * ramp
    return Y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-dir", default=os.path.join("..", "Database"))
    ap.add_argument("--site", type=int, default=301)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=os.path.join("reports", "vae"))
    args = ap.parse_args()
    t0 = time.time()
    rng = np.random.default_rng(args.seed)
    np.random.seed(args.seed)

    print("1/6 loading data ...")
    data_all = load_station(args.db_dir, args.site, include_extra=True)
    corr = analyse(data_all)
    features = corr["selected"]
    print(f"    parameters chosen by correlation: {features}")
    data = data_all[features]

    print("2/6 building windows ...")
    X, T = {}, {}
    for name, (a, b) in SPLITS.items():
        X[name], T[name] = make_windows(data, features, a, b)
        print(f"    {name}: {len(X[name])} windows ({T[name].min().date()} .. {T[name].max().date()})")
    scaler = Scaler(features).fit(X["train"])
    Z = {k: scaler.transform(v) for k, v in X.items()}

    print("3/6 training VAE ...")
    model = VAE(24, len(features))
    history = train(model, Z["train"], Z["val"], epochs=args.epochs, seed=args.seed)

    print("4/6 thresholds and rule calibration (validation data) ...")
    err_tr, rec_tr = scores(model, Z["train"], per_feature=True)
    feature_scale = np.median(err_tr, axis=0).tolist()
    s_tr, _ = window_scores(model, Z["train"], feature_scale)
    s_val, rec_val = window_scores(model, Z["val"], feature_scale)
    threshold = float(np.percentile(s_val, 99))
    sigma_jump = rules.sigma_jump_from(Z["train"]).tolist()
    sigma_res = (Z["train"] - rec_tr).reshape(-1, len(features)).std(0).tolist()
    stuck_hours = {f: rules.DEFAULT_STUCK_HOURS.get(f, 6) for f in features}
    resid_val = Z["val"] - rec_val

    def rate(fn):
        return float(np.mean([bool(fn(i)) for i in range(len(Z["val"]))]))
    spike_k = next((k for k in np.arange(3, 60, 0.5)
                    if rate(lambda i: rules.check_spike(Z["val"][i], features, sigma_jump, k)) <= 0.01), 60.0)
    drift_c = next((c for c in np.arange(0.5, 10, 0.1)
                    if rate(lambda i: rules.check_drift(resid_val[i], features, sigma_res, c)) <= 0.01), 10.0)
    print(f"    VAE threshold (99th pct of validation scores) = {threshold:.4f}; spike k = {spike_k}; drift c = {drift_c:.1f}")

    cfg = {"features": features, "threshold": threshold, "feature_scale": feature_scale, "sigma_jump": sigma_jump, "sigma_res": sigma_res,
           "rules": {"stuck_hours": stuck_hours, "spike_k": float(spike_k), "drift_c": float(drift_c)},
           "scaler": scaler.to_dict(), "model": {"n_hours": 24, "n_features": len(features), "latent": 8, "hidden": 64},
           "beta": BETA, "site": args.site, "splits": SPLITS, "window_hours": 24,
           "severity_rule": "score / threshold: >=1 LOW, >=1.5 MEDIUM, >=2.5 HIGH, >=4 CRITICAL",
           "trained_on": "CPCB Anand Vihar hourly data (real station data, not simulated)"}
    os.makedirs(ARTIFACT_DIR, exist_ok=True)
    torch.save(model.state_dict(), os.path.join(ARTIFACT_DIR, "vae.pt"))
    save_json(os.path.join(ARTIFACT_DIR, "config.json"), cfg)
    det = FaultDetector.load()

    print("5/6 evaluating on the test set (2025-2026) ...")
    metrics = {"windows": {k: int(len(v)) for k, v in X.items()}, "features": features,
               "correlation": corr, "threshold": threshold, "spike_k": float(spike_k), "drift_c": float(drift_c)}
    s_test, _ = window_scores(model, Z["test"], feature_scale)
    metrics["score_percentiles"] = {name: {p: float(np.percentile(s, p)) for p in (50, 90, 99)}
                                    for name, s in (("train", s_tr), ("val", s_val), ("test", s_test))}
    res_clean = det.analyse_batch(X["test"])
    status_clean = [r["status"] for r in res_clean]
    n = len(status_clean)
    metrics["clean_test"] = {
        "windows": n,
        "normal_pct": 100 * status_clean.count("NORMAL") / n,
        "anomaly_pct": 100 * status_clean.count("ANOMALY_DETECTED") / n,
        "possible_fault_pct": 100 * status_clean.count("POSSIBLE_SENSOR_FAULT") / n,
        "note": "Real data. Flags here are false alarms, real pollution episodes or genuine faults in the CPCB file; "
                "we cannot tell them apart without ground truth."}
    inj = {}
    for kind in FAULT_TYPES:
        Xf = inject(X["test"], features, kind, rng)
        res = det.analyse_batch(Xf)
        s_f, _ = window_scores(model, scaler.transform(Xf), feature_scale)
        st = [r["status"] for r in res]
        by_type = [any(f["type"] == kind for f in r["findings"]) for r in res]
        inj[kind] = {"windows": len(st),
                     "detected_any_pct": 100 * np.mean([s != "NORMAL" for s in st]),
                     "possible_fault_pct": 100 * np.mean([s == "POSSIBLE_SENSOR_FAULT" for s in st]),
                     "right_rule_pct": 100 * np.mean(by_type),
                     "vae_only_pct": 100 * float(np.mean(s_f >= threshold)),
                     "vae_auroc": auroc(s_test, s_f)}
    metrics["synthetic_faults"] = inj
    metrics["synthetic_note"] = "SYNTHETIC faults injected into real test windows by this script; they are not real hardware faults."
    metrics["history_epochs"] = len(history)
    metrics["runtime_s"] = round(time.time() - t0, 1)
    os.makedirs(args.out, exist_ok=True)
    save_json(os.path.join(args.out, "metrics.json"), metrics)
    save_json(os.path.join(args.out, "history.json"), history)

    print("6/6 writing report ...")
    write_report(args.out, metrics, history, s_val, s_test, threshold)
    print(f"Done in {metrics['runtime_s']} s. Report: {os.path.join(args.out, 'VAE_RESULTS.md')}")


def write_report(out, m, history, s_val, s_test, threshold):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 2, figsize=(11, 3.6))
        ax[0].plot([h["train_loss"] for h in history], label="train")
        ax[0].plot([h["val_loss"] for h in history], label="validation")
        ax[0].set(title="VAE training loss", xlabel="epoch", ylabel="loss"); ax[0].legend()
        ax[1].hist(np.clip(s_test, 0, np.percentile(s_test, 99.5)), bins=60, color="#4a7")
        ax[1].axvline(threshold, color="r", ls="--", label="threshold")
        ax[1].set(title="Anomaly score, test windows (2025-2026)", xlabel="reconstruction error"); ax[1].legend()
        fig.tight_layout(); fig.savefig(os.path.join(out, "vae_training.png"), dpi=130)
    except Exception as exc:                                         # plotting is optional
        print("    (plot skipped:", exc, ")")
    c, sf = m["corr_table"] if "corr_table" in m else None, m["synthetic_faults"]
    lines = ["# VAE fault detection - results", "",
             f"Station: CPCB Anand Vihar (real data). Window: 24 hourly readings. Parameters: {', '.join(m['features'])}.",
             f"Windows: train {m['windows']['train']}, validation {m['windows']['val']}, test {m['windows']['test']} (chronological: 2020-23 / 2024 / 2025-26).", "",
             "## Parameter selection by correlation (with AQI proxy)", "",
             "| Parameter | Spearman | Pearson | Dominant share | Selected |", "|---|---|---|---|---|"]
    for k, v in sorted(m["correlation"]["parameters"].items(), key=lambda kv: -abs(kv[1]["spearman"])):
        sel = "yes" if k in m["features"] else ("not measured by sensor" if not v["measured_by_pulse_air_sensor"] else "no")
        lines.append(f"| {k} | {v['spearman']:.2f} | {v['pearson']:.2f} | {v['dominant_share']:.1%} | {sel} |")
    lines += ["", f"Rule: {m['correlation']['rule']}.", "",
              "## Clean test data (real)", "",
              f"NORMAL {m['clean_test']['normal_pct']:.1f}%, ANOMALY_DETECTED {m['clean_test']['anomaly_pct']:.1f}%, "
              f"POSSIBLE_SENSOR_FAULT {m['clean_test']['possible_fault_pct']:.1f}% of {m['clean_test']['windows']} windows.",
              m["clean_test"]["note"], "",
              "## Synthetic fault detection (test windows with injected faults)", "",
              "| Fault | Detected (any alert) | Flagged POSSIBLE_SENSOR_FAULT | Correct rule fired | VAE alone | VAE AUROC |", "|---|---|---|---|---|---|"]
    for kind, v in sf.items():
        lines.append(f"| {kind} | {v['detected_any_pct']:.1f}% | {v['possible_fault_pct']:.1f}% | {v['right_rule_pct']:.1f}% | {v['vae_only_pct']:.1f}% | {v['vae_auroc']:.3f} |")
    lines += ["", m["synthetic_note"],
              "A high score means 'unusual pattern', not proven hardware damage. Thresholds come from validation data only."]
    with open(os.path.join(out, "VAE_RESULTS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    main()
