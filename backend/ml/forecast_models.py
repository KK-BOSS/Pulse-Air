"""CNN-GRU forecaster (PyTorch, written here) and a small training loop.

Conv1d layers pick up short local patterns in the last 24 hours; the GRU follows how they evolve; a linear layer
outputs the AQI proxy for each horizon at once. Inputs are scaled parameters + hour-of-day; targets are
standardised with the training mean/std.
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn


class CNNGRU(nn.Module):
    def __init__(self, n_in: int, n_out: int = 3, conv: int = 32, hidden: int = 64, dropout: float = 0.1):
        super().__init__()
        self.cnn = nn.Sequential(nn.Conv1d(n_in, conv, 3, padding=1), nn.ReLU(),
                                 nn.Conv1d(conv, conv, 3, padding=1), nn.ReLU())
        self.gru = nn.GRU(conv, hidden, batch_first=True)
        self.head = nn.Sequential(nn.Dropout(dropout), nn.Linear(hidden, 32), nn.ReLU(), nn.Linear(32, n_out))

    def forward(self, x):                       # x: (batch, hours, n_in)
        h = self.cnn(x.transpose(1, 2)).transpose(1, 2)
        _, last = self.gru(h)
        return self.head(last[-1])


def fit(model, Xtr, ytr, Xva, yva, epochs=80, lr=2e-3, batch=128, patience=10, seed=0, log=print):
    torch.manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-5)
    xt, yt = torch.tensor(Xtr, dtype=torch.float32), torch.tensor(ytr, dtype=torch.float32)
    xv, yv = torch.tensor(Xva, dtype=torch.float32), torch.tensor(yva, dtype=torch.float32)
    best, state, bad, hist = float("inf"), None, 0, []
    for ep in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(len(xt))
        tot = 0.0
        for i in range(0, len(xt), batch):
            idx = perm[i:i + batch]
            loss = nn.functional.smooth_l1_loss(model(xt[idx]), yt[idx])
            opt.zero_grad(); loss.backward(); opt.step()
            tot += loss.item() * len(idx)
        model.eval()
        with torch.no_grad():
            vl = nn.functional.smooth_l1_loss(model(xv), yv).item()
        hist.append({"epoch": ep, "train_loss": tot / len(xt), "val_loss": vl})
        if ep == 1 or ep % 10 == 0:
            log(f"epoch {ep:3d}  train {tot / len(xt):.4f}  val {vl:.4f}")
        if vl < best - 1e-5:
            best, bad, state = vl, 0, {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= patience:
                log(f"early stop at epoch {ep}")
                break
    model.load_state_dict(state)
    model.eval()
    return hist


@torch.no_grad()
def predict(model, X):
    model.eval()
    return model(torch.tensor(np.asarray(X), dtype=torch.float32)).numpy()
