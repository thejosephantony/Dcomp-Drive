#!/usr/bin/env python3
"""Gera graficos SVG COM DADOS REAIS (nunca fabrica observacoes).

Uso:
  python3 scripts/part2_graphs.py results/parte2/E2-*/summary.json \
    --output results/parte2/graficos
"""
import argparse
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
import sys

METRICS = {
    "throughput_mib_s": ("Vazao logica (MiB/s)", "Vazao"),
    "latency_mean_ms": ("Latencia media (ms)", "Latencia media"),
    "latency_p95_ms": ("Latencia p95 (ms)", "Latencia p95"),
    "success_rate": ("Taxa de sucesso", "Sucesso"),
}


def get_x(row):
    ex = row["experiment"]
    if ex == "E1":
        match = re.fullmatch(r"nodes-(\d+)", row["scenario"])
        if not match:
            raise ValueError("E1 requer --scenario nodes-3, nodes-5 etc")
        return int(match.group(1)), match.group(1) + " nos"
    if ex == "E2":
        return int(row["clients"]), str(row["clients"])
    if ex == "E3":
        kib = int(row["size_bytes"]) / 1024
        return kib, f"{kib:g} KiB"
    if ex == "E5":
        return int(row["replicas"]), "N=" + str(row["replicas"])
    if ex == "E9":
        choices = {"normal": 1, "failure": 2, "repair": 3}
        scenario = row["scenario"]
        if scenario not in choices:
            raise ValueError("E9 requer --scenario normal/failure/repair")
        return choices[scenario], scenario
    raise ValueError("Experimento ainda sem graficos automáticos: " + ex)


def create_svg(experiment, metric, values):
    values = sorted(values, key=lambda item: item[0])
    if not values:
        raise ValueError("Grafico sem pontos")
    if len({(x, name) for x, name, _, _ in values}) != len(values):
        raise ValueError("Configuracoes repetidas no grafico; combine com criterios consistentes")
    W, H = 920, 540
    left, right, top, bottom = 110, 55, 60, 100
    plot_w, plot_h = W-left-right, H-top-bottom
    upper = max((mean + (ci or 0)) for _, _, mean, ci in values)
    ymax = max(upper*1.15, 0.01)
    xs = sorted({point[0] for point in values})
    def to_x(v):
        if len(xs) == 1:
            return left+plot_w/2
        return left+plot_w*(xs.index(v))/(len(xs)-1)
    def to_y(v):
        return top+plot_h-(max(0, v)/ymax)*plot_h

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{W//2}" y="30" text-anchor="middle" font-size="21" '
        'fill="#263238" font-family="Arial,sans-serif">'
        + escape(experiment + " - " + METRICS[metric][1]) + '</text>',
        f'<text x="20" y="{H//2}" transform="rotate(-90 20 {H//2})" '
        'text-anchor="middle" font-size="15" fill="#344054" font-family="Arial,sans-serif">'
        + escape(METRICS[metric][0]) + '</text>',
    ]
    for i in range(5):
        v = ymax*i/4
        y = to_y(v)
        parts += [
            f'<line x1="{left}" y1="{y:.2f}" x2="{W-right}" y2="{y:.2f}" '
            'stroke="#e4e7ec" stroke-width="1"/>',
            f'<text x="{left-12}" y="{y+5:.2f}" text-anchor="end" '
            'font-size="13" fill="#475467" font-family="Arial,sans-serif">'
            + f"{v:.3g}" + '</text>',
        ]
    parts += [
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{H-bottom}" stroke="#475467"/>',
        f'<line x1="{left}" y1="{H-bottom}" x2="{W-right}" y2="{H-bottom}" stroke="#475467"/>',
    ]
    poly = " ".join(f"{to_x(x):.1f},{to_y(mean):.1f}"
                    for x, _, mean, ci in values)
    parts.append(f'<polyline points="{poly}" stroke="#1768ac" stroke-width="2.5" '
                 'fill="none"/>')
    for x, name, mean, ci in values:
        px, py = to_x(x), to_y(mean)
        parts.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="5" fill="#1768ac"/>')
        if ci is not None:
            lo, hi = to_y(max(0, mean-ci)), to_y(mean+ci)
            parts += [
                f'<line x1="{px:.2f}" y1="{lo:.2f}" x2="{px:.2f}" y2="{hi:.2f}" '
                'stroke="#984a21" stroke-width="2"/>',
                f'<line x1="{px-6:.2f}" y1="{lo:.2f}" x2="{px+6:.2f}" y2="{lo:.2f}" '
                'stroke="#984a21" stroke-width="2"/>',
                f'<line x1="{px-6:.2f}" y1="{hi:.2f}" x2="{px+6:.2f}" y2="{hi:.2f}" '
                'stroke="#984a21" stroke-width="2"/>',
            ]
        parts.append(f'<text x="{px:.2f}" y="{H-bottom+28}" text-anchor="middle" '
                     'font-size="13" fill="#344054" font-family="Arial,sans-serif">'
                     + escape(name) + '</text>')
    parts += [
        f'<text x="{W//2}" y="{H-25}" text-anchor="middle" font-size="13" '
        'fill="#667085" font-family="Arial,sans-serif">'
        'Pontos = medias de repeticoes; barras = intervalo de confianca 95%</text>',
        '</svg>',
    ]
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summaries", nargs="+", help="Arquivos summary.json reais")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    collected = defaultdict(list)
    for path in args.summaries:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        for row in doc.get("results", []):
            x, name = get_x(row)
            for metric in METRICS:
                stats = row.get(metric)
                if stats is not None and stats["mean"] is not None:
                    collected[(row["experiment"], metric)].append(
                        (x, name, float(stats["mean"]),
                         None if stats["ci95_half"] is None
                         else float(stats["ci95_half"])))
    if not collected:
        parser.error("Nenhum dado real para gerar graficos")
    for (experiment, metric), values in sorted(collected.items()):
        dest = output / f"{experiment}-{metric}.svg"
        dest.write_text(create_svg(experiment, metric, values), encoding="utf-8")
        print(f"Grafico gerado: {dest} ({len(values)} pontos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
