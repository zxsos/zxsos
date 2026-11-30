"""Fetch GitHub Readme Stats cards and give them a native light/dark palette."""

import argparse
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode
from xml.etree import ElementTree as ET


SVG = "http://www.w3.org/2000/svg"
COLORS = {
    "#1f2328": ("heading", "#e6edf3"),
    "#424e5a": ("text", "#c9d1d9"),
    "#0969da": ("accent", "#58a6ff"),
    "#d1d9e0": ("border", "#30363d"),
    "#f6f8fa": ("background", "#161b22"),
}
FIELDS = {"heading", "text", "border", "background"}
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}(?![0-9a-fA-F])")
COMMON = {
    "locale": "en",
    "cache_seconds": "43200",
    "disable_animations": "true",
    "title_color": "1f2328",
    "text_color": "424e5a",
    "icon_color": "0969da",
    "border_color": "d1d9e0",
    "bg_color": "f6f8fa",
}
CARDS = (
    ("stats.svg", "/api", {"card_width": 425, "line_height": 20, "ring_color": "0969da"},
     {"card-title", "stars", "commits", "prs", "issues"}),
    ("top-languages.svg", "/api/top-langs", {"card_width": 300, "layout": "compact", "langs_count": 6},
     {"card-title", "lang-items", "lang-name", "lang-progress"}),
)


def fetch(username, endpoint, options):
    query = urlencode({**COMMON, **options, "username": username})
    return subprocess.run(
        [
            "curl", "--fail", "--silent", "--show-error", "--location",
            "--proto", "=https", "--proto-redir", "=https", "--retry", "3",
            "--retry-max-time", "90", "--max-time", "25", "--max-filesize", "131072",
            f"https://github-readme-stats.vercel.app{endpoint}?{query}",
        ],
        check=True, capture_output=True,
    ).stdout


def local_name(name):
    return name.rsplit("}", 1)[-1].lower()


def adapt(data, required):
    root = ET.fromstring(data)
    markers = {node.get("data-testid") for node in root.iter()}
    if root.tag != f"{{{SVG}}}svg" or not required <= markers:
        raise ValueError("Upstream did not return the expected stats card.")

    applied = set()

    def themed(match):
        literal = match.group()
        color = COLORS.get(literal.lower())
        if color is None:
            return literal
        name, _ = color
        applied.add(name)
        return f"var(--profile-{name}, {literal})"

    for node in root.iter():
        tag = local_name(node.tag)
        if tag in {"script", "foreignobject"}:
            raise ValueError("Unexpected active content in the upstream card.")
        for attribute, value in list(node.attrib.items()):
            name = local_name(attribute)
            if name.startswith("on") or (name == "href" and not value.startswith("#")):
                raise ValueError("Unexpected active attribute in the upstream card.")
            if name == "style":
                node.set(attribute, HEX_COLOR.sub(themed, value))
            elif name in {"fill", "stroke", "stop-color"}:
                replacement = HEX_COLOR.sub(themed, value)
                if replacement != value:
                    # Leave the original presentation attribute as a light fallback.
                    previous = node.get("style", "").rstrip(";")
                    node.set("style", f"{previous};{attribute}:{replacement}".lstrip(";"))
        if tag == "style" and node.text:
            node.text = HEX_COLOR.sub(themed, node.text)

    if not FIELDS <= applied:
        raise ValueError(f"Upstream palette changed: missing {', '.join(sorted(FIELDS - applied))}.")

    light = " ".join(f"--profile-{name}: {value};" for value, (name, _) in COLORS.items())
    dark = " ".join(f"--profile-{name}: {value};" for name, value in COLORS.values())
    style = ET.Element(f"{{{SVG}}}style")
    style.text = f":root {{ {light} }} @media (prefers-color-scheme: dark) {{ :root {{ {dark} }} }}"
    root.insert(2, style)
    ET.register_namespace("", SVG)
    return ET.tostring(root, encoding="utf-8") + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    # Build and validate both cards before writing either output.
    results = {}
    for filename, endpoint, options, required in CARDS:
        results[filename] = adapt(fetch(args.username, endpoint, options), required)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for filename, data in results.items():
        (args.output_dir / filename).write_bytes(data)
        print(f"Generated {filename} with automatic light and dark palettes.")


if __name__ == "__main__":
    main()
