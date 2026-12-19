"""从免疫方案整理下单草稿、当周清单。不写浓度。每周清单写入方案负责人，下单草稿不写。

冲击免不再从这里自动建单。阶段名以「冲击」开头的步骤不进常规下单草稿。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from modules.molecular_cell.lnp.amount import (
    administration_amount,
    administration_headcount,
    adjuvant_label,
    boost_amount,
    date_text,
    dosing_concentration,
    filled_label,
    format_quantity,
    is_lnp_text,
    join_unique,
    lnp_cage,
    lnp_pairs,
    prep_volume_label,
    summarize_lnp,
)


def _experiment_ids(projects: list[dict[str, Any]]) -> set[str]:
    return {str(item.get("experiment_id") or "").strip() for item in projects if str(item.get("experiment_id") or "").strip()}


def _filter_exp(rows: list[dict[str, Any]], experiment_ids: set[str]) -> list[dict[str, Any]]:
    return [row for row in rows if str(row.get("experiment_id") or "").strip() in experiment_ids]


def _index_by_exp(rows: list[dict[str, Any]]) -> dict[str, list[tuple[int, dict[str, Any]]]]:
    indexed: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for idx, row in enumerate(rows):
        exp_id = str(row.get("experiment_id") or "").strip()
        if exp_id:
            indexed.setdefault(exp_id, []).append((idx, row))
    return indexed


def _pick_exp(indexed: dict[str, list[tuple[int, dict[str, Any]]]], experiment_ids: set[str]) -> list[dict[str, Any]]:
    if not experiment_ids:
        return []
    if len(experiment_ids) == 1:
        only = next(iter(experiment_ids))
        return [row for _, row in indexed.get(only, ())]
    merged = [pair for exp_id in experiment_ids for pair in indexed.get(exp_id, ())]
    merged.sort(key=lambda pair: pair[0])
    return [row for _, row in merged]


def _experiment_project_ids(projects: list[dict[str, Any]], event_pairs: list) -> list[Any | None]:
    """这一次给药步骤上的每个实验号对到血清项目 id。同一项目编号下的其他实验不参与。

    一个实验正好对上一条才给 id。对上多条不猜，对不上就是 None。步骤上没有实验号时返回 [None]。
    """
    experiment_ids: list[str] = []
    for step, _antigen in event_pairs:
        experiment_id = str(step.get("experiment_id") or "").strip()
        if experiment_id and experiment_id not in experiment_ids:
            experiment_ids.append(experiment_id)
    if not experiment_ids:
        return [None]
    found_by_exp: dict[str, list[Any]] = {}
    for project in projects:
        experiment_id = str(project.get("experiment_id") or "").strip()
        if experiment_id not in experiment_ids:
            continue
        project_id = project.get("id")
        if project_id is None or str(project_id).strip() == "":
            continue
        found = found_by_exp.setdefault(experiment_id, [])
        if project_id not in found:
            found.append(project_id)
    return [
        found_by_exp[experiment_id][0] if len(found_by_exp.get(experiment_id, [])) == 1 else None
        for experiment_id in experiment_ids
    ]


MANUAL_KINDS = ("常规", "冲击")


def is_manual_key(source_key: Any) -> bool:
    return str(source_key or "").startswith("manual|")


def manual_kind(source_key: Any) -> str | None:
    parts = str(source_key or "").split("|")
    if len(parts) >= 4 and parts[0] == "manual" and parts[2] in MANUAL_KINDS:
        return parts[2]
    return None


def _antigen_name(antigen: dict[str, Any]) -> str:
    return str(antigen.get("antigen_name") or "").strip()


def _pairs_by_antigen_name(
    pairs: list[tuple[dict[str, Any], dict[str, Any]]],
) -> dict[str, list[tuple[dict[str, Any], dict[str, Any]]]]:
    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for step, antigen in pairs:
        grouped.setdefault(_antigen_name(antigen), []).append((step, antigen))
    return grouped


def _step_face(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, str | None]:
    return {
        "lnp_prep_volume": prep_volume_label(pairs),
        "adjuvant_name": adjuvant_label(pairs),
        "lipid": filled_label(pairs, "lipid_name"),
        "other_component": filled_label(pairs, "other_component"),
        "rna_kind": filled_label(pairs, "rna_kind"),
    }


def _event_owner(projects: list[dict[str, Any]], event_pairs: list) -> str | None:
    """这一次给药只对上一个实验号时，用这个实验的血清项目负责人。

    同一项目编号下没出现在这次给药里的实验不参与。这一次对上多个实验，
    或这个实验对上多条负责人不同，留空。
    """
    experiment_ids: list[str] = []
    for step, _antigen in event_pairs:
        experiment_id = str(step.get("experiment_id") or "").strip()
        if experiment_id and experiment_id not in experiment_ids:
            experiment_ids.append(experiment_id)
    if len(experiment_ids) != 1:
        return None
    names: list[str] = []
    for project in projects:
        if str(project.get("experiment_id") or "").strip() != experiment_ids[0]:
            continue
        text = str(project.get("owner") or "").strip()
        if text not in names:
            names.append(text)
    if len(names) == 1 and names[0]:
        return names[0]
    return None


def regular_drafts(
    projects: list[dict[str, Any]],
    mice: list[dict[str, Any]],
    antigens: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for project in projects:
        code = str(project.get("project_code") or "").strip()
        experiment_id = str(project.get("experiment_id") or "").strip()
        if code:
            key = f"regular:{code}"
        elif experiment_id:
            key = f"regular-exp:{experiment_id}"
        else:
            continue
        bucket = grouped.setdefault(key, {"code": code, "projects": []})
        bucket["projects"].append(project)
    mice_by_exp = _index_by_exp(mice)
    antigens_by_exp = _index_by_exp(antigens)
    steps_by_exp = _index_by_exp(steps)
    drafts = []
    for key, bucket in grouped.items():
        experiment_ids = _experiment_ids(bucket["projects"])
        scheme_mice = _pick_exp(mice_by_exp, experiment_ids)
        scheme_antigens = _pick_exp(antigens_by_exp, experiment_ids)
        scheme_steps = [
            step for step in _pick_exp(steps_by_exp, experiment_ids)
            if not _is_boost_stage(step.get("stage_name"))
        ]
        pairs = lnp_pairs(scheme_steps, scheme_antigens)
        if not pairs:
            continue
        by_name = _pairs_by_antigen_name(pairs)
        # 只有一种抗原名时沿用原来的来源键，已经落库的单还能对上。两种及以上才把抗原名接上，避免再并回一张。
        split = len(by_name) > 1
        target = join_unique([item.get("target_name") for item in bucket["projects"]], "&")
        experiment_id = next(iter(experiment_ids)) if len(experiment_ids) == 1 else None
        for name in sorted(by_name):
            antigen_pairs = by_name[name]
            named = [item for item in scheme_antigens if _antigen_name(item) == name]
            summary = summarize_lnp(scheme_mice, named, scheme_steps)
            if summary is None:
                continue
            drafts.append({
                "source_key": f"{key}|{name}" if split else key,
                "order_kind": "常规",
                "project_code": bucket["code"] or None,
                "experiment_id": experiment_id,
                "target_name": target,
                "lipid": filled_label(antigen_pairs, "lipid_name"),
                "other_component": filled_label(antigen_pairs, "other_component"),
                **summary,
            })
    return drafts


def _scheme_for(discovery: dict[str, Any], projects, mice, antigens, steps) -> tuple[list, list, list, str | None] | None:
    experiment_id = str(discovery.get("experiment_id") or "").strip()
    project_code = str(discovery.get("project_code") or "").strip()
    matched = []
    for project in projects:
        same_experiment = experiment_id and str(project.get("experiment_id") or "").strip() == experiment_id
        same_project = project_code and str(project.get("project_code") or "").strip() == project_code
        if same_experiment or same_project:
            matched.append(project)
    if not matched:
        return None
    experiment_ids = _experiment_ids(matched)
    target = join_unique([item.get("target_name") for item in matched], "&")
    return (
        _filter_exp(mice, experiment_ids),
        _filter_exp(antigens, experiment_ids),
        _filter_exp(steps, experiment_ids),
        target,
    )


def boost_drafts(
    discoveries: list[dict[str, Any]],
    projects: list[dict[str, Any]],
    mice: list[dict[str, Any]],
    antigens: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    drafts = []
    for discovery in discoveries:
        if not is_lnp_text(discovery.get("boost_antigen")):
            continue
        discovery_id = str(discovery.get("discovery_id") or "").strip()
        if not discovery_id:
            continue
        project_code = str(discovery.get("project_code") or "").strip() or None
        experiment_id = str(discovery.get("experiment_id") or "").strip() or None
        scheme = _scheme_for(discovery, projects, mice, antigens, steps)
        lipid = other_component = None
        if scheme is None:
            amount, gap, species, cage = None, "对不上免疫方案里的 LNP 给药剂量", None, None
            if not project_code and not experiment_id:
                gap = "发现工作台没有项目编号，对不上免疫方案"
            target = str(discovery.get("target_name") or "").strip() or None
        else:
            scheme_mice, scheme_antigens, scheme_steps, target = scheme
            amount, gap, species, cage = boost_amount(
                discovery.get("mouse_count"), scheme_mice, scheme_antigens, scheme_steps,
            )
            target = target or (str(discovery.get("target_name") or "").strip() or None)
            pairs = lnp_pairs(scheme_steps, scheme_antigens)
            lipid = filled_label(pairs, "lipid_name")
            other_component = filled_label(pairs, "other_component")
        drafts.append({
            "source_key": f"boost:{discovery_id}",
            "order_kind": "冲击",
            "project_code": project_code,
            "experiment_id": experiment_id,
            "target_name": target,
            "species": species,
            "single_amount": amount,
            "immune_times": None,
            "lipid": lipid,
            "other_component": other_component,
            "cage_position": cage,
            "antigen_name": str(discovery.get("boost_antigen") or "").strip() or None,
            "gap_note": gap,
            "source_discovery_id": discovery_id,
        })
    return drafts


def _is_boost_stage(stage: Any) -> bool:
    return str(stage or "").strip().startswith("冲击")


def weekly_drafts(
    projects: list[dict[str, Any]],
    mice: list[dict[str, Any]],
    antigens: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    week_start: date,
    *,
    skip_boost: bool = False,
    with_handoff: bool = False,
) -> list[dict[str, Any]]:
    week_end = week_start + timedelta(days=6)
    start_text = week_start.isoformat()
    end_text = week_end.isoformat()
    grouped: dict[str, dict[str, Any]] = {}
    for project in projects:
        code = str(project.get("project_code") or "").strip()
        experiment_id = str(project.get("experiment_id") or "").strip()
        if code:
            key = code
        elif experiment_id:
            key = f"exp:{experiment_id}"
        else:
            continue
        bucket = grouped.setdefault(key, {"code": code, "projects": []})
        bucket["projects"].append(project)
    mice_by_exp = _index_by_exp(mice)
    antigens_by_exp = _index_by_exp(antigens)
    steps_by_exp = _index_by_exp(steps)
    drafts = []
    for key, bucket in grouped.items():
        experiment_ids = _experiment_ids(bucket["projects"])
        scheme_mice = _pick_exp(mice_by_exp, experiment_ids)
        scheme_antigens = _pick_exp(antigens_by_exp, experiment_ids)
        scheme_steps = _pick_exp(steps_by_exp, experiment_ids)
        pairs = lnp_pairs(scheme_steps, scheme_antigens)
        if not pairs:
            continue
        summary = summarize_lnp(scheme_mice, scheme_antigens, scheme_steps) or {}
        target = join_unique([item.get("target_name") for item in bucket["projects"]], "&")
        by_event: dict[tuple[str, str], list] = {}
        for step, antigen in pairs:
            if skip_boost and _is_boost_stage(step.get("stage_name")):
                continue
            day = date_text(step.get("date_actual"))
            if not day or day < start_text or day > end_text:
                continue
            name = str(antigen.get("antigen_name") or "").strip()
            by_event.setdefault((day, name), []).append((step, antigen))
        for (day, name), event_pairs in sorted(by_event.items()):
            amount, note = administration_amount(scheme_mice, event_pairs)
            antigen = event_pairs[0][1]
            draft = {
                "source_key": f"{start_text}|{key}|{day}|{name}",
                "week_start": week_start,
                "project_code": bucket["code"] or None,
                "dose_date": date.fromisoformat(day),
                "target_name": target,
                "species": str(antigen.get("species") or "").strip() or summary.get("species"),
                "single_amount": format_quantity(amount) if amount is not None else None,
                "immune_times": summary.get("immune_times"),
                "lipid": filled_label(event_pairs, "lipid_name"),
                "cage_position": lnp_cage(scheme_mice, event_pairs),
                "antigen_name": name or None,
                "gap_note": note if amount is None else None,
                "owner_name": _event_owner(bucket["projects"], event_pairs),
            }
            if with_handoff:
                counted = administration_headcount(scheme_mice, event_pairs)
                draft["mouse_count"] = format_quantity(counted) if counted is not None else None
                draft["prepared_concentration"] = dosing_concentration(event_pairs)
                draft["lnp_prep_volume"] = prep_volume_label(event_pairs)
                draft["adjuvant_name"] = adjuvant_label(event_pairs)
                draft["other_component"] = filled_label(event_pairs, "other_component")
                draft["rna_kind"] = filled_label(event_pairs, "rna_kind")
                draft["segment_choice"] = filled_label(event_pairs, "segment_choice")
                draft["remark"] = filled_label(event_pairs, "remark")
                links = _experiment_project_ids(bucket["projects"], event_pairs)
                # 同一天同一个抗原跨了多个实验时按实验分行，每行只带自己的血清项目。
                # 来源键和写入每周需求的字段仍是合并后的这一份，不把 project_id 写进去。
                if len(links) > 1 and any(link is not None for link in links):
                    for project_id in links:
                        row = dict(draft)
                        if project_id is not None:
                            row["project_id"] = project_id
                        drafts.append(row)
                    continue
                if len(links) == 1 and links[0] is not None:
                    draft["project_id"] = links[0]
            drafts.append(draft)
    return drafts


def project_step_labels(
    projects: list[dict[str, Any]],
    antigens: list[dict[str, Any]],
    steps: list[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, str | None]]:
    """一个项目下 LNP 步骤的佐剂和定容体积。对不上就空。没有 LNP 步骤不登记。"""
    grouped: dict[str, dict[str, Any]] = {}
    for project in projects:
        code = str(project.get("project_code") or "").strip()
        experiment_id = str(project.get("experiment_id") or "").strip()
        if code:
            key = f"regular:{code}"
        elif experiment_id:
            key = f"regular-exp:{experiment_id}"
        else:
            continue
        bucket = grouped.setdefault(key, {"code": code, "projects": []})
        bucket["projects"].append(project)
    antigens_by_exp = _index_by_exp(antigens)
    steps_by_exp = _index_by_exp(steps)
    labels: dict[tuple, dict[str, str | None]] = {}
    for bucket in grouped.values():
        experiment_ids = _experiment_ids(bucket["projects"])
        pairs = lnp_pairs(
            _pick_exp(steps_by_exp, experiment_ids),
            _pick_exp(antigens_by_exp, experiment_ids),
        )
        if not pairs:
            continue
        face = _step_face(pairs)
        code = bucket["code"]
        if code:
            labels[("code", code)] = face
        only_experiment = next(iter(experiment_ids)) if len(experiment_ids) == 1 else None
        if only_experiment:
            labels[("exp", only_experiment)] = face
        for name, antigen_pairs in _pairs_by_antigen_name(pairs).items():
            named = _step_face(antigen_pairs)
            if code:
                labels[("code-antigen", code, name)] = named
            if only_experiment:
                labels[("exp-antigen", only_experiment, name)] = named
    return labels
