"""Relation-aware GraphSAGE with a binary account scoring head."""

from math import log

import torch
from torch import Tensor, nn
from torch_geometric.nn import SAGEConv

DEFAULT_GATE_INIT = 0.10
_DEFAULT_GATE_LOGIT = log(DEFAULT_GATE_INIT / (1.0 - DEFAULT_GATE_INIT))


class _DirectedSAGELayer(nn.Module):
    def __init__(
        self,
        in_channels: int,
        out_channels: int,
        *,
        message_scale: float = 1.0,
        learnable_message_gates: bool = False,
    ) -> None:
        super().__init__()
        self.root = nn.Linear(in_channels, out_channels)
        self.incoming = SAGEConv(in_channels, out_channels, aggr="mean", root_weight=False, bias=False)
        self.outgoing = SAGEConv(in_channels, out_channels, aggr="mean", root_weight=False, bias=False)
        self.message_scale = float(message_scale)
        self.learnable_message_gates = learnable_message_gates
        if learnable_message_gates:
            self.incoming_gate_logit = nn.Parameter(torch.tensor(_DEFAULT_GATE_LOGIT, dtype=torch.float32))
            self.outgoing_gate_logit = nn.Parameter(torch.tensor(_DEFAULT_GATE_LOGIT, dtype=torch.float32))
        else:
            self.incoming_gate_logit = None
            self.outgoing_gate_logit = None

    def gate_values(self) -> dict[str, float]:
        if self.learnable_message_gates:
            return {
                "incoming": float(self.incoming_gate_logit.sigmoid().item()),
                "outgoing": float(self.outgoing_gate_logit.sigmoid().item()),
            }
        return {"incoming": self.message_scale, "outgoing": self.message_scale}

    def forward(self, values: Tensor, forward_edges: Tensor, reverse_edges: Tensor) -> Tensor:
        out = self.root(values)
        if self.learnable_message_gates:
            in_scale = self.incoming_gate_logit.sigmoid()
            out_scale = self.outgoing_gate_logit.sigmoid()
            return (
                out
                + in_scale * self.incoming(values, forward_edges)
                + out_scale * self.outgoing(values, reverse_edges)
            )
        if self.message_scale == 0.0:
            return out
        return out + self.message_scale * (
            self.incoming(values, forward_edges) + self.outgoing(values, reverse_edges)
        )


class DirectedGraphSAGE(nn.Module):
    def __init__(
        self,
        in_channels: int,
        hidden_channels: int,
        embedding_dim: int,
        *,
        residual_self_head: bool = False,
        message_scale: float = 1.0,
        learnable_message_gates: bool = False,
    ) -> None:
        super().__init__()
        self.hidden = _DirectedSAGELayer(
            in_channels,
            hidden_channels,
            message_scale=message_scale,
            learnable_message_gates=learnable_message_gates,
        )
        self.encoder = _DirectedSAGELayer(
            hidden_channels,
            embedding_dim,
            message_scale=message_scale,
            learnable_message_gates=learnable_message_gates,
        )
        self.classifier = nn.Linear(embedding_dim, 1)
        self.residual = nn.Linear(in_channels, 1, bias=False) if residual_self_head else None
        if self.residual is not None:
            nn.init.zeros_(self.residual.weight)

    def gate_values(self) -> dict[str, dict[str, float]]:
        return {
            "hidden": self.hidden.gate_values(),
            "encoder": self.encoder.gate_values(),
        }

    def forward(self, values: Tensor, forward_edges: Tensor, reverse_edges: Tensor) -> tuple[Tensor, Tensor]:
        hidden = self.hidden(values, forward_edges, reverse_edges).relu()
        embeddings = self.encoder(hidden, forward_edges, reverse_edges)
        logits = self.classifier(embeddings).squeeze(-1)
        if self.residual is not None:
            logits = logits + self.residual(values).squeeze(-1)
        return logits, embeddings


class FeatureOnlyMLP(nn.Module):
    """Diagnostic-only node classifier matching DirectedGraphSAGE dimensions without message passing."""

    def __init__(self, in_channels: int, hidden_channels: int, embedding_dim: int) -> None:
        super().__init__()
        self.hidden = nn.Linear(in_channels, hidden_channels)
        self.encoder = nn.Linear(hidden_channels, embedding_dim)
        self.classifier = nn.Linear(embedding_dim, 1)

    def forward(self, values: Tensor, forward_edges: Tensor, reverse_edges: Tensor) -> tuple[Tensor, Tensor]:
        hidden = self.hidden(values).relu()
        embeddings = self.encoder(hidden)
        logits = self.classifier(embeddings).squeeze(-1)
        return logits, embeddings
