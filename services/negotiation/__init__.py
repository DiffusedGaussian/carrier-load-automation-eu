"""
Negotiation service package — handles rate negotiation with carriers.

Implements a configurable multi-round negotiation strategy:
accept at or above auto-accept threshold, counter below it,
reject if offer falls below the minimum acceptable rate after max rounds.
"""
