"""Job name -> (payload model, handler). Names are namespaced by module: `<module>.<verb>`.

Auth jobs are listed here; domain modules declare theirs in `app/modules/<m>/jobs.py`, merged by
`app.modules.registry.MODULE_JOBS`. A name registered twice fails at import.
"""

from app.core.jobs import JobSpec
from app.jobs import auth
from app.modules.registry import MODULE_JOBS, merge_jobs

__all__ = ["AUTH_JOBS", "JOBS", "JobSpec"]

AUTH_JOBS: dict[str, JobSpec] = {
    "auth.send_verification_email": JobSpec(auth.UserPayload, auth.send_verification_email),
    "auth.send_password_reset_email": JobSpec(auth.EmailPayload, auth.send_password_reset_email),
    "auth.send_sign_up_notice": JobSpec(auth.SignUpNoticePayload, auth.send_sign_up_notice),
    "auth.send_sign_in_link": JobSpec(auth.SignInLinkPayload, auth.send_sign_in_link),
}

JOBS: dict[str, JobSpec] = merge_jobs(AUTH_JOBS, MODULE_JOBS)
