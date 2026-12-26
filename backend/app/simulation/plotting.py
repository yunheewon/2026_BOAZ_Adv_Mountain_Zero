"""추가 설치 없이 브라우저에서 볼 수 있는 SVG 확인용 그래프."""

from html import escape


def save_plots(output, scenario, rows, samples):
    def svg(body):
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" '
            'viewBox="0 0 800 600"><rect width="800" height="600" fill="white"/>' + body + "</svg>"
        )

    scale = min(700 / scenario.width_m, 500 / scenario.height_m)
    body = '<text x="40" y="25">Trajectories (m); origin: bottom-left</text>'
    body += (
        f'<rect x="50" y="{550 - scenario.height_m * scale}" '
        f'width="{scenario.width_m * scale}" height="{scenario.height_m * scale}" '
        'fill="none" stroke="black"/>'
    )
    body += (
        f'<text x="50" y="575">0</text>'
        f'<text x="{50 + scenario.width_m * scale}" y="575">{scenario.width_m} m</text>'
    )
    for agent in scenario.agents:
        records = [row for row in rows if row["agent_id"] == agent.id]
        points = " ".join(f"{50 + r['x_m'] * scale},{550 - r['y_m'] * scale}" for r in records)
        color = "#f4511e" if agent.kind == "forklift" else "#1565c0"
        body += f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3"/>'
        body += (
            f'<text x="{50 + records[0]["x_m"] * scale}" '
            f'y="{540 - records[0]["y_m"] * scale}">'
            f"{escape(agent.id)}</text>"
        )
    (output / "trajectories.svg").write_text(svg(body), encoding="utf-8")
    body = '<text x="40" y="25">Clearance (m) / time (s)</text>'
    body += '<path d="M50 50 V550 H750" fill="none" stroke="black"/>'
    maximum = max([s["clearance_m"] for s in samples] + [scenario.near_distance_m]) * 1.1
    pairs = sorted({(s["agent_a_id"], s["agent_b_id"]) for s in samples})
    for pair in pairs:
        points = " ".join(
            f"{50 + s['time_s'] / scenario.duration_s * 700},{550 - s['clearance_m'] / maximum * 500}"
            for s in samples
            if (s["agent_a_id"], s["agent_b_id"]) == pair
        )
        body += f'<polyline points="{points}" fill="none" stroke="#1565c0"/>'
    y = 550 - scenario.near_distance_m / maximum * 500
    body += f'<path d="M50 {y} H750" stroke="#f4511e" stroke-dasharray="5 5"/>'
    body += f'<text x="55" y="{y - 5}">threshold: {scenario.near_distance_m} m</text>'
    body += f'<text x="50" y="575">0</text><text x="710" y="575">{scenario.duration_s} s</text>'
    body += f'<text x="5" y="55">{maximum:.1f}</text><text x="20" y="550">0</text>'
    (output / "clearance.svg").write_text(svg(body), encoding="utf-8")
