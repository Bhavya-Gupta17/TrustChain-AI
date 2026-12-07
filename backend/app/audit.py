import hashlib, json
from datetime import datetime, timezone

def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)

class AuditLog:
    def __init__(self, events=None):
        self.events = events if events is not None else []

    def append(self, event_type, payload):
        previous = self.events[-1]["hash"] if self.events else "GENESIS"
        body = {
            "sequence": len(self.events) + 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            "payload": payload,
            "previous_hash": previous,
        }
        body["hash"] = hashlib.sha256(canonical(body).encode()).hexdigest()
        self.events.append(body)
        return body

    def verify(self):
        previous = "GENESIS"
        for index, event in enumerate(self.events, start=1):
            body = {k: v for k, v in event.items() if k != "hash"}
            expected = hashlib.sha256(canonical(body).encode()).hexdigest()
            if event.get("sequence") != index:
                return {"valid": False, "failed_sequence": index, "reason": "sequence_mismatch"}
            if event.get("previous_hash") != previous:
                return {"valid": False, "failed_sequence": index, "reason": "previous_hash_mismatch"}
            if event.get("hash") != expected:
                return {"valid": False, "failed_sequence": index, "reason": "hash_mismatch"}
            previous = event["hash"]
        return {"valid": True, "events_checked": len(self.events), "head_hash": previous}

    def simulate_tamper(self):
        """Non-destructive tamper demo: mutate a *copy* of the chain and verify it.
        The stored log is never modified, so the real chain stays valid."""
        import copy
        events = copy.deepcopy(list(self.events))
        if not events:
            return None
        events[0]["payload"]["tampered_for_demo"] = True
        return AuditLog(events=events).verify()
