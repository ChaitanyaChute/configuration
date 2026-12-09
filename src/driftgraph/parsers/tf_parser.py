from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import hcl2

from driftgraph.parsers.base import (
    LAYER_RANKS,
    EdgeHintIR,
    ParsedRepoIR,
    ServiceIR,
    SourceFileIR,
    TerraformResourceIR,
    TopicIR,
    rel_path,
    stringify_scalar,
)

HCL_REF_RE = re.compile(r"^\$\{([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\}$")


def _clean_hcl(value: Any) -> Any:
    """Strip extra surrounding quotes added by python-hcl2 and clean nested dicts."""
    if isinstance(value, str):
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            return value[1:-1]
        return value
    if isinstance(value, list):
        return [_clean_hcl(item) for item in value]
    if isinstance(value, dict):
        return {
            _clean_hcl(k): _clean_hcl(v)
            for k, v in value.items()
            if k != "__is_block__"
        }
    return value


def parse_tf_file(path: Path, root: Path) -> ParsedRepoIR:
    """Parse a Terraform .tf or .tfvars file into TerraformResources, Topics, and Services."""
    ir = ParsedRepoIR()
    rel = rel_path(path, root)
    layer_name = "terraform"
    layer_rank = LAYER_RANKS[layer_name]

    with path.open("r", encoding="utf-8") as fh:
        raw_data = hcl2.load(fh)
    parsed = _clean_hcl(raw_data)

    ir.source_files[rel] = SourceFileIR(
        path=rel, format="terraform", layer_name=layer_name, layer_rank=layer_rank
    )

    for block in parsed.get("resource") or []:
        if not isinstance(block, dict):
            continue
        for rtype, resources in block.items():
            if not isinstance(resources, dict):
                continue
            for rname, attrs in resources.items():
                if not isinstance(attrs, dict):
                    continue
                addr = f"{rtype}.{rname}"
                ir.tf_resources[addr] = TerraformResourceIR(
                    address=addr,
                    resource_type=rtype,
                    name=rname,
                    attributes=attrs,
                    source_file=rel,
                )

                if "topic" in rtype.lower() and attrs.get("name"):
                    topic_name = stringify_scalar(attrs["name"])
                    partitions = attrs.get("partitions")
                    repl = attrs.get("replication_factor")
                    ir.topics[topic_name] = TopicIR(
                        name=topic_name,
                        partitions=int(partitions) if isinstance(partitions, int) else None,
                        replication_factor=int(repl) if isinstance(repl, int) else None,
                        source_file=rel,
                    )
                    ir.edge_hints.append(
                        EdgeHintIR(
                            source_type="TerraformResource",
                            source_name=addr,
                            rel_type="CONFIGURES",
                            target_type="Topic",
                            target_name=topic_name,
                            props={"source_file": rel},
                        )
                    )

                if any(tok in rtype.lower() for tok in ("rds", "db_instance", "postgres", "aurora")):
                    port = attrs.get("port")
                    ir.add_service(
                        ServiceIR(
                            name="postgres",
                            kind="datastore",
                            port=int(port) if isinstance(port, int) else 5432,
                            source_file=rel,
                        )
                    )
                    ir.edge_hints.append(
                        EdgeHintIR(
                            source_type="Service",
                            source_name="postgres",
                            rel_type="PROVISIONED_BY",
                            target_type="TerraformResource",
                            target_name=addr,
                            props={"source_file": rel},
                        )
                    )

    return ir
