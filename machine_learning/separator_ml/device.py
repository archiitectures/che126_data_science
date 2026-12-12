"""Local CPU, Apple Silicon GPU (MPS), and CUDA selection."""


def select_device(requested="auto"):
    import torch

    if requested == "auto":
        requested = (
            "cuda"
            if torch.cuda.is_available()
            else "mps"
            if torch.backends.mps.is_available()
            else "cpu"
        )
    if requested == "mps" and not torch.backends.mps.is_available():
        raise RuntimeError(
            "MPS requested but unavailable; use an Apple Silicon Mac with an MPS-enabled PyTorch build or select cpu"
        )
    if requested == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    if requested not in {"cpu", "cuda", "mps"}:
        raise ValueError("device must be auto, cpu, mps, or cuda")
    return torch.device(requested)
