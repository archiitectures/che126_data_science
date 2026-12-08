"""Run the objective notebook and regenerate the comparison figures."""
import json
import os
from pathlib import Path

import matplotlib

from plot_efficiency_tradeoff import main as plot_tradeoffs

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    matplotlib.use("Agg")
    notebook = root / "objective_function/objective_function.ipynb"
    namespace = {}
    for index, cell in enumerate(json.loads(notebook.read_text())["cells"], 1):
        if cell["cell_type"] == "code":
            source = "".join(cell["source"])
            exec(compile(source, f"{notebook.name}:cell {index}", "exec"), namespace)
    plot_tradeoffs()
