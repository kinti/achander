# Experimental trace claim checks

Use synthetic data in a controlled single-page fixture. Example action pair

    {"kind":"click","selector":"#save","watch_claim":{"kind":"saved","message":"msg","text":"Guardado","target":"city","expected":"Lugo","ready":"loaded"}}
    {"kind":"click","selector":"#reopen","verify_claim":true}

One pending check at a time. Pair the source step with a successful action that independently reloads the same record and reveals the previously absent or hidden ready marker after loading. The fixture owns that contract. A marker alone cannot prove persistence. IDs must be unique. For available use a native control. For completed use a target with data-state pending or completed. Omit expected for both.

Read claim_check on the verification step. Review means a discrepancy at sampling time. Consistent only covers the tested predicate. Unknown or missing verification is unscored. Observed alone is insufficient. Neither visibility heuristics nor native enablement prove operability or assistive technology output. No automatic WCAG finding. Never include secrets in scripts or trace inputs.
