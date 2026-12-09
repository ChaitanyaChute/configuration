from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from driftgraph.parsers.base import (
    LAYER_RANKS,
    AssignmentIR,
    EdgeHintIR,
    ParsedRepoIR,
    SecretIR,
    ServiceIR,
    SourceFileIR,
    canonical_env,
    find_key_line,
    normalize_service_name,
    rel_path,
    stringify_scalar,
    strip_config_suffix,
)
from driftgraph.parsers.compose_parser import infer_service_kind

OVERLAY_RE = re.compile(r"(?:^|/)overlays/([^/]+)/")


def _detect_k8s_env(rel: str) -> tuple[str, bool]:
    match = OVERLAY_RE.search(rel)
    if match:
        env = canonical_env(match.group(1))
        return env, True
    return "base", False


def _parse_deployment(
    doc: dict[str, Any],
    rel: str,
    env: str,
    is_overlay: bool,
    lines: list[str],
    ir: ParsedRepoIR,
) -> None:
    meta = doc.get("metadata") or {}
    svc_name = normalize_service_name(str(meta.get("name", "")))
    if not svc_name:
        return
    ns = str(meta.get("namespace", "default"))
    spec = doc.get("spec") or {}
    pod_spec = ((spec.get("template") or {}).get("spec") or {})
    containers = pod_spec.get("containers") or []

    layer_name = "k8s-overlay" if is_overlay else "k8s-base-deployment"
    layer_rank = LAYER_RANKS[layer_name]

    first_image = ""
    first_port: int | None = None
    for container in containers:
        if not isinstance(container, dict):
            continue
        if not first_image and container.get("image"):
            first_image = str(container["image"])
        if first_port is None:
            for p in container.get("ports") or []:
                if isinstance(p, dict) and p.get("containerPort"):
                    first_port = int(p["containerPort"])
                    break

        for env_from in container.get("envFrom") or []:
            if not isinstance(env_from, dict):
                continue
            cm_ref = env_from.get("configMapRef")
            if isinstance(cm_ref, dict) and cm_ref.get("name"):
                ir.configmap_to_service[normalize_service_name(cm_ref["name"])] = svc_name
            sec_ref = env_from.get("secretRef")
            if isinstance(sec_ref, dict) and sec_ref.get("name"):
                sec_name = normalize_service_name(sec_ref["name"])
                ir.edge_hints.append(
                    EdgeHintIR(
                        source_type="Service",
                        source_name=svc_name,
                        rel_type="MOUNTS_SECRET",
                        target_type="Secret",
                        target_name=sec_name,
                        env=env,
                        props={"source_file": rel, "via": "envFrom"},
                    )
                )

        for env_var in container.get("env") or []:
            if not isinstance(env_var, dict) or not env_var.get("name"):
                continue
            key = str(env_var["name"])
            if "value" in env_var and env_var["value"] is not None:
                ir.assignments.append(
                    AssignmentIR(
                        service=svc_name,
                        env=env,
                        key=key,
                        value=stringify_scalar(env_var["value"]),
                        layer_name=layer_name,
                        layer_rank=layer_rank,
                        source_file=rel,
                        line=find_key_line(lines, key, section_hint=svc_name),
                    )
                )
            vfrom = env_var.get("valueFrom") or {}
            if isinstance(vfrom, dict):
                sec_key_ref = vfrom.get("secretKeyRef")
                if isinstance(sec_key_ref, dict) and sec_key_ref.get("name"):
                    ir.edge_hints.append(
                        EdgeHintIR(
                            source_type="Service",
                            source_name=svc_name,
                            rel_type="MOUNTS_SECRET",
                            target_type="Secret",
                            target_name=normalize_service_name(sec_key_ref["name"]),
                            env=env,
                            props={"source_file": rel, "via": key},
                        )
                    )
                cm_key_ref = vfrom.get("configMapKeyRef")
                if isinstance(cm_key_ref, dict) and cm_key_ref.get("name"):
                    ir.configmap_to_service[normalize_service_name(cm_key_ref["name"])] = svc_name

    ir.add_service(
        ServiceIR(
            name=svc_name,
            kind=infer_service_kind(svc_name, first_image),
            image=first_image,
            port=first_port,
            namespace=ns,
            source_file=rel,
        )
    )


def parse_k8s_file(path: Path, root: Path) -> ParsedRepoIR:
    """Parse a multi-document Kubernetes YAML manifest file."""
    ir = ParsedRepoIR()
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    rel = rel_path(path, root)
    env, is_overlay = _detect_k8s_env(rel)
    if is_overlay:
        ir.environments.add(env)

    docs = [d for d in yaml.safe_load_all(text) if isinstance(d, dict) and d.get("kind")]
    if not docs:
        return ir

    top_layer = "k8s-overlay" if is_overlay else "k8s-base-configmap"
    ir.source_files[rel] = SourceFileIR(
        path=rel,
        format="k8s",
        layer_name=top_layer,
        layer_rank=LAYER_RANKS[top_layer],
    )

    for doc in docs:
        kind = str(doc.get("kind"))
        meta = doc.get("metadata") or {}
        name = normalize_service_name(str(meta.get("name", "")))
        if not name:
            continue

        if kind in {"Deployment", "StatefulSet", "Job", "CronJob"}:
            _parse_deployment(doc, rel, env, is_overlay, lines, ir)

        elif kind == "ConfigMap":
            layer_name = "k8s-overlay" if is_overlay else "k8s-base-configmap"
            layer_rank = LAYER_RANKS[layer_name]
            target_svc = strip_config_suffix(name)
            data = doc.get("data") or {}
            if isinstance(data, dict):
                for key, val in data.items():
                    ir.assignments.append(
                        AssignmentIR(
                            service=target_svc,
                            env=env,
                            key=str(key),
                            value=stringify_scalar(val),
                            layer_name=layer_name,
                            layer_rank=layer_rank,
                            source_file=rel,
                            line=find_key_line(lines, str(key), section_hint=name),
                        )
                    )

        elif kind == "Secret":
            keys = sorted(
                set(list((doc.get("data") or {}).keys()) + list((doc.get("stringData") or {}).keys()))
            )
            ir.secrets[(name, env)] = SecretIR(
                name=name, env=env, keys=[str(k) for k in keys], source_file=rel
            )

        elif kind == "Service":
            ns = str(meta.get("namespace", "default"))
            ports = (doc.get("spec") or {}).get("ports") or []
            port = int(ports[0]["port"]) if ports and isinstance(ports[0], dict) and ports[0].get("port") else None
            ir.add_service(
                ServiceIR(name=name, port=port, namespace=ns, source_file=rel)
            )

    return ir
