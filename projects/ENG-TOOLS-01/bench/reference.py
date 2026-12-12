"""Independent reference workflows for the four supplied fixtures only.

No imports from engtools. Inputs are trusted repository fixtures, not an
alternative input validator. Run from the project directory.
"""

import argparse
import itertools
import json
from functools import lru_cache
from pathlib import Path
from statistics import median
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "examples"


def inputs(tool):
    return json.loads((DATA / f"{tool}.json").read_text(encoding="utf-8"))["inputs"]


@lru_cache(maxsize=1)
def registry():
    import pint

    return pint.UnitRegistry()


def value(x, position="nominal"):
    """Use Pint quantities, including affine temperature conversions."""
    quantity = registry().Quantity

    def parse(s):
        return quantity(s.replace("Ohm", "ohm").replace("Ω", "ohm").replace("µ", "u"))

    if isinstance(x, str):
        return parse(x)
    if position in x:
        return parse(x[position])
    signed = parse(x["tol"]).to("").magnitude * (1 if position == "max" else -1)
    return parse(x["nominal"]) * (1 + signed)


def corners(src, names):
    rows = [
        [value(src[key], end) for end in ("min", "max")]
        if isinstance(src[key], dict)
        else [value(src[key])]
        for key in names.split()
    ]
    yield from itertools.product(*rows)


def buck():
    spec = inputs("buck")
    names = "vin vout frequency inductance capacitance esr load dcr"

    def point(vin, vo, f, inductance, c, esr, load, r):
        # Use off-time current decay and charge from the two triangles.
        period = 1 / f
        off = period - period * vo / vin
        delta = vo / inductance * off
        positive_charge = (delta / 2) * (period / 2) / 2
        peak, trough = load + delta / 2, load - delta / 2
        mean_square = (peak**2 + peak * trough + trough**2) / 3
        return {
            "delta_A": delta.to("ampere").magnitude,
            "peak_A": peak.to("ampere").magnitude,
            "valley_A": trough.to("ampere").magnitude,
            "bound_mV": (positive_charge / c + esr * delta).to("mV").magnitude,
            "copper_mW": (mean_square * r).to("mW").magnitude,
        }

    nom = point(*(value(spec[k]) for k in names.split()))
    samples = [point(*row) for row in corners(spec, names)]
    # For P1 both vin endpoints have vin/2 outside the output interval.
    fb = [
        (ref * (top + bottom) / bottom).to("V").magnitude
        for ref, top, bottom in corners(spec["feedback"], "reference top bottom")
    ]
    return {
        "nominal": nom,
        "corners": len(samples),
        "bounds": {
            k: [min(r[k] for r in samples), max(r[k] for r in samples)] for k in nom
        },
        "feedback_V": [min(fb), max(fb)],
    }


def mosfet():
    spec = inputs("mosfet")
    names = "v_bus on_current duty frequency rds_hot rise fall gate_charge drive theta_ja ambient"

    def point(v, i, duty, f, resistance, tr, tf, qg, vg, theta, ambient):
        # First integrate energies over a switching period, then scale to W.
        dc = (i * duty.to("").magnitude ** 0.5) ** 2 * resistance
        turn_on = (i * v) * tr / 2
        turn_off = (i * v) * tf / 2
        energy = dc / f + turn_on + turn_off
        return {
            "conduction_mW": dc.to("mW").magnitude,
            "overlap_mW": ((turn_on + turn_off) * f).to("mW").magnitude,
            "device_W": (energy * f).to("W").magnitude,
            "drive_mW": (vg * qg * f).to("mW").magnitude,
            "tj_C": (ambient.to("K") + energy * f * theta).to("degC").magnitude,
        }

    nom = point(*(value(spec[k]) for k in names.split()))
    samples = [point(*row) for row in corners(spec, names)]
    return {
        "nominal": nom,
        "corners": len(samples),
        "bounds": {
            k: [min(r[k] for r in samples), max(r[k] for r in samples)] for k in nom
        },
    }


def pins():
    import networkx as nx

    spec = inputs("pins")
    signals = [r["signal"] for r in spec["requests"]]
    graph = nx.Graph()
    greedy = {}
    for s in signals:
        for p in spec["pins"]:
            if s in p["af"]:
                graph.add_edge(s, p["pad"])
                if s not in greedy and p["pad"] not in greedy.values():
                    greedy[s] = p["pad"]
    match = nx.bipartite.maximum_matching(graph, top_nodes=signals)
    graph.remove_node("PB8")
    partial = nx.bipartite.maximum_matching(graph, top_nodes=signals)
    return {
        "greedy_missed": sorted(set(signals) - greedy.keys()),
        "matching": {s: match[s] for s in signals},
        "available_if_PB8_reserved": len(partial) // 2,
    }


def board():
    from xml.dom.minidom import parse

    from kiutils.utils.sexpr import parse_sexp

    # Two independently written representations of the same synthetic design.
    tree = parse_sexp((HERE / "board.net").read_text(encoding="utf-8"))
    nets = next(row for row in tree[1:] if row[0] == "nets")
    sexpr = {
        row[2][1]: sorted(f"{n[1][1]}.{n[2][1]}" for n in row[3:]) for row in nets[1:]
    }
    with parse(str(DATA / "board.xml")) as doc:
        xml = {
            net.getAttribute("name"): sorted(
                node.getAttribute("ref") + "." + node.getAttribute("pin")
                for node in net.getElementsByTagName("node")
            )
            for net in doc.getElementsByTagName("net")
        }
    rules = {r["name"]: sorted(r["nodes"]) for r in inputs("board")["nets"]}
    if not sexpr == xml == rules:
        raise ValueError("B2: representations disagree")
    wrong = dict(xml, UART_TX=xml["UART_RX"], UART_RX=xml["UART_TX"])
    return {
        "nets": len(xml),
        "endpoints": sum(map(len, xml.values())),
        "after_swap": sorted(k for k in rules if rules[k] != wrong[k]),
    }


WORK = {"buck": buck, "mosfet": mosfet, "pins": pins, "board": board}


def sample(fn, count):
    durations = []
    result = None
    for _ in range(count):
        start = perf_counter_ns()
        result = fn()
        durations.append(round((perf_counter_ns() - start) / 1e6, 6))
    return {
        "answer": result,
        "first_ms": durations[0],
        "repeat_ms": durations[1:],
        "repeat_median_ms": median(durations[1:]) if len(durations) > 1 else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=WORK)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 0:
        parser.error("negative repeats")
    print(json.dumps(sample(WORK[args.task], 1 + args.repeats), indent=2))
