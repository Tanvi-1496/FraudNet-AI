"""Heterogeneous GraphSAGE and GAT node classifiers.

Instead of ``torch_geometric.nn.to_hetero`` the heterogeneous layer is written out
explicitly: one convolution per relation, messages summed per destination type
(``HeteroConv``-style), followed by a residual connection and LayerNorm. Writing it out
keeps the GAT attention coefficients of every relation accessible for explanations.

* **GraphSAGE** (Hamilton et al., 2017) – inductive mean aggregation. New accounts can be
  scored without retraining, which matters because new accounts arrive daily.
* **GAT** (Veličković et al., 2018) – learns how much each neighbour matters. The attention
  weights are surfaced to analysts as "which neighbours influenced this score".
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn
from torch_geometric.nn import GATConv, SAGEConv


def _key(et: tuple[str, str, str]) -> str:
    return "__".join(et)


class HeteroGNN(nn.Module):
    def __init__(
        self,
        in_dims: dict[str, int],
        edge_types: list[tuple[str, str, str]],
        hidden: int = 64,
        num_layers: int = 2,
        conv: str = "sage",
        heads: int = 4,
        dropout: float = 0.3,
    ):
        super().__init__()
        if conv not in {"sage", "gat"}:
            raise ValueError("conv must be 'sage' or 'gat'")
        self.conv_type, self.dropout, self.edge_types = conv, dropout, list(edge_types)
        self.encoders = nn.ModuleDict({nt: nn.Linear(d, hidden) for nt, d in in_dims.items()})
        self.layers = nn.ModuleList()
        self.norms = nn.ModuleList()
        for _ in range(num_layers):
            convs = {}
            for et in self.edge_types:
                if conv == "sage":
                    convs[_key(et)] = SAGEConv((hidden, hidden), hidden, aggr="mean")
                else:
                    convs[_key(et)] = GATConv((hidden, hidden), hidden // heads, heads=heads, add_self_loops=False, dropout=0.1)
            self.layers.append(nn.ModuleDict(convs))
            self.norms.append(nn.ModuleDict({nt: nn.LayerNorm(hidden) for nt in in_dims}))
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.ReLU(), nn.Dropout(dropout), nn.Linear(hidden, 1))

    def forward(self, x_dict, edge_index_dict, return_attention: bool = False):
        h = {nt: F.relu(self.encoders[nt](x)) for nt, x in x_dict.items()}
        attention = {}
        for li, (convs, norms) in enumerate(zip(self.layers, self.norms, strict=False)):
            out = {nt: torch.zeros_like(v) for nt, v in h.items()}
            count = {nt: 0 for nt in h}
            for et in self.edge_types:
                ei = edge_index_dict.get(et)
                if ei is None or ei.numel() == 0:
                    continue
                s, _, d = et
                conv = convs[_key(et)]
                if self.conv_type == "gat" and return_attention and li == len(self.layers) - 1:
                    o, (ei_att, alpha) = conv((h[s], h[d]), ei, return_attention_weights=True)
                    attention[et] = (ei_att.detach(), alpha.detach().mean(dim=1))
                else:
                    o = conv((h[s], h[d]), ei)
                out[d] = out[d] + o
                count[d] += 1
            new_h = {}
            for nt, v in h.items():
                agg = out[nt] / max(count[nt], 1)
                new_h[nt] = F.dropout(F.relu(norms[nt](agg + v)), p=self.dropout, training=self.training)
            h = new_h
        logits = self.head(h["account"]).squeeze(-1)
        return (logits, attention) if return_attention else logits


class FocalLoss(nn.Module):
    """Binary focal loss (Lin et al., 2017) with a class-balancing alpha.

    ``(1 - p_t)^gamma`` down-weights the many easy legitimate accounts so training
    focuses on hard, ambiguous cases — useful when fraud is a small minority class.
    """

    def __init__(self, alpha: float = 0.75, gamma: float = 2.0):
        super().__init__()
        self.alpha, self.gamma = alpha, gamma

    def forward(self, logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
        bce = F.binary_cross_entropy_with_logits(logits, target, reduction="none")
        p = torch.sigmoid(logits)
        p_t = p * target + (1 - p) * (1 - target)
        a_t = self.alpha * target + (1 - self.alpha) * (1 - target)
        return (a_t * (1 - p_t) ** self.gamma * bce).mean()
