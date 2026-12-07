"""
Interest network: which research interests faculty list together.
  • a dot (node) per interest — bigger = more people listed it
  • a line (link) between two interests listed by the same people — thicker = more people
  • colours = clusters of interests that tend to go together (modularity communities)
"""
import itertools
from collections import Counter

import networkx as nx
import numpy as np
from networkx.algorithms.community import greedy_modularity_communities


def build(interest_lists, top_n=40, min_link=2):
    """interest_lists: one list of interests per person. Returns a networkx Graph (possibly empty)."""
    counts = Counter(x for items in interest_lists for x in set(items))
    top = {x for x, _ in counts.most_common(top_n)}

    pairs = Counter()
    for items in interest_lists:
        pairs.update(itertools.combinations(sorted(set(items) & top), 2))

    G = nx.Graph()
    for (a, b), w in pairs.items():
        if w >= min_link:
            G.add_edge(a, b, weight=w)
    for node in G.nodes:
        G.nodes[node]["count"] = counts[node]

    if G.number_of_nodes():
        for i, group in enumerate(sorted(greedy_modularity_communities(G, weight="weight"),
                                         key=lambda g: -sum(counts[n] for n in g))):
            for node in group:
                G.nodes[node]["cluster"] = i
    return G


# Layout units are fixed at roughly 150 px each when drawn in the card (about 900 px wide).
CARD_UNITS = 6.0         # usable width of the card, in layout units
CHAR_WIDTH = 0.046       # label width per character (≈ 7 px)
LABEL_HEIGHT = 0.21      # room a dot plus its label needs vertically (≈ 32 px)
GAP = 0.45               # space between clusters
DOT = 0.09               # radius of a typical dot


def layout(G, seed=42):
    """Lay out each cluster on its own (spread so labels don't collide), then pack the
    clusters into rows across the card. Links between clusters are still drawn."""
    groups = {}
    for n, d in G.nodes(data=True):
        groups.setdefault(d["cluster"], []).append(n)
    groups = sorted(groups.values(), key=len, reverse=True)

    islands = []
    for group in groups:
        sub = G.subgraph(group)
        if len(group) == 1:
            p = {group[0]: (0.0, 0.0)}
        else:
            p = nx.spring_layout(sub, weight="weight", seed=seed, iterations=300,
                                 scale=0.32 * len(group) ** 0.5)
        p = spread_labels(p)
        xs = [x - len(n) * CHAR_WIDTH / 2 for n, (x, _) in p.items()] + \
             [x + len(n) * CHAR_WIDTH / 2 for n, (x, _) in p.items()]
        ys = [y for _, y in p.values()]
        box = (min(xs), max(xs), min(ys) - LABEL_HEIGHT, max(ys))   # label hangs below the lowest dot
        islands.append((p, box))

    pos, x0, y0, row_h = {}, 0.0, 0.0, 0.0
    for p, (left, right, bottom, top) in islands:
        w, h = right - left, top - bottom
        if x0 and x0 + w > CARD_UNITS:                                 # next row
            x0, y0, row_h = 0.0, y0 - row_h - GAP, 0.0
        pos.update({n: (x - left + x0, y - top + y0) for n, (x, y) in p.items()})
        x0 += w + GAP
        row_h = max(row_h, h)

    # centre each row's content horizontally isn't needed; centre the whole picture instead
    xs = [x for x, _ in pos.values()]
    shift = (CARD_UNITS - (max(xs) - min(xs))) / 2 - min(xs) if xs else 0
    return {n: (x + shift, y) for n, (x, y) in pos.items()}


def spread_labels(pos, rounds=400):
    """Nudge dots apart until their labels (centred under each dot) stop overlapping.
    Each clash is fixed in whichever direction needs the smaller move."""
    names = list(pos)
    xy = np.array([pos[n] for n in names], dtype=float)
    half = np.array([max(len(n), 4) * CHAR_WIDTH / 2 for n in names])
    for _ in range(rounds):
        moved = False
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                dx, dy = xy[j] - xy[i]
                over_x = half[i] + half[j] + 0.05 - abs(dx)
                over_y = LABEL_HEIGHT - abs(dy)
                # a dot sitting inside the other's label (labels hang below their dot)
                for a, b in ((i, j), (j, i)):
                    ddx, ddy = xy[b] - xy[a]
                    if abs(ddx) < half[a] + DOT and -LABEL_HEIGHT - DOT < ddy < -0.02:
                        step = 0.02
                        xy[b, 1] -= step                              # push the dot below the label
                        xy[a, 1] += step
                        moved = True
                if over_x > 0 and over_y > 0:
                    if over_y <= over_x:
                        step = over_y / 2 + 0.003
                        sign = 1.0 if dy >= 0 else -1.0
                        xy[j, 1] += sign * step
                        xy[i, 1] -= sign * step
                    else:
                        step = over_x / 2 + 0.003
                        sign = 1.0 if dx >= 0 else -1.0
                        xy[j, 0] += sign * step
                        xy[i, 0] -= sign * step
                    moved = True
        if not moved:
            break
    return {n: (float(xy[k, 0]), float(xy[k, 1])) for k, n in enumerate(names)}


def partners(G, node, k=3):
    """The interests most often listed alongside this one."""
    nbrs = sorted(G[node].items(), key=lambda kv: -kv[1]["weight"])[:k]
    return [(n, d["weight"]) for n, d in nbrs]


def label_offsets(pos, counts):
    """Put each label below its dot, unless another dot sits right underneath — then put it above."""
    pts = np.array(list(pos.values()))
    names = list(pos)
    out = {}
    for i, n in enumerate(names):
        x, y = pts[i]
        below = np.any((np.abs(pts[:, 0] - x) < 0.28) & (pts[:, 1] < y) & (pts[:, 1] > y - 0.16))
        out[n] = "top center" if below else "bottom center"
    return out
