import hmac
import logging
from typing import Optional, Tuple
from fastapi import Request, HTTPException, status
from backend.app.config import settings

logger = logging.getLogger("OmniRevive.Security.AuthService")

class AuthenticationService:
    """
    Unified Authentication & Execution Mode Gating Service.
    
    Modes:
    1. SAFE_DEMO_MODE=True:
       Allows unauthenticated interactions from demo UI/sandbox runners when no token provided.
       Logs audit events as DEMO_SIMULATION.
    2. SAFE_DEMO_MODE=False:
       Enforces cryptographic API key / Bearer token authentication on all mutating endpoints.
       Strictly rejects unauthenticated or unauthorized actors with HTTP 401/403.
    """

    @classmethod
    def extract_token_or_key(cls, request: Request) -> Optional[str]:
        # 1. Check X-API-Key header
        api_key = request.headers.get("X-API-Key")
        if api_key:
            return api_key.strip()
        
        # 2. Check Authorization header (Bearer token)
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            return auth_header[7:].strip()
            
        return None

    @classmethod
    def verify_request_auth(
        cls,
        request: Request,
        required_role: Optional[str] = None,
        allow_demo: bool = True
    ) -> Tuple[bool, str, str]:
        """
        Validates whether the request is authorized using cryptographic constant-time equality.
        Returns: (is_authorized: bool, actor: str, mode: str)
        Raises HTTPException(401) or HTTPException(403) if unauthorized under strict mode.
        """
        provided_token = cls.extract_token_or_key(request)
        configured_sre_key = settings.API_AUTH_KEY
        configured_cfo_key = settings.CFO_AUTH_KEY
        tenant_keys = getattr(settings, "MERCHANT_TENANT_KEYS", {}) or {}

        # Valid credentials provided with constant-time comparison (no wildcard startswith)
        if provided_token:
            token_bytes = provided_token.encode("utf-8")
            if hmac.compare_digest(token_bytes, configured_cfo_key.encode("utf-8")):
                return True, "Role::CFO", "PRODUCTION"
            if hmac.compare_digest(token_bytes, configured_sre_key.encode("utf-8")):
                if required_role == "Role::CFO":
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="CFO executive role required for this operation."
                    )
                role = "Role::Finance_Officer" if required_role == "Role::Finance_Officer" else "Role::SRE_Admin"
                return True, role, "PRODUCTION"

            # A merchant registered through the product holds its own key. The
            # lookup is by hash, so the plaintext key is never stored.
            try:
                from backend.app.services.merchant_registry import merchant_registry

                registered_tenant = merchant_registry.merchant_for_api_key(provided_token)
            except Exception:
                registered_tenant = None
            if registered_tenant:
                if required_role in ("Role::CFO", "Role::SRE_Admin"):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Merchant key does not hold required {required_role} privilege.",
                    )
                request.state.authorized_merchant_id = registered_tenant
                return True, f"Tenant::{registered_tenant}", "REGISTERED_MERCHANT_KEY"

            # Check tenant-scoped merchant keys in constant time
            for k, tenant_id in tenant_keys.items():
                if hmac.compare_digest(token_bytes, k.encode("utf-8")):
                    if required_role in ("Role::CFO", "Role::SRE_Admin"):
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Tenant key does not hold required {required_role} privilege."
                        )
                    request.state.authorized_merchant_id = tenant_id
                    return True, f"Tenant::{tenant_id}", "PRODUCTION"

            # Invalid credentials explicitly provided -> reject with 403 Forbidden even in demo mode
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid API key or insufficient permissions for this operation."
            )

        # Safe Demo Mode fallback when no token is provided
        if settings.SAFE_DEMO_MODE and allow_demo:
            logger.info("[AUTH_SERVICE] Request permitted under SAFE_DEMO_MODE.")
            return True, "Role::Demo_Operator", "DEMO_MODE"

        # Strict Production Mode enforcement
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide valid X-API-Key or Authorization Bearer header."
        )

    @classmethod
    def resolve_authorized_tenant(
        cls,
        request: Request,
        requested_merchant_id: Optional[str] = None,
    ) -> Optional[str]:
        """Enforces tenant boundary isolation for tenant-scoped tokens."""
        bound_tenant = getattr(request.state, "authorized_merchant_id", None)
        if bound_tenant:
            if requested_merchant_id and requested_merchant_id != bound_tenant:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Cross-tenant access denied: caller is scoped to '{bound_tenant}'."
                )
            return bound_tenant
        return requested_merchant_id

    @classmethod
    def resolve_tenant_scope(
        cls,
        request: Request,
        requested_merchant_id: Optional[str] = None,
    ) -> Optional[str]:
        """The tenant a request may read, refusing a caller that proves none.

        On a deployment that holds merchant-scoped data, an unbound caller must
        not be able to read it by naming a merchant or by reading globally. On a
        single-tenant demo deployment nothing is scoped, so nothing changes.
        """
        scoped = cls.resolve_authorized_tenant(request, requested_merchant_id=requested_merchant_id)
        tenant_keys = getattr(settings, "MERCHANT_TENANT_KEYS", {}) or {}
        if scoped is None and tenant_keys:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Tenant scope required: this deployment holds merchant-scoped data "
                    "and the caller is not bound to a merchant."
                ),
            )
        return scoped

    # ---- ledger scope ------------------------------------------------------
    @classmethod
    def require_ledger_scope(
        cls,
        request: Request,
        requested_merchant_id: Optional[str] = None,
    ) -> Optional[str]:
        """The ledger rows this caller may read: its own merchant, or the whole deployment.

        SAFE_DEMO_MODE is not a credential for merchant records. An
        unauthenticated caller is refused here even on a demo deployment,
        because the ledger holds self-serve merchants' payment ids and amounts:
        reading it anonymously means reading somebody else's traffic. The
        operator key keeps the deployment-wide view; a merchant key is held to
        its own rows and refused any other tenant by name.
        """
        provided = cls.extract_token_or_key(request)
        if not provided:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=(
                    "The audit ledger is merchant-scoped: send the merchant API key issued at "
                    "registration in the X-API-Key header to read your own rows, or the operator "
                    "key to read the whole deployment."
                ),
            )
        cls.verify_request_auth(request, required_role="Role::Finance_Officer", allow_demo=False)
        bound_tenant = getattr(request.state, "authorized_merchant_id", None)
        if bound_tenant:
            if requested_merchant_id and requested_merchant_id != bound_tenant:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Cross-tenant access denied: caller is scoped to '{bound_tenant}'.",
                )
            return bound_tenant
        return requested_merchant_id

    @classmethod
    def ledger_scope_if_credentialed(cls, request: Request) -> Tuple[bool, Optional[str]]:
        """(credential_present, scope) for a caller that may or may not hold a key.

        A caller with no credential may still use the parts of the product that
        do not read merchant records; it may not read them. The first element is
        returned separately because the operator key's scope is None, which is
        also what "no credential" would look like if only the scope were
        returned: the copilot must not confuse the two.
        """
        if not cls.extract_token_or_key(request):
            return False, None
        return True, cls.require_ledger_scope(request)

    @classmethod
    def require_operator_scope(cls, request: Request) -> None:
        """Refuse a caller that is not the deployment operator.

        Some records carry no tenant field at all (a promise-to-pay commitment, a
        dispatched message, an evaluation trace), so a merchant key cannot be
        shown "its own": it would have to be shown everyone's. Until those
        records carry a tenant, only the operator key reads them, and a merchant
        key is refused with the reason instead of being handed the whole table.
        """
        provided = cls.extract_token_or_key(request)
        if not provided:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=(
                    "These records belong to the deployment, not to a merchant: send the operator "
                    "key in the X-API-Key header."
                ),
            )
        cls.verify_request_auth(request, required_role="Role::Finance_Officer", allow_demo=False)
        if getattr(request.state, "authorized_merchant_id", None):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "These records carry no merchant field, so a merchant key cannot be shown only "
                    "its own rows; the operator key reads them."
                ),
            )

    @classmethod
    def ledger_scope_optional(
        cls,
        request: Request,
        requested_merchant_id: Optional[str] = None,
    ) -> Tuple[Optional[str], bool]:
        """(scope, sandbox_only) for a caller that may hold no credential at all.

        The public page reads the ledger through its copilot and console panels,
        so a caller with no key is not refused outright and is not given the
        deployment view either: it is served sandbox rows only, and the route
        says so in its response. A caller that presents a key gets exactly what
        `require_ledger_scope` gives it, including the cross-tenant refusal.
        """
        if not cls.extract_token_or_key(request):
            return None, True
        return cls.require_ledger_scope(request, requested_merchant_id=requested_merchant_id), False


auth_service = AuthenticationService()
