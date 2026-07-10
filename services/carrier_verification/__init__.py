"""
Carrier verification package — verifies carrier identity and operating authority.

Two checks make up a verification:
1. VAT registration via the EU VIES REST API (identity + company name/address)
2. EU Community Licence status (road-haulage operating authority)

The licence check is simulated: the EU licence register (ERRU) is only
accessible to national enforcement authorities, so no public API exists.
Set ``CARRIER_VERIFICATION__PROVIDER=mock`` to also simulate the VAT check
in development and tests.
"""

from services.carrier_verification.verification_service import CarrierVerificationService

__all__ = ["CarrierVerificationService"]
