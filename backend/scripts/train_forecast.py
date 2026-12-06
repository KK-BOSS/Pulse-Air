"""Train and compare AQI forecasting models on CPCB Anand Vihar hourly data.

    python scripts/train_forecast.py --db-dir ..\\Database      (run from the backend folder)

Models: persistence baseline, Ridge regression, Random Forest, XGBoost, CNN-GRU. Same chronological split for all
(train 2020-23, validation 2024, test 2025-26); metrics MAE, RMSE and R2 on train, validation and test, for the
AQI proxy at +1, +3 and +6 hours. Writes ml/artifacts/forecast_cnngru.pt + forecast_config.json and
reports/forecast/{metrics.json,FORECAST_RESULTS.md,*.png}.
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from ml.correlation import analyse                                           # noqa: E402
from ml.fault_data import SPLITS, Scaler, load_station, save_json             # noqa: E402
from ml.fault_detector import ARTIFACT_DIR                                    # noqa: E402
from ml.forecast_data import HORIZONS, aqi_proxy, flat_features, make_samples, metrics  # noqa: E402
from ml.forecast_models import CNNGRU, fit, predict                           # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-dir", default=os.path.join("..", "Database"))
    ap.add_argument("--site", type=int, default=301)
    ap.add_argument("--epochs", type=int, default=80)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=os.path.join("reports", "forecast"))
    args = ap.parse_args()
    t0 = time.time()
    np.random.seed(args.seed)

    print("1/5 data and correlation-based parameter choice ...")
    data_all = load_station(args.db_dir, args.site, include_extra=True)
    features = analyse(data_all)["selected"]
    data = data_all[features]
    print(f"    parameters: {features}; horizons +{', +'.join(map(str, HORIZONS))} h")
    S = {}
    for name, (a, b) in SPLITS.items():
        S[name] = make_samples(data, features, a, b)
        print(f"    {name}: {len(S[name][0])} samples")
    scaler = Scaler(features).fit(S["train"][0])
    Z = {k: scaler.transform(v[0]) for k, v in S.items()}
    Y = {k: v[2] for k, v in S.items()}
    ymean, ystd = Y["train"].mean(0), Y["train"].std(0)

    # persistence: the AQI proxy of the last input hour, repeated for every horizon
    def persistence(k):
        last = data_all.loc[:, ["pm25", "pm10", "no2", "co"]]
        proxy = aqi_proxy(last)
        return np.repeat(proxy.reindex(S[k][3]).to_numpy()[:, None], len(HORIZONS), axis=1)

    preds = {k: {} for k in S}
    P0 = {k: persistence(k) for k in S}                       # (N, 3) the last hour's AQI proxy, repeated
    for k in S:
        preds[k]["Persistence"] = P0[k]
    # Models learn the CHANGE from the current AQI proxy (delta), and the current proxy is also an input.
    D = {k: Y[k] - P0[k] for k in S}
    dmean, dstd = D["train"].mean(0), D["train"].std(0)

    print("2/5 Ridge, Random Forest, XGBoost ...")
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import Ridge
    import xgboost as xgb
    F = {k: np.concatenate([flat_features(Z[k], S[k][1]), P0[k][:, :1] / 100.0], axis=1) for k in S}
    ridge = Ridge(alpha=10.0).fit(F["train"], D["train"])
    rf = RandomForestRegressor(n_estimators=200, max_depth=16, min_samples_leaf=5, n_jobs=-1, random_state=args.seed).fit(F["train"], D["train"])
    xg = [xgb.XGBRegressor(n_estimators=400, max_depth=5, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                           n_jobs=-1, random_state=args.seed).fit(F["train"], D["train"][:, j]) for j in range(len(HORIZONS))]
    for k in S:
        preds[k]["Ridge"] = P0[k] + ridge.predict(F[k])
        preds[k]["Random Forest"] = P0[k] + rf.predict(F[k])
        preds[k]["XGBoost"] = P0[k] + np.stack([m.predict(F[k]) for m in xg], axis=1)

    print("3/5 CNN-GRU ...")
    def seq(k):
        p = np.broadcast_to(P0[k][:, :1, None] / 100.0, (len(Z[k]), Z[k].shape[1], 1))   # current AQI proxy as an extra channel
        return np.concatenate([Z[k], S[k][1], p], axis=2)
    model = CNNGRU(seq("train").shape[2], len(HORIZONS))
    hist = fit(model, seq("train"), (D["train"] - dmean) / dstd, seq("val"), (D["val"] - dmean) / dstd, epochs=args.epochs, seed=args.seed)
    for k in S:
        preds[k]["CNN-GRU"] = P0[k] + predict(model, seq(k)) * dstd + dmean

    print("4/5 metrics ...")
    names = ["Persistence", "Ridge", "Random Forest", "XGBoost", "CNN-GRU"]
    results = {n: {} for n in names}
    for n in names:
        for k in S:
            per = {f"+{h}h": metrics(Y[k][:, j], preds[k][n][:, j]) for j, h in enumerate(HORIZONS)}
            per["average"] = {m: float(np.mean([per[f"+{h}h"][m] for h in HORIZONS])) for m in ("mae", "rmse", "r2")}
            results[n][k] = per
    best = min(names, key=lambda n: results[n]["val"]["average"]["mae"])
    n_test = len(Y["test"])
    sl = slice(max(0, n_test - 24 * 21), n_test)            # last ~3 weeks of the test set, for the chart
    series = {"time": [t.strftime("%Y-%m-%dT%H:%M:%S") for t in S["test"][3][sl]], "actual_1h": Y["test"][sl, 0].round(1).tolist(),
              "cnn_gru_1h": preds["test"]["CNN-GRU"][sl, 0].round(1).tolist(),
              "best_1h": preds["test"][best][sl, 0].round(1).tolist(), "best_name": best,
              "note": "time = the hour the forecast was made; values are the AQI proxy one hour later"}
    out = {"features": features, "horizons_h": list(HORIZONS), "samples": {k: int(len(Y[k])) for k in S}, "results": results,
           "best_on_validation": best, "test_series": series, "epochs": len(hist), "runtime_s": round(time.time() - t0, 1),
           "target": "hourly AQI proxy (max CPCB sub-index of PM2.5, PM10, NO2, CO); not the official 24 h AQI",
           "splits": SPLITS}
    os.makedirs(args.out, exist_ok=True)
    save_json(os.path.join(args.out, "metrics.json"), out)

    torch.save(model.state_dict(), os.path.join(ARTIFACT_DIR, "forecast_cnngru.pt"))
    save_json(os.path.join(ARTIFACT_DIR, "forecast_config.json"),
              {"features": features, "scaler": scaler.to_dict(), "horizons_h": list(HORIZONS), "y_mean": dmean.tolist(),
               "y_std": dstd.tolist(), "predicts": "change from the current hour's AQI proxy (delta); add it back", "n_in": seq("train").shape[2], "persistence_channel": True, "window_hours": 24, "trained_on": "CPCB Anand Vihar hourly data (real station data)",
               "target": out["target"]})

    print("5/5 report ...")
    report(args.out, out, hist, S, preds, Y)
    print(f"Done in {out['runtime_s']} s. Best on validation: {best}. Report: {os.path.join(args.out, 'FORECAST_RESULTS.md')}")


def report(out_dir, o, hist, S, preds, Y):
    names = list(o["results"])
    L = ["# AQI forecasting - model comparison", "",
         f"Station: CPCB Anand Vihar (real data). Input: last 24 h of {', '.join(o['features'])} + hour of day. "
         f"Target: {o['target']}.",
         f"Samples: train {o['samples']['train']}, validation {o['samples']['val']}, test {o['samples']['test']} (chronological 2020-23 / 2024 / 2025-26).", ""]
    for split in ("train", "val", "test"):
        L += [f"## {split.capitalize()} set - average over +1h, +3h, +6h", "", "| Model | MAE | RMSE | R2 |", "|---|---|---|---|"]
        for n in names:
            a = o["results"][n][split]["average"]
            L.append(f"| {n} | {a['mae']:.1f} | {a['rmse']:.1f} | {a['r2']:.3f} |")
        L.append("")
    L += ["## Test set per horizon (MAE / RMSE / R2)", "", "| Model | " + " | ".join(f"+{h}h" for h in o["horizons_h"]) + " |", "|---|" + "---|" * len(o["horizons_h"])]
    for n in names:
        L.append(f"| {n} | " + " | ".join("{mae:.1f} / {rmse:.1f} / {r2:.2f}".format(**o["results"][n]["test"][f"+{h}h"]) for h in o["horizons_h"]) + " |")
    L += ["", f"Best on validation (average MAE): **{o['best_on_validation']}**. Test data was not used for any choice.",
          "AQI units are index points (0-500 scale)."]
    open(os.path.join(out_dir, "FORECAST_RESULTS.md"), "w", encoding="utf-8").write("\n".join(L))
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        s = o["test_series"]
        fig, ax = plt.subplots(1, 2, figsize=(12, 3.8))
        ax[0].plot(s["actual_1h"], label="actual", lw=1.2); ax[0].plot(s["cnn_gru_1h"], label="CNN-GRU", lw=1)
        ax[0].set(title="Test set, +1 h (last 3 weeks)", ylabel="AQI proxy"); ax[0].legend()
        ax[1].plot([h["train_loss"] for h in hist], label="train"); ax[1].plot([h["val_loss"] for h in hist], label="validation")
        ax[1].set(title="CNN-GRU training loss", xlabel="epoch"); ax[1].legend()
        fig.tight_layout(); fig.savefig(os.path.join(out_dir, "forecast.png"), dpi=130)
    except Exception as exc:
        print("    (plot skipped:", exc, ")")


if __name__ == "__main__":
    main()
