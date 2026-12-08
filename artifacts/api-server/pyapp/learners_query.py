"""Faithful port of lib/learners-query.ts -- shared learner query joined with
tutor/cohort names."""
from .inclusion_lib import inclusion_concern_severity_sql
from .secondary_enrollment_lib import functional_skills_subjects_sql


def learners_with_names_select(include_inclusion_flag: bool = False) -> str:
    """include_inclusion_flag gates the inclusionConcernSeverity column --
    the caller MUST have already confirmed the requesting session holds
    canViewInclusionData (see auth.session_can_view_inclusion_data) before
    passing True; doing so unconditionally would leak the presence/severity
    of a safeguarding concern to someone who can't otherwise see Inclusion
    data at all. Default False (and the module-level LEARNERS_WITH_NAMES_SELECT
    below, built from it) keeps every other existing caller -- reports,
    cohort roster, attendance summary -- exactly as before this field was
    added, with inclusionConcernSeverity always NULL."""
    inclusion_select = inclusion_concern_severity_sql("l.learner_ref") if include_inclusion_flag else "NULL"
    return f"""
        SELECT
            l.id, l.learner_ref AS "learnerRef", l.uln,
            l.first_name AS "firstName", l.last_name AS "lastName",
            l.email, l.mobile, l.employer, l.programme, l.level,
            l.start_date AS "startDate", l.planned_end_date AS "plannedEndDate",
            l.actual_end_date AS "actualEndDate", l.withdrawal_date AS "withdrawalDate",
            l.status, l.tutor_id AS "tutorId", l.cohort_id AS "cohortId",
            l.external_system_id AS "externalSystemId",
            l.created_at AS "createdAt", l.updated_at AS "updatedAt",
            CASE WHEN t.id IS NULL THEN NULL ELSE concat(t.first_name, ' ', t.last_name) END AS "tutorName",
            c.name AS "cohortName",
            {functional_skills_subjects_sql("l.id")} AS "functionalSkillsSubjects",
            {inclusion_select} AS "inclusionConcernSeverity"
        FROM learners l
        LEFT JOIN tutors t ON l.tutor_id = t.id
        LEFT JOIN cohorts c ON l.cohort_id = c.id
    """


LEARNERS_WITH_NAMES_SELECT = learners_with_names_select()
