"""Masked numeric property tokens; no provenance or temperature inputs."""

import torch
from torch import nn


class MaskedTransformer(nn.Module):
    def __init__(self, properties, width=64, layers=2, heads=4, feedforward=128, dropout=0.1):
        super().__init__()
        self.property = nn.Embedding(properties, width)
        self.value = nn.Linear(1, width)
        self.state = nn.Embedding(3, width)
        layer = nn.TransformerEncoderLayer(width, heads, feedforward, dropout=dropout, batch_first=True)
        self.encoder = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.heads = nn.ModuleList(nn.Linear(width, 1) for _ in range(properties))

    def forward(self, values, known, hidden):
        # Inference missing queries use the same query state as training targets.
        state = torch.where(known, 0, 2).long()
        state = torch.where(hidden, 1, state)
        safe = torch.where(known & ~hidden, values, torch.zeros_like(values))
        tokens = (
            self.property(torch.arange(values.shape[1], device=values.device))[None]
            + self.value(safe[..., None])
            + self.state(state)
        )
        encoded = self.encoder(tokens)
        return torch.cat(
            [head(encoded[:, j]) for j, head in enumerate(self.heads)], dim=1
        )
