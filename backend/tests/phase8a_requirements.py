"""Independent inventory of the Phase 8a HTTP and integration acceptance cases."""

from typing import NamedTuple


class Route(NamedTuple):
    name: str
    method: str
    path: str
    authority: str
    audit: str = ""


ROUTES = (
    Route("csrf", "GET", "/auth/csrf", "bootstrap"),
    Route("login", "POST", "/auth/login", "entry", "login.challenge_started"),
    Route("totp", "POST", "/auth/totp", "password", "login.success"),
    Route("enrol-start", "POST", "/auth/enrolment/start", "entry", "enrolment.started"),
    Route("enrol-confirm", "POST", "/auth/enrolment/confirm", "setup", "factor.rotated"),
    Route("recover", "POST", "/auth/recovery", "entry", "recovery.accepted"),
    Route("me", "GET", "/auth/me", "self"),
    Route("logout", "POST", "/auth/logout", "logout", "session.revoked"),
    Route("step-up", "POST", "/auth/step-up", "self", "step_up.success"),
    Route("password", "POST", "/auth/password", "self-step", "password.changed"),
    Route("codes", "POST", "/auth/recovery-codes", "self-step", "recovery.regenerated"),
    Route("sessions", "GET", "/auth/sessions", "self"),
    Route("revoke-self", "DELETE", "/auth/sessions/{handle}", "self", "session.revoked"),
    Route("accept", "POST", "/invites/{token}/accept", "entry", "invite.accepted"),
    Route("users", "GET", "/users", "owner"),
    Route("invites", "GET", "/users/invites", "owner"),
    Route("invite", "POST", "/users/invites", "owner", "invite.created"),
    Route("revoke-invite", "DELETE", "/users/invites/{invite_id}", "owner", "invite.revoked"),
    Route("manage", "PATCH", "/users/{user_id}", "owner", "role.changed"),
    Route("user-sessions", "GET", "/users/{user_id}/sessions", "owner"),
    Route(
        "revoke-user", "DELETE", "/users/{user_id}/sessions/{handle}", "owner", "session.revoked"
    ),
    Route("runtime-spec", "GET", "/openapi.json", "owner"),
)
STATES = (
    "anonymous",
    "preauth",
    "password",
    "setup",
    "viewer",
    "viewer-missing",
    "viewer-expired",
    "editor",
    "editor-missing",
    "editor-expired",
    "owner-missing",
    "owner-fresh",
    "owner-expired",
    "stale",
    "disabled",
)
MUTATIONS = tuple(route for route in ROUTES if route.audit)
AUDIT_VARIANTS = {
    "disable": "account.disabled",
    "enable": "account.enabled",
    "reset": "factor.reset",
    "cancel": "auth.challenge_cancelled",
    "confirm-recovery": "factor.reset",
}
MATRIX = "test_admin_acceptance.py::"
ACCOUNTS = "test_admin_accounts.py::"
SESSIONS = "test_admin_sessions.py::"
GUARDS = "test_admin_guards.py::"
FOUNDATION = "test_admin_foundation.py::"
MAIL = "test_admin_notifications.py::"

PHASE8A_REQUIREMENTS = {
    "populated-storage-and-audit-acl": (
        FOUNDATION + "test_storage_constraints_and_populated_migration_roundtrip",
        FOUNDATION + "test_runtime_login_role_cannot_mutate_audit",
        ACCOUNTS + "test_pending_factor_migration_roundtrip_keeps_enrolled_accounts",
        MAIL + "test_notification_migration_roundtrip_retains_audit_and_owner_outbox",
    ),
    "single-consumption-and-last-owner": (
        *(
            FOUNDATION + f"test_totp_consumption_races_and_cross_flow_replay[{n}]"
            for n in (-1, 0, 1)
        ),
        FOUNDATION + "test_recovery_generation_consumption_and_race",
        *(
            ACCOUNTS + f"test_independent_processes_serialize_account_proofs_and_last_owner[{kind}]"
            for kind in ("login", "recovery", "invite", "last_owner")
        ),
        ACCOUNTS + "test_invite_confirmation_cannot_extend_original_expiry",
        ACCOUNTS + "test_last_usable_owner_cannot_be_removed_even_with_pending_owner[changes0]",
        ACCOUNTS + "test_last_usable_owner_cannot_be_removed_even_with_pending_owner[changes1]",
        ACCOUNTS + "test_last_usable_owner_cannot_be_removed_even_with_pending_owner[changes2]",
    ),
    "session-deadlines-and-availability": (
        *(
            SESSIONS + f"test_expiry_boundaries_never_extend_absolute_or_resurrect[{t}]"
            for t in ("idle", "absolute")
        ),
        *(
            SESSIONS + f"test_step_up_expiry_is_rechecked_after_dependency_waits[{t}]"
            for t in ("registry", "redis")
        ),
        SESSIONS + "test_two_independent_processes_share_revocation_and_idle_touch",
        SESSIONS + "test_corrupt_redis_database_outage_and_audit_failure_fail_closed",
        SESSIONS + "test_rotation_race_has_exactly_one_winner",
        ACCOUNTS + "test_credential_generation_revokes_even_if_all_redis_cleanup_fails",
    ),
    "permissions-and-live-contract": (
        MATRIX + "test_admin_route_inventory",
        *(MATRIX + f"test_admin_route_matrix[{state}]" for state in STATES),
        GUARDS + "test_runtime_admin_spec_is_owner_step_up_only",
        GUARDS + "test_admin_cors_conditionals_methods_content_type_and_redacted_errors",
        GUARDS + "test_trusted_ip_requires_explicit_peer_and_unambiguous_dedicated_header",
    ),
    "csrf-for-every-mutation": tuple(
        MATRIX + f"test_admin_mutation_csrf[{route.name}]" for route in MUTATIONS
    ),
    "transactional-audit": (
        *(MATRIX + f"test_admin_mutation_audit[{route.name}]" for route in MUTATIONS),
        *(MATRIX + f"test_admin_mutation_audit[{name}]" for name in AUDIT_VARIANTS),
        *(
            MATRIX + f"test_admin_challenge_audit_rollback[{name}]"
            for name in ("login", "enrol-start", "cancel")
        ),
        ACCOUNTS + "test_audit_failure_rolls_back_role_and_revocation_and_intents",
        FOUNDATION + "test_audit_failure_rolls_back_consumed_totp",
        SESSIONS + "test_logout_is_idempotent_and_audited_once",
    ),
    "abuse-and-account-lifecycle": (
        *(
            ACCOUNTS + f"test_login_failures_generic_no_authority_and_durable_count[{state}]"
            for state in ("unknown", "pending", "disabled", "active")
        ),
        ACCOUNTS + "test_five_factor_failures_exhaust_challenge_and_lock_account",
        ACCOUNTS + "test_cli_bootstrap_hidden_password_and_unsafe_repeat",
        ACCOUNTS + "test_operator_cli_routine_and_sole_owner_emergency_replacement",
        ACCOUNTS + "test_bootstrap_password_totp_step_up_logout_http_and_contract",
        ACCOUNTS
        + "test_password_change_revokes_every_session_and_requires_current_password_and_step_up",
        GUARDS + "test_real_redis_quotas_shared_per_account_ip_and_mutation",
        GUARDS + "test_atomic_lockout_shadow_equivalence_redis_loss_and_expiry",
    ),
    "committed-notification-delivery": (
        MAIL + "test_all_account_alerts_and_historical_owner_scope",
        MAIL + "test_login_country_uses_socket_peer_or_the_exact_trusted_header",
        MAIL + "test_lost_wakeup_retry_and_stale_lease_use_one_delivery_id",
        MAIL + "test_celery_recovery_task_delivers_committed_intent_without_enqueue",
        *(
            MAIL + f"test_private_invite_ciphertext_never_leaks_and_is_scrubbed[{end}]"
            for end in ("sent", "revoked", "replaced", "accepted", "expired", "failed")
        ),
    ),
}
