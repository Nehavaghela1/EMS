"""The documents a candidate may be asked for (package 21, O21; SETTINGS_SPEC box 3).

A company picks which are mandatory and which optional with the
``onboarding.mandatory_documents`` and ``onboarding.optional_documents`` settings; this
list is the full range those settings offer (S65). The keys are stored on
``candidate_documents.document_type`` and carried to ``employee_documents`` on
conversion.
"""

from collections.abc import Mapping

ONBOARDING_DOCUMENT_TYPES: Mapping[str, str] = {
    "id_proof": "Photo identity proof",
    "address_proof": "Address proof",
    "photo": "Passport-size photograph",
    "tax_id": "Tax identity card",
    "education_certificates": "Education certificates",
    "previous_employment": "Previous employment letters",
    "relieving_letter": "Relieving letter from the last employer",
    "payslips_last_employer": "Last three payslips from the last employer",
    "bank_proof": "Bank account proof (cancelled cheque or statement)",
    "signed_offer": "Signed offer letter",
    "medical_certificate": "Medical fitness certificate",
    "background_check_consent": "Background check consent",
    "passport": "Passport",
    "work_permit": "Work permit or visa",
}

#: The details the pre-joining form may ask for (``onboarding.required_candidate_details``).
CANDIDATE_DETAIL_FIELDS: Mapping[str, str] = {
    "date_of_birth": "Date of birth",
    "gender": "Gender",
    "current_address": "Current address",
    "permanent_address": "Permanent address",
    "emergency_contact_name": "Emergency contact name",
    "emergency_contact_phone": "Emergency contact phone",
    "blood_group": "Blood group",
    "nationality": "Nationality",
}
