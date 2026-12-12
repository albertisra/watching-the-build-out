"""Masked month reconstruction pretraining for the SiteTransformer encoder (docs/dl_plan.md, task D6).

Objective. For each site, a random share of the *valid* months (months with at least one valid pixel) is
hidden: the month encoder never sees them, a learned mask token takes their place in the temporal transformer,
and a small decoder reconstructs their normalised pixel values (8 channels, full 32 x 32 resolution) from the
transformer output. Optionally, in some visible months one sensor group (Sentinel-2 or Sentinel-1) is dropped
from the input (values and its validity channel set to 0) and must be reconstructed as well. The loss is the
mean squared error over hidden or dropped pixels that are *valid* in the observed data; missing pixels and
missing months never enter the loss and are never selected for hiding (nothing is interpolated).

The backbone is an unchanged `bo.dl.model.SiteTransformer`, so its state dict (all keys except ``head.*``)
loads directly into the classifier used in D5 (`encoder_state`, `load_pretrained`).

Leakage guards. Pretraining uses no label and no registry field. Within each CV split it sees only the sites
of that split's training folds (`pretrain_split` refuses fold 0 rows and rows of the validation fold), and the
normalisation statistics come from those same sites. Fold 0 never reaches this module: data come from
`bo.dl.train.load_dev`, which drops fold 0 before any array is subset.

Outputs: checkpoints `data/checkpoints/dl/d6_pretrain_split{k}.pt` (encoder state plus normalisation stats),
loss curves `data/processed/dl/d6_parts/pretrain_split{k}.csv`.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

from bo import paths
from bo.dl.data import CACHE_DIR, channel_stats
from bo.dl.model import N_DATA_CHANNELS, ModelConfig, SiteTransformer

CKPT_DIR = paths.CHECKPOINTS / "dl"
PARTS_DIR = CACHE_DIR / "d6_parts"
S2_SLICE, S1_SLICE = slice(0, 6), slice(6, 8)


@dataclass(frozen=True)
class PretrainConfig:
    mask_ratio: float = 0.4  # share of valid months hidden per site and step
    sensor_drop: float = 0.15  # probability that a visible month loses one sensor group
    epochs: int = 30
    monitor_every: int = 5  # epochs between monitoring passes (and the last epoch)
    batch_size: int = 16
    lr: float = 1e-3
    weight_decay: float = 0.05
    warmup_epochs: int = 3
    grad_clip: float = 1.0
    seed: int = paths.SEED
    clip: float | None = None  # D6b: clip normalised values to +-clip sd; None (D6) leaves them unclipped
    s1_in_loss: bool = True  # D6b ablation: False scores Sentinel-2 pixels only


# ------------------------------------------------------------------------------------------- masking


def choose_hidden_months(valid: np.ndarray, ratio: float, rng: np.random.Generator) -> np.ndarray:
    """Boolean (T,) of hidden months, drawn from valid months only. At least one month stays visible and,
    if there are two or more valid months, at least one is hidden."""
    valid = np.asarray(valid, dtype=bool)
    hidden = np.zeros_like(valid)
    vidx = np.flatnonzero(valid)
    if len(vidx) < 2:
        return hidden
    n_hide = int(np.clip(round(ratio * len(vidx)), 1, len(vidx) - 1))
    hidden[rng.choice(vidx, size=n_hide, replace=False)] = True
    return hidden


def choose_sensor_drops(mask_month_valid: np.ndarray, hidden: np.ndarray, p: float,
                        rng: np.random.Generator) -> np.ndarray:
    """Boolean (T, 2) of dropped sensor groups (0 = S2, 1 = S1) in visible months. A group is dropped only if
    it has valid pixels and the other group does too, so a month never becomes empty by dropping."""
    t = len(hidden)
    drop = np.zeros((t, 2), dtype=bool)
    if p <= 0:
        return drop
    both = mask_month_valid.all(axis=1) & ~hidden
    pick = both & (rng.random(t) < p)
    which = rng.integers(2, size=t)
    drop[pick, which[pick]] = True
    return drop


class PretrainDataset(Dataset):
    """Rows of the float16 cache to (input, target, pixel weights, valid, hidden).

    input (T, 10, H, W): normalised values plus validity masks, hidden months zeroed, dropped groups zeroed
        (values and their validity channel).
    target (T, 8, H, W): normalised observed values (0 where missing).
    pix (T, 8, H, W) bool: True where a value is both observed-valid and hidden/dropped, i.e. scored.
    valid (T,) bool: month has at least one valid pixel in the observed data.
    hidden (T,) bool: month hidden from the encoder (subset of valid).
    """

    def __init__(self, x, mask, idx, mean, std, cfg: PretrainConfig, augment=True, fixed_seed: int | None = None):
        self.x, self.mask, self.idx = x, mask, np.asarray(idx)
        self.mean = mean.astype(np.float32)[:, None, None]
        self.std = std.astype(np.float32)[:, None, None]
        self.cfg, self.augment, self.fixed_seed = cfg, augment, fixed_seed
        self.epoch = 0

    def __len__(self) -> int:
        return len(self.idx)

    def __getitem__(self, i):
        r = int(self.idx[i])
        seed = (self.cfg.seed, self.epoch, r) if self.fixed_seed is None else (self.fixed_seed, r)
        rng = np.random.default_rng(seed)
        return make_pretrain_item(self.x[r], self.mask[r], self.mean, self.std, self.cfg, rng, self.augment)


def make_pretrain_item(xr, mr, mean, std, cfg: PretrainConfig, rng, augment=True):
    """One site (T, 8, H, W) float16 and (T, 2, H, W) uint8 to the tensors of `PretrainDataset`."""
    xi = (xr.astype(np.float32) - mean) / std
    if cfg.clip is not None:
        np.clip(xi, -cfg.clip, cfg.clip, out=xi)
    m = mr.astype(np.float32)
    xi[:, S2_SLICE] *= m[:, 0:1]
    xi[:, S1_SLICE] *= m[:, 1:2]
    if augment:
        k = int(rng.integers(4))
        flip = rng.random() < 0.5
        xi, m = np.rot90(xi, k, axes=(-2, -1)), np.rot90(m, k, axes=(-2, -1))
        if flip:
            xi, m = xi[..., ::-1], m[..., ::-1]
        xi, m = np.ascontiguousarray(xi), np.ascontiguousarray(m)
    group_valid = m.reshape(m.shape[0], 2, -1).max(axis=2) > 0  # (T, 2)
    valid = group_valid.any(axis=1)
    hidden = choose_hidden_months(valid, cfg.mask_ratio, rng)
    drop = choose_sensor_drops(group_valid, hidden, cfg.sensor_drop, rng)
    # pixel weights: observed-valid AND (hidden month OR dropped group)
    sel = np.zeros((m.shape[0], 2), dtype=bool)
    sel[hidden] = True
    sel |= drop
    pix2 = (m > 0) & sel[:, :, None, None]  # (T, 2, H, W)
    pix = np.concatenate([np.repeat(pix2[:, 0:1], 6, axis=1), np.repeat(pix2[:, 1:2], 2, axis=1)], axis=1)
    if not cfg.s1_in_loss:
        pix[:, S1_SLICE] = False
    target = xi.copy()
    inp = np.concatenate([xi, m], axis=1)
    inp[hidden] = 0.0
    for g, (sl, mc) in enumerate(((S2_SLICE, 8), (S1_SLICE, 9))):
        rows = drop[:, g]
        inp[rows, sl] = 0.0
        inp[rows, mc] = 0.0
    return (torch.from_numpy(inp), torch.from_numpy(target), torch.from_numpy(pix),
            torch.from_numpy(valid), torch.from_numpy(hidden))


# --------------------------------------------------------------------------------------------- model


class MonthDecoder(nn.Module):
    """(M, d) month tokens to (M, 8, 32, 32) reconstructions."""

    def __init__(self, d: int, hw: int = 32, out_channels: int = N_DATA_CHANNELS):
        super().__init__()
        if hw % 8:
            raise ValueError("decoder expects a chip size divisible by 8")
        self.s0 = hw // 8
        self.fc = nn.Linear(d, 64 * self.s0 * self.s0)
        blocks: list[nn.Module] = []
        for c_in, c_out in ((64, 48), (48, 32), (32, 32)):
            blocks += [nn.Upsample(scale_factor=2, mode="nearest"), nn.Conv2d(c_in, c_out, 3, padding=1),
                       nn.GroupNorm(4, c_out), nn.GELU()]
        self.up = nn.Sequential(*blocks)
        self.out = nn.Conv2d(32, out_channels, 1)

    def forward(self, h: torch.Tensor) -> torch.Tensor:
        z = self.fc(h).view(-1, 64, self.s0, self.s0)
        return self.out(self.up(z))


class MaskedPretrainer(nn.Module):
    """SiteTransformer backbone plus a mask token and a month decoder. The backbone's classification head is
    not used here; `encoder_state` returns everything else for transfer."""

    def __init__(self, mcfg: ModelConfig, hw: int = 32):
        super().__init__()
        self.backbone = SiteTransformer(mcfg)
        d = mcfg.d_model
        self.mask_token = nn.Parameter(torch.zeros(1, d))
        nn.init.trunc_normal_(self.mask_token, std=0.02)
        self.decoder = MonthDecoder(d, hw)

    def encode(self, x: torch.Tensor, valid: torch.Tensor, hidden: torch.Tensor) -> torch.Tensor:
        """Month outputs (B, T, d). Missing months are padded out of attention; hidden months enter as the
        mask token and their pixel input is never read."""
        bb = self.backbone
        b, t = x.shape[:2]
        valid, hidden = valid.bool(), hidden.bool()
        seen = valid & ~hidden
        tokens = x.new_zeros(b, t, bb.cfg.d_model)
        if seen.any():
            tokens[seen] = bb.month_encoder(x[seen])
        tokens = torch.where(hidden.unsqueeze(-1), self.mask_token.expand(b, t, -1), tokens)
        tokens = tokens + bb.pos[:, :t] + bb.moy(bb.month_of_year[:t])[None]
        seq = torch.cat([bb.cls.expand(b, -1, -1), tokens], dim=1)
        pad = torch.cat([valid.new_zeros(b, 1), ~valid], dim=1)
        return bb.norm(bb.encoder(seq, src_key_padding_mask=pad))[:, 1:]

    def forward(self, x, valid, hidden, target_months):
        """Reconstructions (M, 8, H, W) for the months selected by the bool (B, T) `target_months`."""
        h = self.encode(x, valid, hidden)
        return self.decoder(h[target_months.bool()])


def masked_recon_loss(pred: torch.Tensor, target: torch.Tensor, pix: torch.Tensor) -> torch.Tensor:
    """Mean squared error over pixels where `pix` is True only; 0 (with gradient) if none is selected."""
    w = pix.to(pred.dtype)
    n = w.sum()
    return ((pred - target) ** 2 * w).sum() / n.clamp(min=1.0)


def encoder_state(model: MaskedPretrainer) -> dict:
    """Backbone weights without the classification head, ready for `load_pretrained`."""
    return {k: v.detach().cpu().clone() for k, v in model.backbone.state_dict().items() if not k.startswith("head.")}


def load_pretrained(model: SiteTransformer, state: dict) -> SiteTransformer:
    """Load a pretrained encoder state into a classifier; every non-head key must match exactly."""
    res = model.load_state_dict(state, strict=False)
    if res.unexpected_keys:
        raise KeyError(f"unexpected keys in pretrained state: {res.unexpected_keys}")
    missing = [k for k in res.missing_keys if not k.startswith("head.")]
    if missing:
        raise KeyError(f"pretrained state lacks encoder keys: {missing}")
    return model


# ------------------------------------------------------------------------------------------ training


def _batch_loss(model, batch, device):
    inp, target, pix, valid, hidden = (b.to(device) for b in batch)
    tm = pix.flatten(2).any(-1)  # (B, T): months with at least one scored pixel
    if not tm.any():
        return None
    pred = model(inp, valid, hidden, tm)
    return masked_recon_loss(pred, target[tm], pix[tm])


def pretrain(x, mask, idx, mcfg: ModelConfig, cfg: PretrainConfig, device, log=None, stats=None):
    """Pretrain on rows `idx` (training sites of one split; in D6b also the pool rows of a combined array).
    Normalisation statistics come from exactly these rows (`stats` = (mean, std) precomputed on the same rows,
    e.g. chunked for a large memory-mapped corpus, PV track). Returns (model, mean, std, history)."""
    from bo.dl.train import seed_everything

    seed_everything(cfg.seed)
    mean, std = channel_stats(x[idx], mask[idx]) if stats is None else stats
    hw = x.shape[-1]
    model = MaskedPretrainer(mcfg, hw).to(device)
    ds = PretrainDataset(x, mask, idx, mean, std, cfg, augment=True)
    g = torch.Generator().manual_seed(cfg.seed)
    dl = DataLoader(ds, batch_size=cfg.batch_size, shuffle=True, generator=g)
    # fixed masks, no augmentation: a monitoring loss on the same training sites (no other site is used)
    dl_mon = DataLoader(PretrainDataset(x, mask, idx, mean, std, cfg, augment=False, fixed_seed=cfg.seed + 1),
                        batch_size=32)
    opt = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
    steps = cfg.epochs * len(dl)
    warm = cfg.warmup_epochs * len(dl)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + np.cos(np.pi * (s - warm) / max(1, steps - warm))))
    history = []
    for ep in range(1, cfg.epochs + 1):
        t0 = time.time()
        model.train()
        ds.epoch = ep
        tot, nb = 0.0, 0
        for batch in dl:
            loss = _batch_loss(model, batch, device)
            if loss is None:
                continue
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), cfg.grad_clip)
            opt.step()
            sched.step()
            tot, nb = tot + loss.item(), nb + 1
        mon_loss = float("nan")
        if ep == 1 or ep % cfg.monitor_every == 0 or ep == cfg.epochs:
            model.eval()
            with torch.no_grad():
                mon = [(_batch_loss(model, b, device), int(b[2].sum())) for b in dl_mon]
            num = sum(float(lv) * n for lv, n in mon if lv is not None)
            den = sum(n for lv, n in mon if lv is not None)
            mon_loss = num / max(den, 1)
        rec = {"epoch": ep, "train_loss": tot / max(nb, 1), "monitor_loss_fixed_mask": mon_loss,
               "lr": opt.param_groups[0]["lr"], "seconds": time.time() - t0}
        history.append(rec)
        if log:
            log(rec)
    return model, mean, std, history


def checkpoint_path(k: int, tag: str = "") -> Path:
    return CKPT_DIR / f"d6_pretrain_split{k}{tag}.pt"


def pretrain_split(x, mask, table: pd.DataFrame, k: int, train_idx: np.ndarray, mcfg: ModelConfig,
                   cfg: PretrainConfig, device, tag: str = "") -> dict:
    """Pretrain for CV split k on its training rows and save the encoder. Refuses fold 0 / test rows and rows
    of validation fold k."""
    folds = table["fold"].to_numpy()[train_idx]
    if (folds == 0).any() or (table["role"].to_numpy()[train_idx] == "test").any():
        raise ValueError("fold 0 rows must never reach pretraining")
    if (folds == k).any():
        raise ValueError(f"pretraining for split {k} must not see validation fold {k}")
    t0 = time.time()

    def log(r):
        print(f"  pretrain split {k} " + " ".join(f"{a}={b:.4g}" if isinstance(b, float) else f"{a}={b}"
                                                 for a, b in r.items()), flush=True)

    model, mean, std, hist = pretrain(x, mask, train_idx, mcfg, cfg, device, log=log)
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    info = {"split": k, "train_folds": sorted({int(f) for f in folds}), "n_sites": len(train_idx),
            "runtime_s": time.time() - t0, "pretrain_config": asdict(cfg), "model_config": mcfg.to_dict(),
            "device": str(device)}
    torch.save({"encoder": encoder_state(model), "mean": mean, "std": std, "info": info}, checkpoint_path(k, tag))
    pd.DataFrame(hist).assign(split=k).to_csv(PARTS_DIR / f"pretrain_split{k}{tag}.csv", index=False)
    return info


def load_checkpoint(k: int, tag: str = "") -> dict:
    return torch.load(checkpoint_path(k, tag), map_location="cpu", weights_only=False)
