"""Relation-aware GraphSAGE with a binary account scoring head."""

from torch import Tensor, nn
from torch_geometric.nn import SAGEConv


class _DirectedSAGELayer(nn.Module):
    def __init__(self, in_channels: int, out_channels: int) -> None:
        super().__init__()
        self.root = nn.Linear(in_channels, out_channels)
        self.incoming = SAGEConv(in_channels, out_channels, aggr="mean", root_weight=False, bias=False)
        self.outgoing = SAGEConv(in_channels, out_channels, aggr="mean", root_weight=False, bias=False)

    def forward(self, values: Tensor, forward_edges: Tensor, reverse_edges: Tensor) -> Tensor:
        return self.root(values) + self.incoming(values, forward_edges) + self.outgoing(values, reverse_edges)


class DirectedGraphSAGE(nn.Module):
    def __init__(
        self,
        in_channels: int,
        hidden_channels: int,
        embedding_dim: int,
        *,
        residual_self_head: bool = False,
    ) -> None:
        super().__init__()
        self.hidden = _DirectedSAGELayer(in_channels, hidden_channels)
        self.encoder = _DirectedSAGELayer(hidden_channels, embedding_dim)
        self.classifier = nn.Linear(embedding_dim, 1)
        self.residual = nn.Linear(in_channels, 1, bias=False) if residual_self_head else None
        if self.residual is not None:
            nn.init.zeros_(self.residual.weight)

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
