"""Supply redacted figure captions to the second screen, retaining the original baseline inputs."""

import json
from hashlib import sha256

from lxml import etree

from tools.blind_inputs import LINK, STATUS, prepare


def stage(row, sources, target):
    names = row["names"]
    key = prepare(row, names, sources, target)
    parser = etree.XMLParser(load_dtd=False, no_network=True, resolve_entities=False)
    root = etree.parse(sources / row["pmcid"] / "paper.xml", parser)
    captions = {}
    for fig in root.findall(".//fig"):
        text = " ".join(" ".join(t.itertext()) for t in fig.findall("caption"))
        caption = " ".join(text.split())[:4096]
        for g in fig.findall(".//graphic"):
            captions[g.get(LINK)] = "" if STATUS.search(caption) else caption
    data = {f"{i:03}.img": captions[n] for i, n in enumerate(names)}
    path = target / key / "captions.json"
    path.write_text(json.dumps(data, sort_keys=True))
    return sha256(path.read_bytes()).hexdigest()
