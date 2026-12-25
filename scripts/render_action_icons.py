"""After editing SVGs, run python -m scripts.render_action_icons with resvg-py==0.5.0."""

from pathlib import Path

from resvg_py import svg_to_bytes


if __name__ == "__main__":
    for svg in (Path(__file__).resolve().parents[1] / "assets" / "actions").glob("*.svg"):
        svg.with_suffix(".png").write_bytes(svg_to_bytes(svg_path=str(svg), width=128))
