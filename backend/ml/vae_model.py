"""Variational auto-encoder for 24-hour windows of sensor readings (PyTorch, written here, no black box).

A window (24 hours x F parameters, scaled) is squeezed into a small latent vector and rebuilt.
Trained only on past, mostly-normal data, the VAE rebuilds ordinary behaviour well and rebuilds
unusual behaviour badly; the reconstruction error is the anomaly score.
Loss = reconstruction MSE (summed over the window) + BETA * KL(q(z|x) || N(0, I)).
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn

BETA = 0.2


class VAE(nn.Module):
    def __init__(self, n_hours: int = 24, n_features: int = 5, latent: int = 8, hidden: int = 64):
        super().__init__()
        self.n_hours, self.n_features, self.latent = n_hours, n_features, latent
        d = n_hours * n_features
        self.enc = nn.Sequential(nn.Linear(d, hidden), nn.ReLU(), nn.Linear(hidden, hidden // 2), nn.ReLU())
        self.mu = nn.Linear(hidden // 2, latent)
        self.logvar = nn.Linear(hidden // 2, latent)
        self.dec = nn.Sequential(nn.Linear(latent, hidden // 2), nn.ReLU(), nn.Linear(hidden // 2, hidden),
                                 nn.ReLU(), nn.Linear(hidden, d))

    def encode(self, x):
        h = self.enc(x.flatten(1))
        return self.mu(h), self.logvar(h).clamp(-10, 6)

    def forward(self, x):
        mu, logvar = self.encode(x)
        z = mu + torch.randn_like(mu) * torch.exp(0.5 * logvar) if self.training else mu
        return self.dec(z).view_as(x), mu, logvar


def loss_fn(x, recon, mu, logvar, beta: float = BETA):
    rec = ((recon - x) ** 2).flatten(1).sum(1)
    kl = -0.5 * (1 + logvar - mu ** 2 - logvar.exp()).sum(1)
    return (rec + beta * kl).mean(), rec.mean().item(), kl.mean().item()


def train(model, X_train, X_val, epochs=80, lr=1e-3, batch=128, patience=10, seed=0, log=print):
    """Plain training loop with early stopping on validation loss. Returns the history."""
    torch.manual_seed(seed)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    xt = torch.tensor(X_train, dtype=torch.float32)
    xv = torch.tensor(X_val, dtype=torch.float32)
    best, best_state, bad, history = float("inf"), None, 0, []
    for epoch in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(len(xt))
        total = 0.0
        for i in range(0, len(xt), batch):
            x = xt[perm[i:i + batch]]
            recon, mu, logvar = model(x)
            loss, _, _ = loss_fn(x, recon, mu, logvar)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(x)
        model.eval()
        with torch.no_grad():
            vr, vmu, vlv = model(xv)
            vloss, vrec, vkl = loss_fn(xv, vr, vmu, vlv)
        history.append({"epoch": epoch, "train_loss": total / len(xt), "val_loss": vloss.item(),
                        "val_recon": vrec, "val_kl": vkl})
        if epoch == 1 or epoch % 10 == 0:
            log(f"epoch {epoch:3d}  train {total / len(xt):8.3f}  val {vloss.item():8.3f}  (recon {vrec:.3f}, kl {vkl:.3f})")
        if vloss.item() < best - 1e-4:
            best, bad = vloss.item(), 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= patience:
                log(f"early stop at epoch {epoch}")
                break
    model.load_state_dict(best_state)
    model.eval()
    return history


@torch.no_grad()
def scores(model, X, per_feature: bool = False):
    """Anomaly score of each window = mean squared reconstruction error (deterministic, uses mu)."""
    model.eval()
    x = torch.tensor(np.asarray(X), dtype=torch.float32)
    recon, _, _ = model(x)
    err = ((recon - x) ** 2)
    if per_feature:
        return err.mean(1).numpy(), recon.numpy()          # (N, F) error per parameter
    return err.flatten(1).mean(1).numpy(), recon.numpy()


@torch.no_grad()
def window_scores(model, X, feature_scale):
    """Anomaly score used for decisions: the worst parameter's reconstruction error, each parameter
    divided by its typical (median, training) error, so a fault in ONE parameter is not diluted by the others.
    Returns (score per window, reconstruction)."""
    err, recon = scores(model, X, per_feature=True)
    return (err / np.asarray(feature_scale)).max(1), recon
