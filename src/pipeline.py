"""Adapter that runs the repository's existing agent workflow for the UI."""

import json
import traceback
from pathlib import Path
from typing import Callable

AGENT_ORDER = [
    "understanding", "decomposer", "description", "pseudocode",
    "rtl_generation", "rtl_verification", "reflection",
]


def _dump(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_dump(item) for item in value]
    return value


def run_pipeline(
    file_path: str | Path,
    output_dir: str | Path,
    progress_callback: Callable | None = None,
    usage_tracker_callback: Callable | None = None,
) -> dict:
    """Run the existing understanding-to-verification agents and save UI artifacts."""
    # Keep the API server importable without eagerly loading the ML stack.
    from src.ingestion import ingest_spec
    from src.agents.understanding import understand_specification
    from src.agents.decomposer import decomposer
    from src.agents.description import describe_component
    from src.agents.pseudocode import generate_pseudocode
    from src.agents.code import generate_code
    from src.agents.verification import verify_code

    source = Path(file_path)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    stages = {}
    results = {}
    started = []

    def emit(stage, status, **fields):
        if progress_callback:
            progress_callback({"stage": stage, "status": status, **fields})

    def stage(name, fn):
        emit(name, "running")
        try:
            value = fn()
            results[name] = value
            stages[name] = "completed"
            emit(name, "completed")
            return value
        except Exception as exc:
            stages[name] = "failed"
            emit(name, "failed", error=f"{type(exc).__name__}: {exc}")
            raise

    try:
        emit("ingestion", "running")
        parents, children = ingest_spec(str(source))
        spec_text = "\n\n".join(item.page_content for item in parents)
        (out / "specification.txt").write_text(spec_text, encoding="utf-8")
        (out / "input_summary.json").write_text(json.dumps({"input_file": source.name, "pages_or_chunks": len(parents)}, indent=2), encoding="utf-8")
        emit("ingestion", "completed")

        understanding = stage("understanding", lambda: understand_specification(parents))
        (out / "understanding.json").write_text(json.dumps(_dump(understanding), indent=2, ensure_ascii=False), encoding="utf-8")

        decomposition = stage("decomposer", lambda: decomposer(understanding))
        (out / "decomposition.json").write_text(json.dumps(_dump(decomposition), indent=2, ensure_ascii=False), encoding="utf-8")

        descriptions = stage("description", lambda: [describe_component(component) for component in decomposition.components])
        (out / "descriptions.json").write_text(json.dumps(_dump(descriptions), indent=2, ensure_ascii=False), encoding="utf-8")

        pseudocode = stage("pseudocode", lambda: generate_pseudocode(
            specification=spec_text, decomposition=decomposition,
            descriptions=descriptions, understanding=understanding,
        ))
        (out / "pseudocode.json").write_text(json.dumps(_dump(pseudocode), indent=2, ensure_ascii=False), encoding="utf-8")
        (out / "pseudocode_raw.txt").write_text("\n".join(pseudocode.pseudocode), encoding="utf-8")

        generated = stage("rtl_generation", lambda: generate_code(pseudocode, descriptions))
        rtl_text = generated.code
        for filename in ("integrated_rtl.v", "top_level_rtl.v"):
            (out / filename).write_text(rtl_text, encoding="utf-8")
        (out / "rtl_generation.json").write_text(json.dumps({"component_name": generated.component_name, "code": rtl_text, "assumptions": generated.assumptions}, indent=2, ensure_ascii=False), encoding="utf-8")

        verification = stage("rtl_verification", lambda: verify_code(children, generated))
        verification_data = _dump(verification)
        (out / "rtl_verification.json").write_text(json.dumps(verification_data, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / "verification.json").write_text(json.dumps(verification_data, indent=2, ensure_ascii=False), encoding="utf-8")
        stages["reflection"] = "skipped"
        emit("reflection", "skipped", message="No reflection agent is implemented in this repository.")

        summary = {
            "input_document": source.name,
            "rtl_verification_valid": verification.valid,
            "stages": stages,
            "overall_status": "completed",
        }
        (out / "pipeline_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / "run_manifest.json").write_text(json.dumps({"stages": stages, "token_usage": {}}, indent=2), encoding="utf-8")
        return summary
    except Exception:
        emit("pipeline", "failed", error=traceback.format_exc(limit=2))
        raise
