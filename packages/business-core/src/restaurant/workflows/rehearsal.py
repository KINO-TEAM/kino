"""SIM-only command boundary. Adapters authorize and serialize key and business state."""

from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key


def execute(session, operation, command, key, transition):
    """Plan before writes. A rejected input keeps its binding but no success response."""
    if session.store != command.store:
        raise PermissionError
    validate_key(key)
    scope = (session.store, session.actor, operation, key)
    with session.transaction(*scope[:3]) as tx:
        prior = tx.prior(scope)
        if prior is not None:
            original, result = prior
            if original != command:
                raise KeyReused
            if result is not None:
                if result.store != session.store:
                    raise PermissionError
                return result
        try:
            with tx.savepoint():
                result = transition(tx, command)
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, command, None, exc.code)
        else:
            if result.store != session.store:
                raise PermissionError
            tx.record(scope, command, result, "accepted")
            return result
    raise failure
