"""Small temporal transformer for site classification (docs/dl_plan.md, task D5).

Per month, a small CNN encodes the 8 normalised channels plus the 2 validity masks of a chip into one month
token. A transformer encoder runs over the month tokens with a learned month-position embedding and a
month-of-year embedding. Months with no valid pixel at all (no Sentinel-2 and no Sentinel-1) are excluded by
a key-padding mask; they are never interpolated and never encoded. A learned CLS token is always present, so
a site with no valid month still produces a finite output. The head reads the CLS token concatenated with the
masked mean of the valid month tokens.

Inputs are imagery only (observed Sentinel values); no registry field enters the model (circularity guard).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import torch
from torch import nn

N_DATA_CHANNELS = 8
N_MASK_CHANNELS = 2


@dataclass(frozen=True)
class ModelConfig:
    n_months: int = 118
    first_month_of_year: int = 0  # 0 = January of the first month in the cache
    in_channels: int = N_DATA_CHANNELS + N_MASK_CHANNELS
    widths: tuple[int, ...] = (24, 32, 48, 64)
    d_model: int = 64
    n_heads: int = 4
    n_layers: int = 2
    ff_dim: int = 128
    dropout: float = 0.1
    n_classes: int = 3

    def to_dict(self) -> dict:
        return asdict(self)


class MonthEncoder(nn.Module):
    """(M, C, H, W) month images to (M, d_model) tokens; first conv keeps resolution, the rest stride 2."""

    def __init__(self, cfg: ModelConfig):
        super().__init__()
        layers: list[nn.Module] = []
        c_in = cfg.in_channels
        for i, w in enumerate(cfg.widths):
            layers += [
                nn.Conv2d(c_in, w, 3, stride=1 if i == 0 else 2, padding=1),
                nn.GroupNorm(4, w),
                nn.GELU(),
            ]
            c_in = w
        self.conv = nn.Sequential(*layers)
        self.proj = nn.Linear(2 * c_in, cfg.d_model)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.conv(x)
        pooled = torch.cat([h.mean(dim=(-2, -1)), h.amax(dim=(-2, -1))], dim=-1)
        return self.proj(pooled)


class SiteTransformer(nn.Module):
    """Site classifier over a monthly image stack.

    forward(x, valid): x (B, T, C, H, W) with C = 8 data + 2 mask channels, valid (B, T) bool, True where the
    month has at least one valid pixel. Returns logits (B, n_classes).
    """

    def __init__(self, cfg: ModelConfig = ModelConfig()):
        super().__init__()
        self.cfg = cfg
        d = cfg.d_model
        self.month_encoder = MonthEncoder(cfg)
        self.pos = nn.Parameter(torch.zeros(1, cfg.n_months, d))
        self.moy = nn.Embedding(12, d)
        self.cls = nn.Parameter(torch.zeros(1, 1, d))
        nn.init.trunc_normal_(self.pos, std=0.02)
        nn.init.trunc_normal_(self.cls, std=0.02)
        layer = nn.TransformerEncoderLayer(
            d, cfg.n_heads, cfg.ff_dim, cfg.dropout, activation="gelu", batch_first=True, norm_first=True
        )
        self.encoder = nn.TransformerEncoder(layer, cfg.n_layers, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(d)
        self.head = nn.Sequential(nn.Dropout(cfg.dropout), nn.Linear(2 * d, cfg.n_classes))
        self.register_buffer(
            "month_of_year",
            (torch.arange(cfg.n_months) + cfg.first_month_of_year) % 12,
            persistent=False,
        )

    def forward(self, x: torch.Tensor, valid: torch.Tensor) -> torch.Tensor:
        b, t = x.shape[:2]
        d = self.cfg.d_model
        valid = valid.bool()
        tokens = x.new_zeros(b, t, d)
        if valid.any():
            # encode valid months only; missing months stay zero and are masked out below
            tokens[valid] = self.month_encoder(x[valid])
        tokens = tokens + self.pos[:, :t] + self.moy(self.month_of_year[:t])[None]
        seq = torch.cat([self.cls.expand(b, -1, -1), tokens], dim=1)
        pad = torch.cat([valid.new_zeros(b, 1), ~valid], dim=1)  # True = ignore; CLS never ignored
        h = self.norm(self.encoder(seq, src_key_padding_mask=pad))
        w = valid.unsqueeze(-1).to(h.dtype)
        mean = (h[:, 1:] * w).sum(1) / w.sum(1).clamp(min=1.0)
        return self.head(torch.cat([h[:, 0], mean], dim=-1))


def count_parameters(model: nn.Module) -> int:
    return sum(p.numel() for p in model.parameters() if p.requires_grad)
