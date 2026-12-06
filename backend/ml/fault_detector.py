"""Fault detector = scaler + VAE + thresholds + rules. Used by the training script and by the API."""
from __future__ import annotations

import json
import os

import numpy as np
import torch

from . import fault_rules as rules
from .fault_data import Scaler
from .vae_model import VAE, scores, window_scores

ARTIFACT_DIR = os.path.join(os.path.dirname(__file__), "artifacts")
STATUS_NORMAL, STATUS_ANOMALY = "NORMAL", "ANOMALY_DETECTED"
STATUS_FAULT, STATUS_INSUFFICIENT = "POSSIBLE_SENSOR_FAULT", "INSUFFICIENT_DATA"
SEVERITY_STEPS = ((4.0, "CRITICAL"), (2.5, "HIGH"), (1.5, "MEDIUM"), (1.0, "LOW"))   # score / threshold


def severity_from_ratio(ratio: float):
    for limit, name in SEVERITY_STEPS:
        if ratio >= limit:
            return name
    return None


class FaultDetector:
    def __init__(self, model: VAE, scaler: Scaler, cfg: dict):
        self.model, self.scaler, self.cfg = model, scaler, cfg
        self.features = scaler.features
        self.threshold = cfg["threshold"]
        self.sigma_jump = np.array(cfg["sigma_jump"])
        self.sigma_res = np.array(cfg["sigma_res"])

    @classmethod
    def load(cls, directory: str = ARTIFACT_DIR):
        with open(os.path.join(directory, "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        scaler = Scaler.from_dict(cfg["scaler"])
        m = cfg["model"]
        model = VAE(m["n_hours"], m["n_features"], m["latent"], m["hidden"])
        model.load_state_dict(torch.load(os.path.join(directory, "vae.pt"), map_location="cpu"))
        model.eval()
        return cls(model, scaler, cfg)

    def analyse_batch(self, X_raw: np.ndarray):
        """Analyse windows (N, 24, F) in raw units. Returns one result dict per window."""
        Z = self.scaler.transform(X_raw)
        sc, recon = window_scores(self.model, Z, self.cfg["feature_scale"])
        resid = Z - recon
        results = []
        for i in range(len(Z)):
            feat = ((Z[i] - recon[i]) ** 2).mean(0) / np.asarray(self.cfg["feature_scale"])
            results.append(self._decide(X_raw[i], Z[i], resid[i], float(sc[i]), feat))
        return results

    def analyse_window(self, X_raw: np.ndarray):
        """One window in raw units, shape (n_hours, F); may be incomplete -> INSUFFICIENT_DATA."""
        if X_raw is None or X_raw.shape[0] < 24 or np.isnan(X_raw[-24:]).any():
            have = 0 if X_raw is None else int((~np.isnan(X_raw).any(axis=1)).sum())
            return {"status": STATUS_INSUFFICIENT, "severity": None, "score": None, "threshold": self.threshold,
                    "findings": [], "reason": f"Only {have} complete hourly readings; 24 consecutive hours are needed."}
        return self.analyse_batch(X_raw[-24:][None])[0]

    def _decide(self, raw, z, resid, score, feat_err):
        r = self.cfg["rules"]
        findings = rules.check_stuck(raw, self.features, r["stuck_hours"])
        findings += rules.check_spike(z, self.features, self.sigma_jump, r["spike_k"])
        findings += rules.check_drift(resid, self.features, self.sigma_res, r["drift_c"])
        ratio = score / self.threshold
        vae_sev = severity_from_ratio(ratio)
        worst = self.features[int(np.argmax(feat_err))]
        if findings:
            status = STATUS_FAULT
            rule_sev = "HIGH" if any(f["type"] == "stuck" and f.get("hours", 0) >= 12 for f in findings) else "MEDIUM"
            order = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
            severity = max([rule_sev] + ([vae_sev] if vae_sev else []), key=order.index)
        elif vae_sev:
            status, severity = STATUS_ANOMALY, vae_sev
        else:
            status, severity = STATUS_NORMAL, None
        return {"status": status, "severity": severity, "score": score, "threshold": self.threshold,
                "score_ratio": ratio, "most_unusual_parameter": worst, "findings": findings,
                "reason": self._reason(status, findings, ratio, worst)}

    @staticmethod
    def _reason(status, findings, ratio, worst):
        if status == STATUS_FAULT:
            return ("Possible sensor fault: " + "; ".join(f["detail"] for f in findings) +
                    ". This is a statistical indication only, not proof of hardware damage.")
        if status == STATUS_ANOMALY:
            return (f"The last 24 hours look {ratio:.1f}x more unusual than the normal limit (most unusual: {worst}). "
                    "No specific sensor-fault pattern was found, so this may be a real pollution event or an unknown fault.")
        return "The last 24 hours look normal."
