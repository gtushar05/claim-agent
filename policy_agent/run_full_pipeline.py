"""
run_full_pipeline.py
---------------------
THE INTEGRATION GLUE — connects your live fraud detection pipeline
(claimos-fraud-project/fraud_pipeline) to the policy interpretation
orchestrator (state.py / mock_data.py / orchestrator.py).

Flow:
    Real claim data
        │
        ▼
    fraud_pipeline.pipeline.run_pipeline()   ← Vinay's 7-agent system
        │  returns FraudIntelligencePackage (the JSON you already have)
        ▼
    mock_data.get_initial_state(fraud_payload=...)   ← FIXED version
        │  builds ClaimState dict
        ▼
    orchestrator.app.invoke(initial_state)   ← LangGraph policy reasoning
        │
        ▼
    render_final_report(final_state)

Usage:
    python run_full_pipeline.py                  # uses mock payload
    python run_full_pipeline.py --live <claim.json>   # uses real claim input
"""

import sys
import json
import asyncio

# ── Path setup: adjust these two lines to match your actual folder layout ─────
sys.path.insert(0, "../claimos-fraud-project")   # where fraud_pipeline/ lives
sys.path.insert(0, ".")                          # where orchestrator.py lives


def run_with_mock():
    """Run the full pipeline using the built-in mock payload (no live fraud call)."""
    from mock_data import get_initial_state
    from orchestrator import app, render_final_report

    initial_state = get_initial_state()   # uses FULL_MOCK_PAYLOAD by default
    final_state = app.invoke(initial_state)
    render_final_report(final_state)
    return final_state


async def run_live(claim_input_path: str):
    """
    Run the full pipeline against a REAL claim:
    1. Load raw claim data from claim_input_path
    2. Run it through the 7-agent fraud pipeline
    3. Feed the fraud pipeline's output into the policy orchestrator
    4. Render the final ClaimDecisionReport
    """
    from fraud_pipeline.pipeline import run_pipeline
    from fraud_pipeline.schemas.base import ClaimState as FraudClaimState
    from mock_data import get_initial_state
    from orchestrator import app, render_final_report

    # ── Step 1: Load raw claim data ─────────────────────────────────────────
    with open(claim_input_path) as f:
        raw_claim_data = json.load(f)

    # ── Step 2: Build fraud pipeline's ClaimState and run the 7 agents ──────
    fraud_state = FraudClaimState(**raw_claim_data)
    fraud_result_state = await run_pipeline(fraud_state)

    # Convert the fraud pipeline's ClaimState into the FraudIntelligencePackage
    # JSON shape your orchestrator expects (same shape as FULL_MOCK_PAYLOAD["result"])
    fraud_payload = {
        "claim_case_id": fraud_result_state.claim_case_id,
        "status": "success",
        "result": {
            "claim_case_id": fraud_result_state.claim_case_id,

            # NOTE: claim_profile must be built from the fraud pipeline's
            # claimant/life_assured/death_information objects since the
            # fraud pipeline schema doesn't have a flat "claim_profile" key.
            # Adjust field names below to match what your policy orchestrator needs.
            "claim_profile": {
                "policy_id":                 fraud_result_state.policy_number,
                "claimant_name":              fraud_result_state.claimant.name,
                "life_assured_name":          fraud_result_state.life_assured.name,
                "life_assured_age_at_entry":  fraud_result_state.life_assured.age,
                "incident_type":              raw_claim_data.get("incident_type", "NATURAL"),
                "incident_date":              fraud_result_state.death_information.date_of_death,
                "cause_of_death":             fraud_result_state.death_information.cause_of_death,
                "death_type":                 raw_claim_data.get("death_type", "NATURAL"),
                "months_since_inception":     raw_claim_data.get("months_since_inception", 0),
                "is_policy_in_force":         raw_claim_data.get("is_policy_in_force", True),
                "premium_payment_type":       raw_claim_data.get("premium_payment_type", "REGULAR"),
                "sum_assured":                fraud_result_state.policy_sum_assured,
                "annualised_premium":         fraud_result_state.policy_premium,
                "payout_option_chosen":       raw_claim_data.get("payout_option_chosen", "LUMP_SUM"),
                "documents_verified": [
                    f"{d.doc_type} (OCR conf: {d.ocr_confidence})"
                    for d in fraud_result_state.submitted_documents
                ],
                "document_flags": fraud_result_state.validation_flags,
            },

            "fraud_analysis":          fraud_result_state.fraud_analysis or {},
            "trust_analysis":          fraud_result_state.trust_analysis or {},
            "external_verification":   fraud_result_state.external_verification or {},
            "early_claim_analysis":    fraud_result_state.early_claim_analysis or {},
            "non_disclosure_analysis": fraud_result_state.non_disclosure_analysis or {},
            "conflict_resolution":     fraud_result_state.conflict_resolution or {},
            "graph_analysis":          fraud_result_state.graph_analysis or {},
            "final_recommendation":    fraud_result_state.final_recommendation,
            "escalation_required":     fraud_result_state.escalation_required,
        }
    }

    # ── Step 3: Build orchestrator's initial state from fraud_payload ───────
    initial_state = get_initial_state(fraud_payload=fraud_payload)

    # ── Step 4: Run policy interpretation + review ───────────────────────────
    final_state = app.invoke(initial_state)

    # ── Step 5: Render report ─────────────────────────────────────────────────
    render_final_report(final_state)
    return final_state


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--live":
        if len(sys.argv) < 3:
            print("Usage: python run_full_pipeline.py --live <claim_input.json>")
            sys.exit(1)
        asyncio.run(run_live(sys.argv[2]))
    else:
        print("Running with mock payload (use --live <claim.json> for real claims)\n")
        run_with_mock()
