"""Project applied criteria from the assessments that supported a report sample."""

from app.workspace_core.analysis_criteria import AnalysisCriteria


def sample_analysis_criteria(
    observations: list[dict], current: AnalysisCriteria | None,
) -> dict:
    by_version = {}
    unknown = []
    review = []
    for row in observations:
        if not row["primary_sample"]:
            continue
        assessment = row["assessment"]
        criteria = assessment.get("analysis_criteria")
        if criteria is None:
            unknown.append(assessment["id"])
            continue
        version = criteria["version"]
        group = by_version.setdefault(version, {"version": version, "phrases": {}, "assessment_ids": []})
        group["assessment_ids"].append(assessment["id"])
        for phrase in criteria["phrases"]:
            group["phrases"][phrase] = None
        if current is not None and current.version != version and any(
            phrase not in current.text for phrase in criteria["phrases"]
        ):
            # A textual difference calls for review, without deciding comparability or sample membership.
            review.append(row["id"])
    return {
        "applied": [{**group, "phrases": list(group["phrases"])} for group in by_version.values()],
        "unknown_assessment_ids": unknown,
        "review_observation_ids": review,
    }
