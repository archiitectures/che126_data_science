"""Numerical device exercise rather than availability-only detection."""

import tempfile
from pathlib import Path

import torch

from .device import select_device
from .model import MaskedTransformer


def device_check(requested="auto"):
    device = select_device(requested)
    torch.manual_seed(5)
    model = MaskedTransformer(3).to(device)
    optimizer = torch.optim.AdamW(model.parameters())
    x = torch.tensor([[1.0, 2.0, 3.0], [2.0, 1.0, 4.0]], device=device)
    known = torch.ones_like(x, dtype=torch.bool)
    hidden = torch.zeros_like(known)
    hidden[:, 1] = True
    model.train()
    loss = (model(x, known, hidden)[:, 1] - x[:, 1]).square().mean()
    loss.backward()
    optimizer.step()
    model.eval()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "model.pt"
        torch.save({k: v.cpu() for k, v in model.state_dict().items()}, path)
        cpu = MaskedTransformer(3)
        cpu.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
        cpu.eval()
        with torch.no_grad():
            a = model(x, known, hidden).cpu()
            b = cpu(x.cpu(), known.cpu(), hidden.cpu())
        difference = float((a - b).abs().max())
        if not torch.allclose(a, b, rtol=1e-3, atol=1e-4):
            raise AssertionError("Cross-device inference differs beyond tolerance")
    return {
        "device": str(device),
        "torch": torch.__version__,
        "loss": float(loss.detach().cpu()),
        "max_cpu_prediction_difference": difference,
        "forward_backward_optimizer_checkpoint_inference": "passed",
    }
