"""Run from machine_learning: python -m separator_ml run --config configs/masked_transformer_v1.json."""

import argparse
import json
from pathlib import Path

from .data import read_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["audit", "train", "evaluate", "predict", "run", "device-check"],
    )
    parser.add_argument("--config")
    parser.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"])
    parser.add_argument(
        "--observed",
        help="JSON file mapping target names to numbers in canonical units",
    )
    parser.add_argument("--targets", nargs="+")
    parser.add_argument("--output", help="Prediction JSON path")
    args = parser.parse_args()
    config = read_config(args.config)
    if args.device:
        config["device"] = args.device
    if args.command == "device-check":
        from .verify import device_check

        print(json.dumps(device_check(config["device"]), indent=2))
        return
    if args.command == "predict":
        if not args.observed:
            parser.error("--observed is required")
        from .predict import predict

        result = predict(
            config["output"],
            json.loads(Path(args.observed).read_text()),
            args.targets,
            config["device"],
        )
        if args.output:
            Path(args.output).write_text(json.dumps(result, indent=2))
        else:
            print(json.dumps(result, indent=2))
        return
    from .audit import audit, result_plots

    if args.command == "evaluate":
        report = json.loads(
            (Path(config["output"]) / "training_report.json").read_text()
        )
        result_plots(config["output"], report)
        print("Saved evaluation plots")
        return
    x, records, meta, summary = audit(config)
    print(json.dumps(summary, indent=2))
    if args.command == "audit":
        return
    if summary["status"] != "ready":
        raise SystemExit("Training blocked: see data_audit.json")
    from .train import run

    report = run(config, x, records, meta)
    result_plots(config["output"], report)
    print("Selected:", report["selected_mode"])


if __name__ == "__main__":
    main()
